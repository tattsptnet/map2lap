import type {Wheel} from "./raceCarAssets";
import type {GarageHover} from "./garageHover";
import * as THREE from "three";
import {paintValues, rgb, type Coats, type Finish, type PaintPick, type PaintRange, type PaintRegion} from "./garagePaint";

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

/** Preserve the original carbon detail shader while changing the diffuse pigment. */
function skinCoat(base: THREE.MeshStandardMaterial, coat: Finish, pigment: string) {
  const mat = new THREE.MeshPhysicalMaterial({...paintValues(coat), map:base.map});
  mat.customProgramCacheKey = () => "garage-skin";
  mat.onBeforeCompile = (shader, renderer) => {
    base.onBeforeCompile(shader, renderer);
    const key = rgb(pigment);
    shader.uniforms.skinKey = {value:new THREE.Vector3().fromArray(key).divideScalar(Math.max(...key))};
    shader.uniforms.skinTarget = {value:new THREE.Vector3().fromArray(rgb(coat.color)).divideScalar(Math.max(...key))};
    // Same sRGB colour ratios, alpha and edge falloff as garagecoats._recolour.
    shader.fragmentShader = "uniform vec3 skinKey, skinTarget;\n" +
      shader.fragmentShader.replace("#include <map_fragment>", `
        #include <map_fragment>
        vec3 encoded = sRGBTransferOETF(vec4(sampledDiffuseColor.rgb, 1.)).rgb;
        float peak = max(max(encoded.r, encoded.g), encoded.b);
        vec3 delta = abs(encoded / max(peak, 1./255.) - skinKey);
        float error = max(max(delta.r, delta.g), delta.b);
        float weight = clamp((.36-error)/.18, 0., 1.) * clamp((sampledDiffuseColor.a-.5)*4., 0., 1.);
        diffuseColor.rgb = sRGBTransferEOTF(vec4(mix(encoded, min(vec3(1.), skinTarget*peak), weight), 1.)).rgb;
      `);
  };
  return mat;
}

/** Tint the original thread texture around its mean brightness, as in garagecoats._weave. */
function carbonCoat(map: THREE.Texture, coat: Finish, original: string, weave?: THREE.Texture | null, repeat=1) {
  const mat = new THREE.MeshPhysicalMaterial({...paintValues(coat), map});
  mat.customProgramCacheKey = () => weave ? "garage-weave-detail" : "garage-weave";
  mat.onBeforeCompile = shader => {
    const mid = new THREE.Vector3().fromArray(rgb(original)).dot(new THREE.Vector3(.299,.587,.114));
    // Keep a nonzero range for shadows and highlights even on black or white maps.
    shader.uniforms.weaveMid = {value:THREE.MathUtils.clamp(mid,1,254)/255};
    shader.uniforms.weaveTint = {value:new THREE.Vector3().fromArray(rgb(coat.color)).divideScalar(255)};
    if (weave) {
      shader.uniforms.weaveMap = {value:weave};
      shader.uniforms.weaveRepeat = {value:repeat};
    }
    shader.fragmentShader = "uniform vec3 weaveTint; uniform float weaveMid;\n" +
      (weave ? "uniform sampler2D weaveMap; uniform float weaveRepeat;\n" : "") +
      shader.fragmentShader.replace("#include <map_fragment>", `
        #include <map_fragment>
        vec3 thread = ${weave ? "texture2D(weaveMap, vMapUv * weaveRepeat).rgb" : "sampledDiffuseColor.rgb"};
        float grey = dot(sRGBTransferOETF(vec4(thread,1.)).rgb,vec3(.299,.587,.114));
        vec3 tinted = weaveTint * min(grey/weaveMid,1.) + (vec3(1.)-weaveTint)*max(0.,(grey-weaveMid)/(1.-weaveMid));
        vec3 fibre = sRGBTransferEOTF(vec4(tinted,1.)).rgb;
        ${weave ? "diffuseColor.rgb *= mix(fibre,vec3(1.),sampledDiffuseColor.a);" : "diffuseColor.rgb = fibre;"}
      `);
  };
  return mat;
}

type Grain = {weave?:THREE.Texture | null; repeat?:number; detailMid?:number};

