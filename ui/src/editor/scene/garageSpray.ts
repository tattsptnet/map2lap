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

function lacquer(coat: Finish, map: THREE.Texture | null, masked: boolean) {
  const detail = swatch(coat);
  const repeat = 80-.68*coat.flakes;
  const source = !coat.cover && map;
  const mat = new THREE.MeshPhysicalMaterial({...paintValues(coat), map: source || detail});
  if (!source) detail.repeat.setScalar(repeat);
  else {
    mat.customProgramCacheKey = () => masked ? "garage-masked" : "garage-solid";
    mat.onBeforeCompile = shader => {
      shader.uniforms.paintDetail = {value: detail};
      shader.uniforms.paintRepeat = {value: repeat};
      // On a single-map wheel retain the shadow values without the old hue.
      const formula = masked
        ? "diffuseColor.rgb *= mix(basePaint, vec3(1.), sampledDiffuseColor.a);"
        : `vec3 encoded = sRGBTransferOETF(vec4(sampledDiffuseColor.rgb, 1.)).rgb;
           float shade = min(1., .12 + 1.12*dot(encoded, vec3(.299, .587, .114)));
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

/** One alternate draw per painted material, sharing the stock attributes and exact face IDs. */
export class Spray {
  readonly regions: PaintRegion[] = [];
  readonly group = new THREE.Group();
  private readonly batches: {source: Surface; copy: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial[]>;
    zones: Zone[]; material: number; partition?: string}[] = [];
  private readonly finishes = new Map<string, THREE.MeshPhysicalMaterial>();

  add(source: Surface, material: number, pieces: number, rows?: PaintRange[]) {
    if (!rows?.length) return;
    const zones = rows.map(([piece, zone, runs]) => {
      const id = this.regions.length;
      this.regions.push({piece: pieces+piece, zone, material});
      return {id, runs};
    });
    const geometry = new THREE.BufferGeometry();
    for (const [k,v] of Object.entries(source.geometry.attributes)) geometry.setAttribute(k, v);
    const copy = new THREE.Mesh(geometry, [] as THREE.MeshStandardMaterial[]);
    copy.visible = false;
    this.group.add(copy);
    this.batches.push({source, copy, zones, material});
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

  apply(coats: Coats, paints: {detail: string | null}[]) {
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
          this.finishes.set(key, lacquer(coat, source.material.map, !!paints[material].detail));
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
