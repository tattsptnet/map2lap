import * as THREE from "three";
import {disposeIndexView, type GarageHover} from "./garageHover";
import {paintHit, type PaintedSurface} from "./garageSpray";

/** These roles are shared with app/garageassemblies.py. A piece is one connected triangle island. */
export const names = {
  body: "Body & trim", hood: "Hood", trunk: "Rear deck", door_l: "Left door", door_r: "Right door",
  front_bumper: "Front bumper", rear_bumper: "Rear bumper", fenders: "Fenders", skirts: "Side skirts",
  front_wing: "Front wing", rear_wing: "Rear wing", splitter: "Front splitter", diffuser: "Diffuser",
  rims: "Rims", tyres: "Tyres", brakes: "Brakes", suspension: "Suspension", exhaust: "Exhaust",
  front_lights: "Headlights", rear_lights: "Tail lights", mirrors: "Mirrors", glass: "Windows",
  wipers: "Wipers", plates: "Number plates", cockpit: "Cockpit", steering: "Steering wheel",
};
export type Role = keyof typeof names;
export type Piece = [indices: number, role: Role, evidence: "name" | "shape" | "other"];
export interface PieceInfo {
  stockId?: number;
  label?: string;
  role: Role;
  source: Piece[2];
  material: number;
  min: [number, number, number];
  max: [number, number, number];
}

/** Overall width, height and length in mm, in the unmodified car's frame. */
export function partSize(pieces: PieceInfo[]) {
  if (!pieces.length) return;
  return [0, 1, 2].map(axis => {
    let min = Infinity, max = -Infinity;
    for (const piece of pieces) {
      min = Math.min(min, piece.min[axis]);
      max = Math.max(max, piece.max[axis]);
    }
    return Math.round((max - min) * 1000);
  });
}
export type Assignments = Record<number, Role>;
export interface Inspection {
  spread: number;
  selected?: Role;
  picked?: number;
  hidden: ReadonlySet<number>;
  solo: boolean;
  edits: Assignments;
}

/** Ease the assembly offsets to rest at both ends, including a mid-flight reversal. */
export function assemblySpread(from: number, to: number, progress: number) {
  return THREE.MathUtils.lerp(from, to, THREE.MathUtils.smoothstep(progress, 0, 1));
}

// Maximum display offsets in metres, away from the chassis on the side of each part.
// These transforms are for inspection only. The original model stays in its own frame.
const shifts: Record<Role, [number, number, number]> = {
  body: [0,0,0], hood: [0,1.05,-.28], trunk: [0,.83,.4], door_l: [-1.12,.18,0], door_r: [1.12,.18,0],
  front_bumper: [0,.08,-1.06], rear_bumper: [0,.08,1.06], fenders: [.83,.46,0], skirts: [1.28,0,0],
  front_wing: [0,.52,-1.08], rear_wing: [0,1.42,.84], splitter: [0,0,-1.54], diffuser: [0,0,1.53],
  rims: [.97,.02,0], tyres: [1.53,.02,0], brakes: [.61,.02,0], suspension: [.26,.02,0], exhaust: [0,0,.7],
  front_lights: [.19,.4,-.83], rear_lights: [.19,.4,.83], mirrors: [1.45,.53,0], glass: [0,.62,0],
  wipers: [0,.78,-.13], plates: [0,.15,1.6], cockpit: [0,0,0], steering: [0,.55,-.06],
};
type Surface = THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
type Segment = {id: number; offset: number; indices: THREE.TypedArray; side: number; end: number};
type Slice = {role: Role; surface: Surface; coat?: THREE.MeshStandardMaterial; shift: THREE.Vector3; pieces: Segment[]};

function displacement(out: THREE.Vector3, role: Role, piece: Segment) {
  const [x, y, z] = shifts[role];
  return out.set(role === "door_l" || role === "door_r" ? x : x * piece.side, y, role === "plates" ? z * piece.end : z);
}

function selected(state: Inspection, role: Role, id: number) {
  return state.picked == null ? role === state.selected : id === state.picked;
}

