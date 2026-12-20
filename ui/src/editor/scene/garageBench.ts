import * as THREE from "three";
import type {Wheel} from "./raceCarAssets";

export type Reading = {gear?:number; speed:number; poweredSpeed:number; spin:number[]; rpm:number; time:number};
export type BenchDrive = Pick<Reading,"speed"|"spin">;
export const stopped:BenchDrive = {speed:0,spin:[]};

export const benchLift=.22;
const drumRadius=.11;

/** Two 220 mm drums on a raised bed. A common tyre plane keeps both axles level. Pure. */
export function rollerFit(tyre:number) {
  const radius=drumRadius, height=.15, lift=benchLift;
  const offset=Math.sqrt((tyre+radius)**2-(lift+tyre-height)**2);
  return {radius,height,lift,offset};
}

const order = ["LF","RF","LR","RR"] as const;

/** A roller bed lives in the showroom only. AC measures on the road with the actual installed car. */
export class RollerBench {
  readonly group = new THREE.Group();
  private drums:THREE.Group[]=[];
  private radii = new Map<Wheel["corner"],number>();
  private angles = new Map<Wheel["corner"],number>();
  private last?:number;
  private drive:BenchDrive=stopped;
  private box = new THREE.BoxGeometry();
  private cylinder = new THREE.CylinderGeometry(1,1,1,48).rotateZ(Math.PI/2);
  private frame = new THREE.MeshStandardMaterial({color:0x27323a,metalness:.54,roughness:.48});
  private edge = new THREE.MeshStandardMaterial({color:0x596776,metalness:.54,roughness:.46});
  private steel = new THREE.MeshStandardMaterial({color:0xb1bfc5,metalness:.76,roughness:.36});
  private stripe = new THREE.MeshStandardMaterial({color:0xe9a52d,roughness:.43});
  private lamp = new THREE.MeshBasicMaterial({color:0x36dac9});

  constructor(wheels:Wheel[],car:THREE.Group) {
    for (const w of wheels) {
      const centre = new THREE.Vector3(...w.pivot);
      centre.x = w.size?.centre ?? w.sidewall?.centre ?? centre.x;
      car.localToWorld(centre);
      const r=w.size?.radius ?? w.sidewall?.radius ?? w.radius;
      if (!(r>0)) continue;
      this.radii.set(w.corner,r);
      this.addBed(centre,r,Math.max(.48,(w.size?.span ?? .3)+.18));
    }
  }

  private addBed(centre:THREE.Vector3,r:number,width:number) {
    const {height,radius,offset} = rollerFit(r);
    const bed = new THREE.Group();
    bed.position.set(centre.x,0,centre.z);
    this.group.add(bed);
    const block=(parent:THREE.Group,mat:THREE.Material,x:number,y:number,z:number,w:number,h:number,d:number,round=false)=>{
      const part = new THREE.Mesh(round?this.cylinder:this.box,mat);
      part.position.set(x,y,z);
      part.scale.set(w,h,d);
      part.receiveShadow=true;
      parent.add(part);
      return part;
    };
    const length=2*(offset+radius+.08);
    block(bed,this.frame,0,.02,0,width+.14,.04,length);
    for(const sign of [-1,1]) {
      const x=sign*(width/2+.033),z=sign*offset;
      block(bed,this.frame,x,.098,0,.058,.164,length-.04);
      block(bed,this.edge,x,.181,0,.06,.008,length-.045);
      block(bed,this.lamp,x+sign*.03,.074,0,.004,.012,.17);
      block(bed,this.edge,0,.068,sign*(length/2-.039),width,.07,.07);
      for(let i=-2;i<=2;i++)
        block(bed,this.stripe,i*width/6,.105,sign*(length/2-.039),.045,.005,.066).rotation.y=.38;
      const drum = new THREE.Group();
      drum.position.set(0,height,z);
      bed.add(drum);
      this.drums.push(drum);
      block(drum,this.steel,0,0,0,width,radius,radius,true);
      for(const side of [-1,1]) {
        block(drum,this.edge,side*(width/2-.024),0,0,.035,radius+.001,radius+.001,true);
        block(bed,this.edge,side*(width/2+.064),height,z,.012,.071,.071,true);
        block(drum,this.frame,side*(width/2+.074),0,0,.014,.052,.052,true);
        block(drum,this.steel,side*(width/2+.083),0,0,.006,.021,.021,true);
        block(drum,this.stripe,side*(width/2+.082),.035,0,.005,.023,.012);
      }
      // Index bars make rotation legible even on polished drums.
      for(let i=0;i<6;i++) {
        const a=i*Math.PI/3;
        block(drum,i===0?this.stripe:this.edge,0,radius*Math.cos(a),radius*Math.sin(a),width-.09,.002,.009).rotation.x=a;
      }
    }
  }

  set(drive:BenchDrive) {
    if (!this.moving) this.last=undefined;
    this.drive=drive;
  }

  advance(now:number) {
    const point=this.drive;
    const dt=(now-(this.last ?? now))/1000;
    this.last=now;
    const speed=point.speed/3.6;
    for (const drum of this.drums) drum.rotation.x+=dt*speed/drumRadius;
    for (const [i,key] of order.entries()) {
      const radius=this.radii.get(key);
      if (radius) this.angles.set(key,(this.angles.get(key) ?? 0)-dt*(point.spin[i] ?? speed/radius));
    }
    return this.angles;
  }

  get moving() {
    return !!this.drive.speed || this.drive.spin.some(v=>v!==0);
  }

  dispose() {
    this.group.removeFromParent();
    for(const part of [this.box,this.cylinder,this.frame,this.edge,this.steel,this.stripe,this.lamp]) part.dispose();
  }
}
