import {limits, type Angles} from "../editor/scene/garageStance";

type Point = [number,number,number];

/** AC coordinates in metres from the wheel centre. X points inboard, Y up, Z forward. */
export type SuspensionGeometry = {
  bottomFront:Point; bottomRear:Point; bottom:Point; rack:Point; steer:Point;
  camber:number; toe:number;
} & ({type:"DWB"; topFront:Point; topRear:Point; top:Point} |
     {type:"STRUT"; strutCar:Point; strutTyre:Point});

const rad = Math.PI/180;

function distance(a:Point, b:Point) {
  return Math.hypot(a[0]-b[0], a[1]-b[1], a[2]-b[2]);
}

/** Convert toe-out degrees to the same change in tie rod length as garagesuspension._toe_change. Pure. */
function toeChange(g:SuspensionGeometry, degrees:number) {
  if (!degrees) return 0;
  const a = g.bottom, b = g.type==="DWB" ? g.top : g.strutCar;
  const [x,y,z] = g.steer;
  const t = (y-a[1])/(b[1]-a[1]);
  const cx = a[0]+t*(b[0]-a[0]), cz = a[2]+t*(b[2]-a[2]);
  const c = Math.cos(degrees*rad), s = Math.sin(degrees*rad);
  const tip: Point = [cx+c*(x-cx)-s*(z-cz), y, cz+s*(x-cx)+c*(z-cz)];
  return distance(g.rack,tip)-distance(g.rack,g.steer);
}

/** Five equations for lateral and longitudinal movement, pitch, yaw and roll. Pure. */
function constraints(g:SuspensionGeometry, offset:number, travel:number, tie:number) {
  const front = distance(g.bottomFront,g.bottom), rear = distance(g.bottomRear,g.bottom);
  return ([dx,dz,pitch,yaw,roll]:number[])=>{
    const cp = Math.cos(pitch), sp = Math.sin(pitch), cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cr = Math.cos(roll), sr = Math.sin(roll);
    // Express each fixed chassis anchor in the moving upright's frame. The export
    // shifts both ends of each link by -offset before rotating about the new hub.
    function local([x,y,z]:Point):Point {
      x -= offset+dx;
      y -= travel;
      z -= dz;
      const u = cy*x+sy*z, w = cy*z-sy*x;
      const v = cp*y+sp*w;
      return [cr*u+sr*v+offset, cr*v-sr*u, cp*w-sp*y];
    }
    const residual = [
      distance(local(g.bottomFront),g.bottom)-front,
      distance(local(g.bottomRear),g.bottom)-rear,
      distance(local(g.rack),g.steer)-tie,
    ];
    if (g.type==="DWB") {
      residual.push(distance(local(g.topFront),g.top)-distance(g.topFront,g.top),
                    distance(local(g.topRear),g.top)-distance(g.topRear,g.top));
    } else {
      // The tower must lie on the strut axis, free to slide along it.
      const a = g.strutTyre, b = g.strutCar, top = local(b);
      const t = (top[1]-a[1])/(b[1]-a[1]);
      residual.push(top[0]-a[0]-t*(b[0]-a[0]), top[2]-a[2]-t*(b[2]-a[2]));
    }
    return residual;
  };
}

/** Newton correction by partial pivoting. Singular linkages give no unique pose. Pure. */
function correction(residual:(pose:number[])=>number[], pose:number[], error:number[]) {
  // A micrometre or microradian is small relative to suspension travel and
  // avoids subtracting nearly identical link lengths at machine precision.
  const h = 1e-6;
  const columns = pose.map((_,j)=>residual(pose.map((v,k)=>j===k ? v+h : v)));
  const rows = error.map((e,i)=>[...columns.map(col=>(col[i]-e)/h),-e]);
  const n = rows.length;
  for (let i=0;i<n;i++) {
    let best = i;
    for (let j=i+1;j<n;j++)
      if (Math.abs(rows[j][i])>Math.abs(rows[best][i])) best=j;
    [rows[i],rows[best]] = [rows[best],rows[i]];
    const pivot = rows[i][i];
    if (!Number.isFinite(pivot) || Math.abs(pivot)<1e-10) return;
    for (let k=i+1;k<=n;k++) rows[i][k]/=pivot;
    for (let j=0;j<n;j++) if (i!==j)
      for (let k=i+1;k<=n;k++) rows[j][k]-=rows[j][i]*rows[i][k];
  }
  return rows.map(row=>row[n]);
}