/** Regroup the original index ranges into draws, sharing the stock vertices and paint. */
export class PartLayout {
  readonly group = new THREE.Group();
  readonly profile: PieceInfo[] = [];
  private readonly sources = new Map<Surface, Segment[]>();
  private readonly slices = new Map<Surface, Slice>();
  private readonly framing = new THREE.Box2();
  private centred = false;
  private readonly accent = new THREE.MeshStandardMaterial({
    color: 0x3be4d3, emissive: 0x08605b, roughness: .34, metalness: .28, side: THREE.DoubleSide,
  });
  private previous: Inspection | null = null;
  private painted: ReadonlyMap<Surface, PaintedSurface> = new Map();
  private readonly overlays = new Set<Surface>();
  private readonly mounted: THREE.BufferGeometry[] = [];

  paint(painted: ReadonlyMap<Surface, PaintedSurface>) {
    this.painted = painted;
    this.previous = null;
  }

  /** Bake only the add-on's local transform. Its assembled mesh remains untouched. */
  mount(mesh: Surface, transform: THREE.Matrix4, role: Role, label: string) {
    const geometry = mesh.geometry.clone().applyMatrix4(transform);
    if (!geometry.index) geometry.setIndex(Array.from({length:geometry.attributes.position.count}, (_,i) => i));
    this.mounted.push(geometry);
    const copy = new THREE.Mesh(geometry,mesh.material);
    copy.userData.corner = mesh.userData.corner;
    copy.userData.cap = mesh.userData.cap;
    copy.castShadow = mesh.castShadow;
    copy.receiveShadow = mesh.receiveShadow;
    this.add(copy, [[geometry.index!.count, role, "name"]], -1, label);
  }

  surfaces() {
    return [...this.sources.keys()].filter(mesh => !this.overlays.has(mesh));
  }

  rim(mesh: Surface, counts: number[], corner: string) {
    // Donor emblems and hardware can use their own non-paintable material.
    // They arrive without paint islands but still travel with the rim.
    const islands = counts.length ? counts : [mesh.geometry.index!.count];
    this.add(mesh, islands.map(n => [n,"rims","shape"]), -1, "Fitted rim · "+corner);
  }

  add(mesh: Surface, ranges: Piece[], material: number, origin: number | string = this.profile.length) {
    const {index, attributes: {position}} = mesh.geometry;
    const sections: Segment[] = [];
    let start = 0;
    const vertex = new THREE.Vector3();
    for (const [count, role, source] of ranges) {
      // Use the entire island for handedness. A bolt near a wheel may have its first point on the inboard edge.
      const indices = index!.array.subarray(start, start + count);
      let x = 0, z = 0;
      const box = new THREE.Box3();
      for (const i of indices) {
        vertex.fromBufferAttribute(position, i);
        box.expandByPoint(vertex);
        x += vertex.x;
        z += vertex.z;
      }
      sections.push({id: this.profile.length, offset:start, indices, side: x < 0 ? -1 : 1, end: z < 0 ? -1 : 1});
      const identity = typeof origin === "string" ? {label:origin} : {stockId:origin+sections.length-1};
      this.profile.push({...identity, role, source, material, min: box.min.toArray(), max: box.max.toArray()});
      start += count;
    }
    if (start !== index!.count) throw new Error("Missing garage geometry");
    this.sources.set(mesh, sections);
  }

  /** Tread and lettering share their underlying tyre's piece IDs. The overlay's
   * triangles follow the source order, even when they have separate UVs. */
  overlay(source: Surface, mesh: Surface, offsets: number[]) {
    const pieces: Segment[] = [];
    const index = mesh.geometry.index?.array ?? Uint32Array.from({length:offsets.length*3}, (_,i) => i);
    let end = 0, cursor = 0;
    for (const piece of this.sources.get(source)!) {
      end += piece.indices.length;
      const first = cursor;
      while (cursor < offsets.length && offsets[cursor] < end) cursor++;
      if (first < cursor) pieces.push({...piece, indices:index.subarray(first*3, cursor*3)});
    }
    this.sources.set(mesh, pieces);
    this.overlays.add(mesh);
  }

  private clear() {
    this.group.clear();
    for (const mesh of this.slices.keys()) disposeIndexView(mesh.geometry);
    this.slices.clear();
  }