/** Match garagecoats.detail_material. Keep the texture's contrast without a second layer of dark pigment. */
export function tintedPart(base: THREE.MeshStandardMaterial, color: string, spec?: Grain) {
  const mat = base.clone();
  mat.color.set(0xffffff);
  if (!base.map) {
    mat.color.set(color);
    return mat;
  }
  const grain = spec?.weave && spec.detailMid != null;
  mat.customProgramCacheKey = () => grain ? "garage-grain" : "garage-detail-"+base.customProgramCacheKey();
  mat.onBeforeCompile = (shader, renderer) => {
    if (grain) {
      shader.uniforms.grainMap = {value:spec.weave};
      shader.uniforms.grainRepeat = {value:spec.repeat ?? 1};
      shader.uniforms.grainMid = {value:spec.detailMid};
      shader.fragmentShader = "uniform sampler2D grainMap; uniform float grainRepeat; uniform float grainMid;\n"+shader.fragmentShader;
    } else base.onBeforeCompile(shader, renderer);
    shader.uniforms.partTint = {value:new THREE.Vector3().fromArray(rgb(color)).divideScalar(255)};
    shader.fragmentShader = "uniform vec3 partTint;\n"+shader.fragmentShader.replace("#include <map_fragment>", `
      #include <map_fragment>
      vec3 originalRGB = sRGBTransferOETF(vec4(sampledDiffuseColor.rgb, 1.)).rgb;
      float value = dot(originalRGB, vec3(.299, .587, .114));
      float relief = .45 + .55 * sqrt(value/(.25 + .75*value));
      diffuseColor.rgb = sRGBTransferEOTF(vec4(partTint * relief, 1.)).rgb;
      ${grain ? `
        vec3 grainRGB = sRGBTransferOETF(texture2D(grainMap, vMapUv * grainRepeat)).rgb;
        float contrast = (dot(grainRGB, vec3(.299,.587,.114))-grainMid)/max(grainMid,.1);
        float shade = min(1., .94 + .4*contrast);
        vec3 grainLight = sRGBTransferEOTF(vec4(vec3(shade),1.)).rgb;
        diffuseColor.rgb *= mix(grainLight,vec3(1.),sampledDiffuseColor.a);
      ` : ""}
    `);
  };
  return mat;
}

/** Read one cutout texel without unpacking e.g. a whole DXT5 grille on every hover. Pure. */
function cutout(map: THREE.Texture, uv: THREE.Vector2, cutoff: number) {
  if (!(map instanceof THREE.DataTexture || map instanceof THREE.CompressedTexture) || !map.image) return false;
  const {width,height} = map.image;
  const {x:u,y:v} = map.transformUv(uv.clone());
  const x = Math.min(width-1,Math.floor(u*width)), y = Math.min(height-1,Math.floor(v*height));
  if (map instanceof THREE.DataTexture && map.image.data && map.format === THREE.RGBAFormat && map.type === THREE.UnsignedByteType)
    return map.image.data[4*(y*width+x)+3] < cutoff*255;
  if (!(map instanceof THREE.CompressedTexture)) return false;
  // Both DDS formats store alpha in the first eight bytes of each 4x4 block.
  const pixels = map.mipmaps[0].data;
  const block = 16*((y>>2)*Math.ceil(width/4)+(x>>2));
  const i = (y%4)*4+x%4;
  if (map.format === THREE.RGBA_S3TC_DXT3_Format)
    return ((pixels[block+(i>>1)] >> (4*(i%2))) & 15) < cutoff*15;
  if (map.format !== THREE.RGBA_S3TC_DXT5_Format) return false;
  const a = pixels[block], b = pixels[block+1], byte = block+2+(3*i>>3);
  const k = ((pixels[byte] | pixels[byte+1]<<8) >> (3*i%8)) & 7;
  // DXT5 uses six interpolants or four plus fully transparent and opaque.
  const steps = a > b ? 7 : 5;
  const alpha = k === 0 ? a : k === 1 ? b : k > steps ? (k-6)*255 : a+(b-a)*(k-1)/steps;
  return alpha < cutoff*255;
}

