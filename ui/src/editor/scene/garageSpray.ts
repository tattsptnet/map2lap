import type {Wheel} from "./raceCarAssets";
import type {GarageHover} from "./garageHover";
import * as THREE from "three";
import {paintValues, rgb, type Coats, type Finish, type PaintRange, type PaintRegion} from "./garagePaint";

type Surface = THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
type Insert = {mesh: Surface; corner: Wheel["corner"]; counts: number[]; start: number; revision: string;
  color?: string | null; masked: boolean};
type Zone = {id: number; runs: number[]};
export type PaintedSurface = {slots: Uint32Array; materials: THREE.MeshStandardMaterial[]};

/** The same metal grain as garagecoats._swatch. Original livery alpha masks only the base colour. */
function swatch(coat: Finish) {
  const values = new Uint8ClampedArray(64*64*4);
  const c = rgb(coat.color);
  for (let i=0; i<64*64; i++) {
    const seed = ((i+1)*16807 % 2147483647)*16807 % 2147483647;
    const grain = (seed%255-127)*coat.metal/100*.17;
    for (let k=0; k<3; k++) values[i*4+k] = Math.floor(c[k]+grain+.5);
    values[i*4+3] = 255;
  }
  const map = new THREE.DataTexture(new Uint8Array(values.buffer), 64, 64);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.colorSpace = THREE.SRGBColorSpace;
  map.generateMipmaps = true;
  map.magFilter = THREE.LinearFilter;
  map.minFilter = THREE.LinearMipmapLinearFilter;
  map.needsUpdate = true;
  return map;
}

export function lacquer(coat: Finish, map: THREE.Texture | null, masked: boolean, tyre: boolean, alphaTest = 0) {
  const detail = swatch(coat);
  const repeat = 80-.68*coat.flakes;
  // Alpha-tested coils use the diffuse alpha for the gaps between windings.
  const source = (!coat.cover || alphaTest > 0) && map;
  const mat = new THREE.MeshPhysicalMaterial({...paintValues(coat), alphaTest, map: source || detail});
  if (!source) detail.repeat.setScalar(repeat);
  else {
    // Match garagecoats.tint on tyres and dark spring shells with painted windings.
    const lift = tyre || coat.cover;
    mat.customProgramCacheKey = () => masked ? "garage-masked" : lift ? "garage-lift" : "garage-solid";
    mat.onBeforeCompile = shader => {
      shader.uniforms.paintDetail = {value: detail};
      shader.uniforms.paintRepeat = {value: repeat};
      const shade = lift ? ".5 + 2." : ".12 + 1.12";
      const formula = masked
        ? "diffuseColor.rgb *= mix(basePaint, vec3(1.), sampledDiffuseColor.a);"
        : `vec3 encoded = sRGBTransferOETF(vec4(sampledDiffuseColor.rgb, 1.)).rgb;
           float shade = min(1., ${shade}*dot(encoded, vec3(.299, .587, .114)));
           diffuseColor.rgb = basePaint * pow(shade, 2.2);`;
      shader.fragmentShader = "uniform sampler2D paintDetail; uniform float paintRepeat;\n" +
        shader.fragmentShader.replace("#include <map_fragment>", `
          #include <map_fragment>
          vec3 basePaint = texture2D(paintDetail, vMapUv * paintRepeat).rgb;
          ${formula}
        `);
    };
  }
  mat.addEventListener("dispose", () => detail.dispose());
  return mat;
}

/** Bounds of just the painted triangles. A welded piece can also contain other panels. Pure. */
function regionBounds({index, attributes}: THREE.BufferGeometry, runs: number[]) {
  const box = new THREE.Box3(), vertex = new THREE.Vector3();
  for (let i=0; i<runs.length; i+=2) {
    for (let n=runs[i]; n<runs[i]+runs[i+1]; n++)
      box.expandByPoint(vertex.fromBufferAttribute(attributes.position, index!.getX(n)));
  }
  return box;
}

/** Estimate detail groups in the plane of the wheel. Pure. */
function rimArea(box: THREE.Box3, {pivot, radius}: Wheel) {
  const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
  // A third of the rolling radius covers a typical centre cap and bolt circle.
  // Large caps or short individual spokes can cross that boundary, so keep individual picks.
  const hub = radius/3;
  if (Math.max(size.y, size.z) > hub) return "main";
  return Math.hypot(centre.y-pivot[1], centre.z-pivot[2]) < hub ? "hub" : "outer";
}

