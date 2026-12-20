import * as THREE from "three";
import {DecalGeometry} from "three/addons/geometries/DecalGeometry.js";
import type {BodyDecal, DecalAnchor, DecalDesign, PaintPick} from "./garagePaint";
import type {Spray} from "./garageSpray";
import type {PartLayout} from "./garageLayout";
import {fetchBytes} from "./requests";
import {makeTexture} from "./texture";

type Patch = NonNullable<ReturnType<Spray["decalSurface"]>>;
type Print = {
  art:string; design:DecalDesign; saved?:DecalAnchor;
  controller:AbortController; timer?:ReturnType<typeof setTimeout>;
  material:THREE.MeshStandardMaterial;
  parts:{mesh:THREE.Mesh<THREE.BufferGeometry,THREE.MeshStandardMaterial>; patch:Patch}[];
  pose?:string;
};

export function anchor(spray:Spray, hit:{paint?:PaintPick; point?:THREE.Vector3; offset?:number}, up:THREE.Vector3):DecalAnchor|undefined {
  const {paint,point,offset} = hit;
  if (typeof paint!=="number" || !point || offset==null) return;
  const patch = spray.decalSurface(paint);
  if (!patch) return;
  const {attributes:{normal},index} = patch.source.geometry;
  const n = new THREE.Vector3(), v = new THREE.Vector3();
  for (let i=0;i<3;i++) n.add(v.fromBufferAttribute(normal,index!.getX(offset+i)));
  n.normalize();
  const right = up.cross(n).normalize();
  if (right.lengthSq()<.99) return;
  return {region:paint,point:point.toArray(),normal:n.toArray(),right:right.toArray()};
}

/** Each rigid panel gets its own fragment with the same car-space projector and UVs. */
export function projectPanels(spray:Spray, d:BodyDecal, map:THREE.Texture, layer:number) {
  const n = new THREE.Vector3(...d.normal);
  const right = new THREE.Vector3(...d.right).applyAxisAngle(n,THREE.MathUtils.degToRad(d.angle));
  const basis = new THREE.Matrix4().makeBasis(right,new THREE.Vector3().crossVectors(n,right),n);
  const {width,height} = map.image as ImageBitmap;
  const size = d.size/1000, scale = size/Math.max(width,height);
  const extent = new THREE.Vector3(width*scale,height*scale,Math.max(.04,size*.4));
  const point = new THREE.Vector3(...d.point);
  const rotation = new THREE.Euler().setFromRotationMatrix(basis);
  const fragments = [];
  for (const patch of spray.decalSurfaces(point,extent.length()/2)) {
    const geometry = project(patch,point,n,rotation,extent,layer);
    if (geometry) fragments.push({patch,geometry});
  }
  return fragments;
}

function project({source,runs}:Patch, point:THREE.Vector3, n:THREE.Vector3, rotation:THREE.Euler, extent:THREE.Vector3, layer:number) {
  const {index,attributes:{position,normal}} = source.geometry;
  const faces:number[] = [];
  const v = new THREE.Vector3(), box = new THREE.Box3();
  const radius = extent.length()/2;
  for (let k=0;k<runs.length;k+=2) for (let i=runs[k];i<runs[k]+runs[k+1];i+=3) {
    box.makeEmpty();
    let facing = 0;
    for (let j=i;j<i+3;j++) {
      const id = index!.getX(j);
      box.expandByPoint(v.fromBufferAttribute(position,id));
      facing += v.fromBufferAttribute(normal,id).dot(n);
    }
    if (facing>3*.15 && box.distanceToPoint(point)<=radius)
      faces.push(index!.getX(i),index!.getX(i+1),index!.getX(i+2));
  }
  if (!faces.length) return;
  const geo = new THREE.BufferGeometry().setAttribute("position",position).setAttribute("normal",normal);
  geo.setIndex(faces);
  const result = new DecalGeometry(new THREE.Mesh(geo,source.material),point,rotation,extent);
  if (!result.attributes.position.count) { result.dispose(); return; }
  const attrs = result.attributes, base = new THREE.Vector3();
  for (let i=0;i<attrs.position.count;i++) {
    v.fromBufferAttribute(attrs.normal,i).normalize().multiplyScalar(.0006+layer*.00006);
    v.add(base.fromBufferAttribute(attrs.position,i));
    attrs.position.setXYZ(i,v.x,v.y,v.z);
    // makeTexture keeps DirectX's top-left image origin.
    attrs.uv.setY(i,1-attrs.uv.getY(i));
  }
  return result;
}

function release(texture:THREE.Texture) {
  if (texture.image instanceof ImageBitmap) texture.image.close();
  texture.dispose();
}

export class BodyPrints {
  readonly group = new THREE.Group();
  private prints = new Map<number,Print>();
  private active = -1;
  private pointer?:DecalAnchor;