/** Skip holes in the visible surface before testing the distance to a decal film. */
export function paintHit(hits: THREE.Intersection[], painting = true) {
  let front: number | undefined;
  for (const hit of hits) {
    const material = (hit.object as Surface).material;
    if (material.alphaTest && material.map && hit.uv && cutout(material.map,hit.uv,material.alphaTest)) continue;
    if (!painting) return hit;
    front ??= hit.distance;
    // At grazing angles a decal a few millimetres above the shell can be a centimetre away along the ray.
    if (hit.distance - front > .015) break;
    if (hit.object.userData.paintDetail || !/decal|sponsor|sticker|logo/i.test(material.name)) return hit;
  }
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
  private readonly finishes = new Map<string, THREE.MeshStandardMaterial>();

  add(source: Surface, material: number, pieces: number, rows?: PaintRange[], wheel?: Wheel, start = this.regions.length,
      insert?: Insert, details?: {start:number; rows:PaintRange[]}) {
    if (!rows?.length && !details) return;
    if (details) source.userData.paintDetail = true;
    if (wheel) this.wheels.set(wheel.corner, wheel);
    const collect = (entries:PaintRange[], first:number, tint:boolean) => entries.map(([piece, zone, runs, hardware, axle, panel], i) => {
      const id = panel?.id ?? first+i;
      const box = regionBounds(source.geometry, runs);
      this.boxes[id] = box;
      this.regions[id] = {piece: pieces+piece, zone, hardware:hardware ?? undefined, axle:axle ?? undefined, material, tint, parent:panel?.parent,
        span:box.min.distanceTo(box.max), centreX:(box.min.x+box.max.x)/2, corner: wheel?.corner, size: wheel?.size, area: wheel && rimArea(box, wheel),
        sidewall: zone === "tyres" && !!wheel?.sidewall};
      if (panel?.paired) {
        this.regions[id-1].peer = id;
        this.regions[id].peer = id-1;
      }
      if (zone === "grille") {
        // Upright bars are tall and narrow in front view, unlike the surrounding rings.
        this.regions[id].slat = box.max.y-box.min.y > 2*(box.max.x-box.min.x);
      }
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
    const zones = collect(rows ?? [],start,false);
    if (details) zones.push(...collect(details.rows,details.start,true));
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
    return this.hit(ray,stock,rims,caps).paint;
  }

  private printable(id:number) {
    const region = this.regions[id];
    return region && !region.tint && !region.corner && !["grille","suspension","rims","tyres"].includes(region.zone);
  }

  decalSurface(id:number) {
    if (!this.printable(id)) return;
    for (const {source,zones} of this.batches) {
      const zone = zones.find(z=>z.id===id);
      if (zone) return {source,...zone};
    }
  }

  *decalSurfaces(centre:THREE.Vector3,radius:number) {
    for (const {source,zones} of this.batches) for (const zone of zones) {
      if (this.printable(zone.id) && this.boxes[zone.id].distanceToPoint(centre)<=radius) yield {source,...zone};
    }
  }

  hit(ray: THREE.Raycaster, stock: THREE.Group, rims: Map<Surface, Wheel["corner"]>, caps: THREE.Group) {
    stock.updateWorldMatrix(true, true);
    caps.updateWorldMatrix(true, true);
    const objects = stock.children.filter(mesh => !this.hidden.has(mesh) &&
      (mesh.visible || this.painted.has(mesh as Surface)));
    const hits = ray.intersectObjects(caps.visible ? [...objects, ...caps.children] : objects, false);
    const hit = paintHit(hits);
    if (hit?.faceIndex == null) return {};
    if (hit.object.parent === caps) return {paint:hit.object.name as Wheel["corner"]};
    const offset = hit.faceIndex*3, point = hit.object.worldToLocal(hit.point);
    return {paint:this.resolve(hit.object as Surface,offset,rims,point),offset,point};
  }

  /** Translate a hit in either layout back to the exact source triangle. */
  resolve(surface: Surface, index: number, rims: Map<Surface, Wheel["corner"]>, point: THREE.Vector3): PaintPick | undefined {
    if (surface.userData.brake) return {brake:surface.userData.brake,corner:surface.userData.corner};
    if (surface.userData.cap) return surface.userData.cap;
    const batch = this.batches.find(b => b.source === surface);
    const zone = batch?.zones.find(({runs}) => {
      for (let i=0; i<runs.length; i+=2) if (index >= runs[i] && index < runs[i]+runs[i+1]) return true;
      return false;
    });
    const corner = this.inserts.get(surface)?.corner ?? rims.get(surface);
    const wheel = corner && this.wheels.get(corner);
    // Keep individual fasteners and isolated caps pickable. On a continuous
    // face or decal plane the central tenth of the tyre radius opens Caps.
    if (wheel && (!zone || this.regions[zone.id].area !== "hub")) {
      if (Math.hypot(point.y-wheel.pivot[1], point.z-wheel.pivot[2]) <= .11*wheel.radius) return corner;
    }
    return zone?.id;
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

  apply(coats: Coats, paints: (Grain & {detail: string | null; shader: string; pigment?:string | null;
        baseColor?:string | null})[], original = false,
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
        const tint = this.regions[id].tint;
        const key = source.material.uuid + (tint ? "tint"+coat.color : JSON.stringify(coat));
        used.add(key);
        if (!this.finishes.has(key)) {
          const spec = paints[material], base = source.material;
          const finish = tint ? tintedPart(base,coat.color,spec)
            : !coat.cover && this.regions[id].zone === "carbon" && base.map && spec?.baseColor
            ? carbonCoat(base.map,coat,spec.baseColor,spec.weave,spec.repeat)
            : !coat.cover && spec?.pigment && base.map ? skinCoat(base,coat,spec.pigment)
            : lacquer(coat,base.map,insert?.masked ?? !!spec?.detail,spec?.shader === "ksTyres",base.alphaTest);
          this.finishes.set(key, finish);
        }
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