/** Estimate static camber (top out positive) and toe-out per wheel in degrees. Pure.
 * Travel is spring compression minus edited rod length in mm, offset in mm,
 * camber and toe are the Garage edits in degrees relative to the stock setup.
 */
export function suspensionAngles(g:SuspensionGeometry|undefined, travel:number, offset:number,
                                 camber:number, toe:number) {
  if (!g || ![travel,offset,camber,toe,g.camber,g.toe].every(Number.isFinite)) return;
  const length = distance(g.rack,g.steer);
  const change = g.toe+toeChange(g,toe);
  if (!(length+change>0)) return;
  let pose = [0,0,0,0,0];
  // Follow the branch connected to the design position. A single large move
  // can fold a short wishbone through its pivot and find a different solution.
  const steps = Math.max(1,Math.ceil(Math.abs(travel)/5));
  if (steps>100) return; // Beyond half a metre this road-car approximation is unreliable.
  for (let step=1;step<=steps;step++) {
    const fraction = step/steps;
    const residual = constraints(g,offset/1000,travel/1000*fraction,length+change*fraction);
    for (let i=0;;i++) {
      // Abandon a stalled iteration or a folded linkage. An upright turned
      // through a right angle cannot represent a wheel resting on the road.
      if (i===10 || pose.slice(2).some(a=>Math.abs(a)>=Math.PI/2)) return;
      const error = residual(pose);
      const delta = correction(residual,pose,error);
      if (!delta) return;
      if (Math.hypot(...error)<1e-9) break;
      pose = pose.map((v,j)=>v+delta[j]);
    }
  }
  const [,,pitch,yaw,roll] = pose;
  // Project the wheel spindle onto the vertical and horizontal planes.
  const tilt = Math.asin(Math.sin(roll)*Math.cos(pitch));
  const heading = yaw+Math.atan2(Math.sin(roll)*Math.sin(pitch),Math.cos(roll));
  return {camber:g.camber+camber+tilt/rad, toe:heading/rad};
}

/** Invert the linkage at the edited ride height. Unlocked angles retain legacy deltas. Pure. */
export function alignmentCorrection(g:SuspensionGeometry, travel:number, offset:number,
                                    target:Partial<Angles>, base:Angles={camber:0,toe:0}):Angles|undefined {
  // Changing the tie rod also moves the upright in camber. Solve toe first
  // with the local steering ratio, then apply the remaining spindle tilt.
  let toe = target.toe==null ? base.toe : 0;
  let pose = suspensionAngles(g,travel,offset,0,toe);
  let slope = 1;
  for (let i=0;i<10;i++) {
    if (!pose) return;
    const error = (target.toe ?? pose.toe)-pose.toe;
    if (Math.abs(error)<1e-7) {
      const camber = target.camber==null ? base.camber : target.camber-pose.camber;
      if (Math.abs(camber)<=limits.camber) return {camber,toe};
      return;
    }
    // The projected steering lever usually gives approximately one degree
    // per degree. Use the actual response for subsequent secant steps.
    const next = toe+error/slope;
    if (!Number.isFinite(next) || Math.abs(next)>limits.toe) return;
    const moved = suspensionAngles(g,travel,offset,0,next);
    if (!moved) return;
    slope = (moved.toe-pose.toe)/(next-toe);
    if (!(slope>0)) return;
    toe = next;
    pose = moved;
  }
}
