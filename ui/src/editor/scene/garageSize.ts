import type * as THREE from "three";
import type {Adjustment, Stance} from "./garageStance";
import type {Piece} from "./garageLayout";
import type {Wheel} from "./raceCarAssets";

export type Axle = "F" | "R";
export type SizeChange = {rim: number; width: number; diameter: number; offset: number};
export type Sizes = Partial<Record<Axle, SizeChange>>;
export type Dimensions = {rim: number; width: number; diameter: number; lip: number; span: number;
  radius: number; centre: number; track?: number; guard?: number; samples?: number[]; arch?:number[]; centreOffset?:number; brake?: number; underside?:number};
export const originalSize: SizeChange = {rim:0, width:0, diameter:0, offset:0};
// Width is capped in nominal millimetres. The narrowing limit stays relative to stock.
const maxWidth = 445;
export const limits = {rim:4, width:100, diameter:100, offset:60};

export function validSizes(value: Sizes) {
  return typeof value === "object" && !Array.isArray(value) && Object.entries(value).every(([axle, edit]) =>
    (axle === "F" || axle === "R") && edit && Object.keys(edit).length === 4 &&
    (Object.keys(limits) as (keyof SizeChange)[]).every(k => Number.isInteger(edit[k]) &&
      edit[k]>=-limits[k] && (k==="width" ? edit[k]<maxWidth : edit[k]<=limits[k])));
}

/** Limit saved width deltas against the active local compound, including older drafts. Pure. */
export function fitWidths(sizes: Sizes, nominal?: Partial<Record<Axle,{width:number}>>) {
  let result = sizes;
  for (const axle of ["F","R"] as const) {
    const source = nominal?.[axle], edit = sizes[axle];
    if (!source || !edit) continue;
    const width = Math.max(0,maxWidth-source.width);
    if (edit.width>width) result = {...result,[axle]:{...edit,width}};
  }
  return result;
}

export function tyreLabel(size: Dimensions, change: SizeChange) {
  const rim = size.rim+change.rim, width = size.width+change.width;
  const height = (size.diameter+change.diameter-25.4*rim)/2;
  return width+"/"+Math.round(100*height/width)+" R"+rim;
}

/** Sample static body and upright vertices within reach of the largest allowed edit, in wheel coordinates. */
export function measureWheels(parts: {geometry: THREE.BufferGeometry; wheel?: Wheel; upright?:Wheel; pieces?: Piece[]; rim?: boolean}[]) {
  const measured = new Map<Wheel["corner"], Dimensions>();
  for (const {wheel} of parts) {
    if (!wheel?.size) continue;
    const known = measured.get(wheel.corner);
    if (known) { wheel.size = known; continue; }
    const size = wheel.size;
    measured.set(wheel.corner, size);
    const [,y,z] = wheel.pivot;
    let underside = Infinity;
    const samples: number[] = [], arch:number[] = [];
    size.centreOffset = (size.centre-wheel.pivot[0])*Math.sign(size.centre);
    // Include a hand's breadth beyond full travel for reporting free space.
    const widening = Math.max(0,maxWidth-size.width);
    const reach = size.span/2+(widening/2+limits.offset+100)/1000;
    const outer = size.radius+(limits.diameter/2+100)/1000;
    for (const part of parts) {
      const brake = part.wheel && part.wheel.corner === wheel.corner && !part.rim &&
        part.pieces?.every(([,role]) => role === "brakes");
      if (part.wheel && !brake) continue;
      const p = part.geometry.attributes.position;
      for (let i=0; i<p.count; i++) {
        // Use the entire width of the body within one tyre radius of
        // this axle. Overhangs and the area between axles are not measured.
        if (!part.wheel && !part.upright && Math.abs(p.getZ(i)-z)<=size.radius)
          underside = Math.min(underside,p.getY(i)-y);
        const x = (p.getX(i)-size.centre)*Math.sign(size.centre);
        if (Math.abs(x)>reach) continue;
        const r = Math.hypot(p.getY(i)-y,p.getZ(i)-z);
        if (brake) size.brake = Math.max(size.brake ?? 0,r);
        else if (r <= outer) {
          if (r >= size.lip-limits.rim*.0127) samples.push(x,r);
          if (!part.upright) arch.push(x,p.getY(i)-y,p.getZ(i)-z);
        }
      }
    }
    if (Number.isFinite(underside)) size.underside = underside;
    size.samples = samples;
    size.arch = arch;
  }
}

