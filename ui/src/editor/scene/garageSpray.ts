import type {Wheel} from "./raceCarAssets";
import type {GarageHover} from "./garageHover";
import * as THREE from "three";
import {paintValues, rgb, type Coats, type Finish, type PaintRange, type PaintRegion} from "./garagePaint";

type Surface = THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
type Zone = {id: number; runs: number[]};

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

function lacquer(coat: Finish, map: THREE.Texture | null, masked: boolean, tyre: boolean) {
  const detail = swatch(coat);
  const repeat = 80-.68*coat.flakes;
  const source = !coat.cover && map;
  const mat = new THREE.MeshPhysicalMaterial({...paintValues(coat), map: source || detail});
  if (!source) detail.repeat.setScalar(repeat);
  else {
    mat.customProgramCacheKey = () => masked ? "garage-masked" : tyre ? "garage-tyre" : "garage-solid";
    mat.onBeforeCompile = shader => {
      shader.uniforms.paintDetail = {value: detail};
      shader.uniforms.paintRepeat = {value: repeat};
      // Match garagecoats._diffuse, lifting dark rubber while keeping tread contrast.
      const shade = tyre ? ".5 + 2." : ".12 + 1.12";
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
  private readonly wheels = new Map<Wheel["corner"], Wheel>();
  private readonly boxes: THREE.Box3[] = [];
  readonly regions: PaintRegion[] = [];
  readonly group = new THREE.Group();
  private readonly batches: {source: Surface; copy: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial[]>;
    zones: Zone[]; material: number; partition?: string}[] = [];
  private readonly finishes = new Map<string, THREE.MeshPhysicalMaterial>();

  add(source: Surface, material: number, pieces: number, rows?: PaintRange[], wheel?: Wheel, start = this.regions.length) {
    if (!rows?.length) return;
    if (wheel) this.wheels.set(wheel.corner, wheel);
    const zones = rows.map(([piece, zone, runs], i) => {
      const id = start+i;
      const box = regionBounds(source.geometry, runs);
      this.boxes[id] = box;
      this.regions[id] = {piece: pieces+piece, zone, material, corner: wheel?.corner, area: wheel && rimArea(box, wheel),
        sidewall: zone === "tyres" && !!wheel?.sidewall};
      return {id, runs};
    });
    const geometry = new THREE.BufferGeometry();
    for (const [k,v] of Object.entries(source.geometry.attributes)) geometry.setAttribute(k, v);
    const copy = new THREE.Mesh(geometry, [] as THREE.MeshStandardMaterial[]);
    copy.visible = false;
    this.group.add(copy);
    this.batches.push({source, copy, zones, material});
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

  pick(ray: THREE.Raycaster, stock: THREE.Group) {
    stock.updateWorldMatrix(true, true);
    const hit = ray.intersectObjects(stock.children, false)[0];
    if (hit?.faceIndex == null) return;
    const batch = this.batches.find(b => b.source === hit.object);
    if (!batch) return;
    const index = hit.faceIndex*3;
    for (const {id, runs} of batch.zones)
      for (let i=0; i<runs.length; i+=2) if (index >= runs[i] && index < runs[i]+runs[i+1]) return id;
  }

  preview(ids: number[], hover: GarageHover) {
    const selected = new Set(ids);
    for (const {source, zones} of this.batches) {
      const index = source.geometry.index!.array;
      for (const {id, runs} of zones) {
        if (!selected.has(id)) continue;
        for (let i=0; i<runs.length; i+=2) hover.add(source, index.subarray(runs[i], runs[i]+runs[i+1]));
      }
    }
  }

  apply(coats: Coats, paints: {detail: string | null; shader: string}[]) {
    const used = new Set<string>();
    for (const batch of this.batches) {
      const {source, zones, copy, material} = batch;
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
          this.finishes.set(key, lacquer(coat, source.material.map, !!paints[material].detail, paints[material].shader === "ksTyres"));
        if (!slots.has(key)) slots.set(key, materials.push(this.finishes.get(key)!)-1);
        return slots.get(key)!;
      });
      // Moving a colour slider changes uniforms only. Repartition when the set
      // of painted faces or their sharing between coats changes.
      const signature = active.map(({id}, i) => id+"="+assignments[i]).join(",");
      if (batch.partition !== signature) {
        regroup(copy.geometry, source.geometry.index!, active, assignments, materials.length);
        batch.partition = signature;
      }
      copy.material = materials;
      copy.castShadow = source.castShadow;
      copy.receiveShadow = source.receiveShadow;
    }
    for (const [key, mat] of this.finishes) if (!used.has(key)) {
      mat.dispose();
      this.finishes.delete(key);
    }
  }

  dispose() {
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
}