  constructor(private spray:Spray, private render:()=>void) {}

  get placing() { return this.active>=0; }

  align(layout?:PartLayout) {
    for (const {parts} of this.prints.values()) for (const {mesh,patch} of parts) {
      const shift = layout?.surfaceOffset(patch.source,patch.runs[0]);
      mesh.visible = !layout || !!shift;
      if (shift) mesh.position.copy(shift);
      else mesh.position.set(0,0,0);
    }
  }

  /** Only the visible panel can be picked, even if a print on the far side is under the pointer. */
  pick(ray:THREE.Raycaster, anchor:DecalAnchor) {
    for (const [i,print] of [...this.prints].sort(([a],[b])=>b-a)) {
      const mesh = print.parts.find(p=>p.patch.id===anchor.region)?.mesh;
      if (!mesh?.visible || !print.saved) continue;
      const hit = ray.intersectObject(mesh,false)[0];
      // Allow the same shallow distance as the film above a stock livery.
      if (hit && mesh.worldToLocal(hit.point).distanceTo(new THREE.Vector3(...anchor.point))<.015) return i;
    }
  }

  /** Move only the active projection. Leaving the paint restores its last click. */
  hover(point?:DecalAnchor) {
    if (this.active<0 || (!point && !this.pointer)) return;
    this.pointer = point;
    this.position(this.active);
    this.render();
  }

  private position(i:number) {
    const print = this.prints.get(i);
    if (!print?.material.map) return;
    const target = (i===this.active && this.pointer) || print.saved;
    const {size,angle} = print.design;
    const pose = target && JSON.stringify([target.region,target.point,target.normal,target.right,size,angle]);
    if (pose===print.pose) return;
    print.pose = pose;
    this.clearParts(print);
    if (!target || !this.spray.decalSurface(target.region)) return;
    const d = {...print.design,...target,size,angle};
    for (const {patch,geometry} of projectPanels(this.spray,d,print.material.map,i)) {
      const mesh = new THREE.Mesh(geometry,print.material);
      print.parts.push({mesh,patch});
      this.group.add(mesh);
    }
  }

  private clearParts(print:Print) {
    for (const {mesh} of print.parts) {
      this.group.remove(mesh);
      mesh.geometry.dispose();
    }
    print.parts.length = 0;
  }

  private remove(i:number) {
    const print = this.prints.get(i);
    if (!print) return;
    print.controller.abort();
    clearTimeout(print.timer);
    this.clearParts(print);
    if (print.material.map) release(print.material.map);
    print.material.dispose();
    this.prints.delete(i);
  }

  private async load(i:number,print:Print,report:(message:string)=>void) {
    const {signal} = print.controller;
    try {
      const bytes = await fetchBytes("/api/garage/decal",signal,{tries:1,
        init:{method:"POST",headers:{"Content-Type":"application/json"},body:print.art}});
      const map = await makeTexture(bytes,"decal.png",4);
      if (signal.aborted) { release(map); return; }
      map.wrapS = map.wrapT = THREE.ClampToEdgeWrapping;
      print.material.map = map;
      this.position(i);
      this.render();
    } catch {
      if (!signal.aborted) report("Could not preview the decal. Change the design to retry.");
    }
  }

  /** An unplaced design occupies the next layer so the first click reuses its preview texture. */
  apply(designs:BodyDecal[],report:(message:string)=>void,preview?:DecalDesign,index=-1) {
    const adding = preview && !designs[index];
    const active = !preview ? -1 : adding ? designs.length : index;
    if (active!==this.active) this.pointer = undefined;
    this.active = active;
    const count = designs.length+(adding ? 1 : 0);
    for (const i of this.prints.keys()) if (i>=count) this.remove(i);
    for (let i=0;i<count;i++) {
      const design = i===active && preview ? preview : designs[i];
      const {symbol,image,text,ink,symbolInk,letterHeight,letterSpacing} = design;
      const art = JSON.stringify({symbol,image,text,ink,symbolInk,letterHeight,letterSpacing});
      const previous = this.prints.get(i);
      if (previous?.art === art) {
        previous.design = design;
        previous.saved = designs[i];
        this.position(i);
        continue;
      }
      this.remove(i);
      const material = new THREE.MeshStandardMaterial({alphaTest:.5,roughness:.48,
        side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1});
      const print:Print = {design,art,saved:designs[i],material,parts:[],controller:new AbortController()};
      this.prints.set(i,print);
      // Coalesce lettering and colour edits. Motion and wheel controls only update geometry.
      print.timer = setTimeout(()=>void this.load(i,print,report),80);
    }
    this.render();
  }

  dispose() {
    for (const i of this.prints.keys()) this.remove(i);
  }
}