/** Signed clearance to a tyre's enclosing annulus, in mm. Pure. */
export function clearance(size: Dimensions, change: SizeChange, stance?: Adjustment) {
  const samples = stance ? size.arch : size.samples;
  if (!samples?.length) return;
  const half = (size.span+change.width/1000)/2;
  const outer = size.radius+change.diameter/2000, inner = size.lip+change.rim*.0127;
  // Disc radius is a lower bound on the space required inside a smaller rim.
  let gap = size.brake ? inner-size.brake : Infinity;
  // Move fixed body samples into the tilted tyre frame. X points outwards on either side.
  const roll = (stance?.camber ?? 0)*Math.PI/180, yaw = (stance?.toe ?? 0)*Math.PI/180;
  const c = Math.cos(roll), s = Math.sin(roll), t = Math.cos(yaw), u = Math.sin(yaw);
  const centre = size.centreOffset ?? 0;
  for (let i=0; i<samples.length; i+=stance ? 3 : 2) {
    let x = samples[i], r = samples[i+1];
    if (stance) {
      const y = r+stance.height/1000, z = samples[i+2];
      const local = (x+centre)*t+z*u;
      r = Math.hypot(local*s+y*c,z*t-(x+centre)*u);
      x = local*c-y*s-centre;
    }
    const axial = Math.abs(x+change.offset/1000)-half;
    const radial = Math.max(r-outer,inner-r);
    gap = Math.min(gap, axial>0 && radial>0 ? Math.hypot(axial,radial) : Math.max(axial,radial));
  }
  return gap*1000;
}

/** Static geometry translated by the predicted extra compression in mm. Pure. */
export function loadedClearance(size:Dimensions, change:SizeChange, stance:Adjustment, compression:number) {
  const height = stance.height-compression;
  const arch = clearance(size,change,{...stance,height});
  const ground = size.underside==null ? undefined : (size.radius+size.underside)*1000+change.diameter/2+height;
  return {arch,ground};
}

/** Reserve some visible rubber outside both the model lip and the AC flange. Pure. */
export function sizeRange(key: keyof SizeChange, seats: Dimensions[], edit: SizeChange) {
  const size = seats[0];
  const height = Math.min((size.diameter-(size.rim+1)*25.4)/2, ...seats.map(s => (s.radius-s.lip)*1000));
  // A 432 mm tyre needs a 13 mm change to reach the same endpoint as a 135.
  const step = key === "diameter" || (key === "width" && size.width%5===0 && edit.width%5===0) ? 5 : 1;
  let min = -limits[key], max = limits[key];
  // Leave 10 mm of shoulder between the flange and tread to avoid collapsing the sidewall.
  if (key === "rim") max = Math.min(max, Math.floor((height+edit.diameter/2-10)/12.7));
  if (key === "diameter") min = Math.max(min, Math.ceil((10+edit.rim*12.7-height)*2/step)*step);
  if (key === "width") {
    min = Math.max(min, -Math.floor(Math.min(size.width,...seats.map(s => s.span*1000))/2/step)*step);
    max = Math.max(0,maxWidth-size.width);
  }
  return {min:Math.min(min,edit[key]), max:Math.max(max,edit[key]), step};
}

function scaleOf(size: Dimensions, edit: SizeChange) {
  return {width:1+edit.width/(size.span*1000), radial:1+edit.rim*.0127/size.lip,
    offset:-Math.sign(size.centre)*edit.offset/1000,
    stretch:1+(edit.diameter/2000-edit.rim*.0127)/(size.radius-size.lip)};
}