/** One alternate draw per painted material, sharing the stock attributes and exact face IDs. */
export class Spray {
  private readonly inserts = new Map<THREE.Object3D, Insert>();
  private stockCount = 0;
  private readonly hidden = new Set<THREE.Object3D>();
  private readonly wheels = new Map<Wheel["corner"], Wheel>();
  private readonly boxes: THREE.Box3[] = [];
  readonly regions: PaintRegion[] = [];
  readonly group = new THREE.Group();
  readonly painted = new Map<Surface, PaintedSurface>();
  private readonly batches: {source: Surface; copy: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial[]>;
    zones: Zone[]; material: number; partition?: string; slots?: Uint32Array; insert?: Insert}[] = [];
  private readonly finishes = new Map<string, THREE.MeshPhysicalMaterial>();

  add(source: Surface, material: number, pieces: number, rows?: PaintRange[], wheel?: Wheel, start = this.regions.length, insert?: Insert) {
    if (!rows?.length) return;
    if (wheel) this.wheels.set(wheel.corner, wheel);
    const zones = rows.map(([piece, zone, runs, hardware, axle], i) => {
      const id = start+i;
      const box = regionBounds(source.geometry, runs);
      this.boxes[id] = box;
      this.regions[id] = {piece: pieces+piece, zone, hardware, axle, material, corner: wheel?.corner, size: wheel?.size, area: wheel && rimArea(box, wheel),
        sidewall: zone === "tyres" && !!wheel?.sidewall};
      if (zone === "rims" && wheel) {
        const [,y,z] = wheel.pivot;
        // A central island takes precedence over the whole face. Individual
        // bolts can be in the hub area but their bounds do not span the axle.
        if (box.min.y < y && box.max.y > y && box.min.z < z && box.max.z > z)
          this.regions[id].centre = Math.max(box.max.y-box.min.y, box.max.z-box.min.z);
      }
      if (insert) this.regions[id].fitted = {index: insert.start+i, revision: insert.revision, color: insert.color};
      return {id, runs};
    });
    const geometry = new THREE.BufferGeometry();
    for (const [k,v] of Object.entries(source.geometry.attributes)) geometry.setAttribute(k, v);
    const copy = new THREE.Mesh(geometry, [] as THREE.MeshStandardMaterial[]);
    copy.userData.corner = source.userData.corner;
    copy.pivot = source.pivot;
    copy.visible = false;
    this.group.add(copy);
    this.batches.push({source, copy, zones, material, insert});
  }

  bounds(ids: number[]) {
    const box = new THREE.Box3();
    for (const id of ids) box.union(this.boxes[id]);
    return box;
  }

  /** Show the nearest matching wheel without narrowing the paint selection. Pure. */
  focus(ids: number[], eye: THREE.Vector3) {
    let nearest = Infinity, corner: PaintRegion["corner"];
    for (const id of ids) {
      if (!this.regions[id]?.corner) continue;
      const distance = this.boxes[id].distanceToPoint(eye);
      if (distance < nearest) {
        nearest = distance;
        corner = this.regions[id].corner;
      }
    }
    if (corner) {
      // Frame the same complete tyre for a bolt, a rim or the rubber itself.
      const {pivot, radius} = this.wheels.get(corner)!;
      const box = new THREE.Box3().setFromCenterAndSize(new THREE.Vector3(...pivot),
        new THREE.Vector3(0, 2*radius, 2*radius));
      return {box, corner};
    }
    return {box: this.bounds(ids.filter(id => this.regions[id])), corner};
  }