  private arrange(state: Inspection) {
    this.clear();
    const shift = new THREE.Vector3();
    for (const [surface, pieces] of this.sources) {
      const batches = new Map<string, Slice>();
      const paint = this.painted.get(surface);
      let start = 0;
      for (const piece of pieces) {
        const offset = start;
        start += piece.indices.length;
        if (state.hidden.has(piece.id)) continue;
        const role = state.edits[piece.id] ?? this.profile[piece.id].role;
        displacement(shift, role, piece);
        const key = [role, shift.x, shift.z, state.picked === piece.id].join("/");
        // Paint ranges can cut across a connected island. Split its draws by
        // material while retaining one inspector ID for all of its triangles.
        for (let i=offset; i<start;) {
          const slot = paint?.slots[i] ?? 0;
          let end = start;
          if (paint) {
            end = i+3;
            while (end < start && paint.slots[end] === slot) end += 3;
          }
          const batch = key+"/"+slot;
          if (!batches.has(batch)) batches.set(batch, {role, surface, coat:paint?.materials[slot], shift:shift.clone(), pieces:[]});
          batches.get(batch)!.pieces.push(i === offset && end === start ? piece :
            {...piece, offset:i, indices:piece.indices.subarray(i-offset,end-offset)});
          i = end;
        }
      }
      for (const slice of batches.values()) {
        const geometry = new THREE.BufferGeometry();
        for (const [name, attr] of Object.entries(surface.geometry.attributes)) geometry.setAttribute(name, attr);
        const indices = new Uint32Array(slice.pieces.reduce((n, p) => n+p.indices.length, 0));
        let offset = 0;
        for (const p of slice.pieces) { indices.set(p.indices, offset); offset += p.indices.length; }
        geometry.setIndex(new THREE.BufferAttribute(indices, 1));
        const mesh = new THREE.Mesh(geometry, surface.material);
        mesh.userData.corner = surface.userData.corner;
        mesh.userData.paintDetail = surface.userData.paintDetail;
        mesh.pivot = surface.pivot;
        this.group.add(mesh);
        this.slices.set(mesh, slice);
      }
    }
  }

  apply(state: Inspection) {
    if (this.previous?.edits !== state.edits || this.previous.picked !== state.picked ||
        this.previous.hidden !== state.hidden) this.arrange(state);
    this.previous = state;
    for (const [mesh, slice] of this.slices) {
      const focused = selected(state, slice.role, slice.pieces[0].id);
      mesh.visible = (!state.solo || focused) && (!this.overlays.has(slice.surface) || slice.surface.visible);
      mesh.position.copy(slice.shift).multiplyScalar(state.spread);
      mesh.material = focused && !state.solo ? this.accent : slice.coat ?? slice.surface.material;
      mesh.castShadow = slice.surface.castShadow;
      mesh.receiveShadow = slice.surface.receiveShadow;
    }
  }

  /** Shared index buffers at the original mounting position, also during isolation. */
  selection() {
    const result: THREE.BufferGeometry[] = [];
    if (this.previous) for (const [mesh, slice] of this.slices)
      if (!this.overlays.has(slice.surface) && selected(this.previous, slice.role, slice.pieces[0].id)) result.push(mesh.geometry);
    return result;
  }