/** Always derive geometry from the original attributes, including after a donor swap. */
function resizer(geometry: THREE.BufferGeometry, wheel: Wheel, rubber: boolean) {
  const {position, normal} = geometry.attributes;
  const source = new Float32Array(position.count*6);
  for (let i=0; i<position.count; i++) {
    source.set([position.getX(i),position.getY(i),position.getZ(i),normal.getX(i),normal.getY(i),normal.getZ(i)],i*6);
  }
  const size = wheel.size!, [,py,pz] = wheel.pivot;
  // Mirror garagesize._resize. The mounting face stays at the hub and the
  // outer bevel follows the rubber. Old manifests only identify the bolt area.
  const guard = size.guard ?? .5*size.lip, band = .95*size.lip-guard;
  let previous: SizeChange | undefined;
  return (sizes: Sizes) => {
    const edit = sizes[wheel.corner[1] as Axle];
    if (previous === edit || (previous && edit && previous.rim === edit.rim && previous.width === edit.width &&
        previous.diameter === edit.diameter && previous.offset === edit.offset)) return;
    previous = edit;
    const {width,radial,offset,stretch} = scaleOf(size,edit ?? originalSize);
    for (let i=0; i<position.count; i++) {
      const j = i*6, y = source[j+1]-py, z = source[j+2]-pz;
      const r = Math.hypot(y,z), inv = r ? 1/r : 0;
      // Match garagesize._resize from the original rim lip to the shoulder.
      const slope = rubber && r>size.lip ? stretch : radial;
      const scale = radial+(slope-radial)*Math.max(0,r-size.lip)*inv;
      const t = rubber ? 1 : Math.max(0,Math.min(1,(r-guard)/band));
      const weight = t*t*(3-2*t), shift = (source[j]-size.centre)*(width-1)+offset;
      position.setXYZ(i,source[j]+shift*weight,py+y*scale,pz+z*scale);
      const nx = source[j+3]/(1+weight*(width-1)), ny = source[j+4], nz = source[j+5];
      const shear = shift*6*t*(1-t)/band;
      const correction = (ny*y+nz*z)*inv*inv*(1/slope-1/scale)-shear*nx*inv/slope;
      const sy = ny/scale+y*correction, sz = nz/scale+z*correction;
      const length = Math.hypot(nx,sy,sz) || 1;
      normal.setXYZ(i,nx/length,sy/length,sz/length);
    }
    position.needsUpdate = normal.needsUpdate = true;
    geometry.computeBoundingSphere();
    geometry.computeBoundingBox();
  };
}

export class WheelSizing {
  private wheels = new Map<Wheel["corner"],Wheel>();
  private stock: ReturnType<typeof resizer>[] = [];
  private fitted: ReturnType<typeof resizer>[] = [];
  private sizes: Sizes = {};
  private tyres: {wheel:Wheel; geometry:THREE.BufferGeometry}[] = [];

  add(geometry: THREE.BufferGeometry, wheel: Wheel, rubber: boolean) {
    this.wheels.set(wheel.corner,wheel);
    if (rubber) this.tyres.push({wheel,geometry});
    if (!wheel.size) return;
    const resize=resizer(geometry,wheel,rubber);
    this.stock.push(resize);
    resize(this.sizes);
  }

  replace(inserts: {mesh: THREE.Mesh; corner: Wheel["corner"]}[]) {
    this.fitted = [];
    for (const {mesh,corner} of inserts) {
      const wheel = this.wheels.get(corner);
      if (wheel) this.fitted.push(resizer(mesh.geometry,wheel,false));
    }
    for (const resize of this.fitted) resize(this.sizes);
  }

  apply(sizes: Sizes) {
    this.sizes = sizes;
    for (const resize of [...this.stock,...this.fitted]) resize(sizes);
  }

  caps(group: THREE.Group) {
    for (const mesh of group.children) {
      const size = this.wheels.get(mesh.name as Wheel["corner"])?.size;
      if (!size) continue;
      const edit = this.sizes[mesh.name[1] as Axle] ?? originalSize;
      const {radial} = scaleOf(size,edit);
      mesh.scale.set(radial,radial,1);
    }
  }

  /** Measure the lowest tyre shoulder after resizing and camber, including baked copies. */
  private lift(axle:Axle, stance:Stance, height:number) {
    const edit = stance[axle];
    const travel = (edit?.height ?? 0)/1000;
    let low = Infinity;
    // A reset removes the axle edit. Its contact point still comes from the tyre in car space.
    for (const {wheel,geometry} of this.tyres) {
      if (wheel.corner[1] !== axle) continue;
      const [x,y] = wheel.pivot;
      const angle = (edit?.camber ?? 0)*Math.PI/180*(wheel.corner[0] === "L" ? 1 : -1);
      const c = Math.cos(angle), s = Math.sin(angle), p = geometry.attributes.position;
      for (let i=0; i<p.count; i++) low = Math.min(low,y+(p.getY(i)-y)*c+(p.getX(i)-x)*s);
    }
    return travel+(Number.isFinite(low) ? -low : height+(this.sizes[axle]?.diameter ?? 0)/2000);
  }

  /** Pitch the car about the contact patches when the two axle lifts differ. */
  ground(car: THREE.Group, height: number, stance:Stance = {}) {
    const front = this.wheels.get("LF")?.pivot[2], rear = this.wheels.get("LR")?.pivot[2];
    const f = this.lift("F",stance,height), r = this.lift("R",stance,height);
    const pitch = front != null && rear != null && rear>front ? (f-r)/(rear-front) : 0;
    car.rotation.x = Math.atan(pitch);
    car.position.y = pitch ? (f+pitch*front!)*Math.cos(car.rotation.x) : Math.max(f,r);
  }
}