  replaceRims(stock: THREE.Group, originals: Map<Surface, Wheel["corner"]>, inserts: Insert[]) {
    if (!this.inserts.size) this.stockCount = this.regions.length;
    this.regions.length = this.boxes.length = this.stockCount;
    while (this.batches.at(-1)?.insert) {
      const {copy} = this.batches.pop()!;
      this.group.remove(copy);
      copy.geometry.dispose();
    }
    for (const {mesh} of this.inserts.values()) {
      stock.remove(mesh);
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
    for (const mesh of this.hidden) mesh.visible = true;
    this.inserts.clear();
    this.hidden.clear();
    for (const insert of inserts) {
      const {mesh, corner, counts} = insert;
      this.inserts.set(mesh, insert);
      stock.add(mesh);
      let offset = 0;
      const rows = counts.map((count, i): PaintRange => {
        const start = offset;
        offset += count;
        return [i, "rims", [start, count]];
      });
      this.add(mesh, -1, 0, rows, this.wheels.get(corner), this.regions.length, insert);
      for (const [original, side] of originals) if (side === corner) this.hidden.add(original);
    }
  }

  pick(ray: THREE.Raycaster, stock: THREE.Group, rims: Map<Surface, Wheel["corner"]>, caps: THREE.Group) {
    stock.updateWorldMatrix(true, true);
    caps.updateWorldMatrix(true, true);
    const objects = stock.children.filter(mesh => !this.hidden.has(mesh));
    const hit = ray.intersectObjects([...objects, ...caps.children], false)[0];
    if (hit?.faceIndex == null) return;
    if (hit.object.parent === caps) return hit.object.name as Wheel["corner"];
    const batch = this.batches.find(b => b.source === hit.object);
    const index = hit.faceIndex*3;
    const zone = batch?.zones.find(({runs}) => {
      for (let i=0; i<runs.length; i+=2) if (index >= runs[i] && index < runs[i]+runs[i+1]) return true;
      return false;
    });
    const corner = this.inserts.get(hit.object)?.corner ?? rims.get(hit.object as Surface);
    const wheel = corner && this.wheels.get(corner);
    // Keep individual fasteners and isolated caps pickable. On a continuous
    // face or decal plane the central tenth of the tyre radius opens Caps.
    if (wheel && (!zone || this.regions[zone.id].area !== "hub")) {
      const p = hit.object.worldToLocal(hit.point);
      if (Math.hypot(p.y-wheel.pivot[1], p.z-wheel.pivot[2]) <= .11*wheel.radius) return corner;
    }
    return zone && !this.regions[zone.id].hardware ? zone.id : undefined;
  }

  preview(ids: number[], hover: GarageHover) {
    const selected = new Set(ids);
    for (const {source, zones} of this.batches) {
      if (this.hidden.has(source)) continue;
      const index = source.geometry.index!.array;
      for (const {id, runs} of zones) {
        if (!selected.has(id)) continue;
        for (let i=0; i<runs.length; i+=2) hover.add(source, index.subarray(runs[i], runs[i]+runs[i+1]));
      }
    }
  }

  apply(coats: Coats, paints: {detail: string | null; shader: string}[], original = false,
        rims?: ReadonlyMap<Surface, Wheel["corner"]>, hideRims = false) {
    this.painted.clear();
    const used = new Set<string>();
    if (rims) for (const mesh of rims.keys()) mesh.visible = !hideRims;
    for (const mesh of this.hidden) mesh.visible = original && !hideRims;
    for (const {mesh} of this.inserts.values()) mesh.visible = !original && !hideRims;
    for (const batch of this.batches) {
      const {source, zones, copy, material, insert} = batch;
      if ((hideRims && (insert || rims?.has(source))) || (original ? !!insert : this.hidden.has(source))) {
        copy.visible = source.visible = false;
        continue;
      }
      const active = zones.filter(({id}) => coats[id]);
      copy.visible = active.length > 0;
      source.visible = !copy.visible;
      if (!copy.visible) continue;
      const materials = [source.material];
      const slots = new Map<string, number>();
      const assignments = active.map(({id}) => {
        const coat = coats[id];
        const key = source.material.uuid + JSON.stringify(coat);
        used.add(key);
        if (!this.finishes.has(key))
          this.finishes.set(key, lacquer(coat, source.material.map, insert?.masked ?? !!paints[material]?.detail,
            paints[material]?.shader === "ksTyres", source.material.alphaTest));
        if (!slots.has(key)) slots.set(key, materials.push(this.finishes.get(key)!)-1);
        return slots.get(key)!;
      });
      // Moving a colour slider changes uniforms only. Repartition when the set
      // of painted faces or their sharing between coats changes.
      const signature = active.map(({id}, i) => id+"="+assignments[i]).join(",");
      if (batch.partition !== signature) {
        batch.slots = regroup(copy.geometry, source.geometry.index!, active, assignments, materials.length);
        batch.partition = signature;
      }
      copy.material = materials;
      this.painted.set(source, {slots: batch.slots!, materials});
      copy.castShadow = source.castShadow;
      copy.receiveShadow = source.receiveShadow;
    }
    for (const [key, mat] of this.finishes) if (!used.has(key)) {
      mat.dispose();
      this.finishes.delete(key);
    }
  }

  dispose() {
    this.painted.clear();
    for (const mat of this.finishes.values()) mat.dispose();
    for (const {copy} of this.batches) copy.geometry.dispose();
    this.group.clear();
    this.finishes.clear();
  }
}

function regroup(geometry: THREE.BufferGeometry, index: THREE.BufferAttribute, zones: Zone[], slots: number[], count: number) {
  const labels = new Uint32Array(index.count);
  zones.forEach(({runs}, i) => {
    for (let j=0; j<runs.length; j+=2) labels.fill(slots[i], runs[j], runs[j]+runs[j+1]);
  });
  const sizes = new Uint32Array(count), offset = new Uint32Array(count);
  for (const s of labels) sizes[s]++;
  geometry.clearGroups();
  for (let i=0, start=0; i<count; i++) {
    offset[i] = start;
    if (sizes[i]) geometry.addGroup(start, sizes[i], i);
    start += sizes[i];
  }
  if (!geometry.index) geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(index.count), 1));
  const target = geometry.index!;
  for (let i=0; i<labels.length; i++) target.array[offset[labels[i]]++] = index.array[i];
  target.needsUpdate = true;
  return labels;
}