  /** Fit the camera to the projected corners of each piece. Keep the same framing
   * while hiding pieces so restoring a bumper or spoiler never puts it offscreen. */
  frame(camera: THREE.PerspectiveCamera, origin: THREE.Vector3, width: number, height: number, state: Inspection | null) {
    this.centred = false;
    camera.updateMatrixWorld();
    const box = this.framing.makeEmpty(), corner = new THREE.Vector3(), shift = new THREE.Vector3();
    const projected = new THREE.Vector2();
    for (const pieces of this.sources.values()) for (const piece of pieces) {
      const {id} = piece;
      const {min, max, role} = this.profile[id];
      const group = state?.edits[id] ?? role;
      if (state?.solo && (state.hidden.has(id) || !selected(state, group, id))) continue;
      displacement(shift, group, piece).multiplyScalar(state?.spread ?? 0).add(origin);
      for (let i=0; i<8; i++) {
        corner.set(i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]);
        corner.add(shift).applyMatrix4(camera.matrixWorldInverse);
        if (-corner.z > camera.near) box.expandByPoint(projected.set(corner.x/-corner.z, corner.y/-corner.z));
      }
    }
    this.resize(camera, width, height);
  }

  /** A square around the orbit target keeps a small paint detail centred as the view resizes. */
  closeUp(camera: THREE.PerspectiveCamera, width: number, height: number, span: number, distance: number) {
    this.centred = true;
    const half = span/(2*distance);
    this.framing.min.set(-half, -half);
    this.framing.max.set(half, half);
    this.resize(camera, width, height);
  }

  /** Reuse the last automatic framing after a manual orbit or zoom. Restoring
   * the window size then returns to exactly the same projection. */
  resize(camera: THREE.PerspectiveCamera, width: number, height: number) {
    const box = this.framing;
    if (box.isEmpty()) return;
    // Reserve room above and below for the title and camera buttons. The
    // horizontal margin also accommodates the workshop's bolt-on parts.
    const top = Math.min(height*.24, width < 590 ? 96 : 134);
    const bottom = Math.min(height*.16, 68);
    const centre = box.getCenter(new THREE.Vector2());
    const size = box.getSize(new THREE.Vector2());
    const pixels = Math.min(width * .86 / size.x, (height-top-bottom) / size.y, height * 3);
    camera.fov = THREE.MathUtils.radToDeg(2*Math.atan(height/(2*pixels)));
    const shift = this.centred ? 0 : (bottom-top)/2;
    camera.setViewOffset(width, height, centre.x*pixels, -centre.y*pixels + shift, width, height);
  }

  surfaceOffset(source:Surface, offset:number) {
    for (const [mesh,slice] of this.slices)
      if (mesh.visible && slice.surface===source && slice.pieces.some(p=>offset>=p.offset && offset<p.offset+p.indices.length))
        return mesh.position;
  }

  /** Rims and rubber travel different distances from the same hub when exploded. */
  wheelOffset(corner: string, role: Role) {
    for (const [mesh,slice] of this.slices)
      if (mesh.visible && mesh.userData.corner === corner && slice.role === role) return mesh.position;
  }

  /** The exploded view only translates pieces, so each local box stays axis-aligned. */
  bounds() {
    const box = new THREE.Box3(), point = new THREE.Vector3();
    for (const [mesh, slice] of this.slices) if (mesh.visible) {
      for (const {id} of slice.pieces) {
        const {min, max} = this.profile[id];
        box.expandByPoint(point.fromArray(min).add(mesh.position));
        box.expandByPoint(point.fromArray(max).add(mesh.position));
      }
    }
    return box;
  }

  pick(ray: THREE.Raycaster) {
    return this.hit(ray)?.id;
  }

  hit(ray: THREE.Raycaster, painting = false) {
    const targets = [...this.slices].filter(([mesh,slice]) => mesh.visible && !this.overlays.has(slice.surface)).map(([mesh]) => mesh);
    const hits = ray.intersectObjects(targets, false);
    const hit = paintHit(hits, painting);
    if (!hit || hit.faceIndex == null) return;
    let offset = hit.faceIndex * 3;
    const {surface, pieces} = this.slices.get(hit.object as Surface)!;
    for (const piece of pieces) {
      if (offset < piece.indices.length) return {id:piece.id, surface, offset:piece.offset+offset,
        point:hit.object.worldToLocal(hit.point)};
      offset -= piece.indices.length;
    }
  }

  preview(id: number, hover: GarageHover) {
    for (const [mesh, slice] of this.slices) {
      if (!mesh.visible || this.overlays.has(slice.surface)) continue;
      for (const piece of slice.pieces) if (piece.id === id) hover.add(slice.surface, piece.indices, mesh.position);
    }
  }

  reset() {
    this.clear();
    for (const geometry of this.mounted) geometry.dispose();
    this.mounted.length = 0;
    this.sources.clear();
    this.overlays.clear();
    this.profile.length = 0;
    this.previous = null;
  }

  dispose() {
    this.reset();
    this.accent.dispose();
  }
}
