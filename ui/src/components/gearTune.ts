import type {TyreSetup} from "../editor/scene/garagePaint";
import {sample, type Point} from "./engineCurves";
import type {Gearbox} from "./transmission";

export type GearingInput = {
  ratios:number[]; original:number[]; final:number; diameter:number; mass:number; drive:Gearbox["drive"];
  grip?:[number,number]|null; tyreSetup?:TyreSetup; frontShare?:number; torque:Point[]; limits?:number[];
  launch?:[number,number]; idle:number; limiter:number; up?:number; down?:number; upMs:number;
  inertia:number; clutch?:number|null;
};

/** Static tyre reference force per unit car mass. Load transfer and aero require a bench run. Pure. */
function traction({drive,grip,tyreSetup,frontShare}:GearingInput) {
  if (!grip || !(frontShare && frontShare>0 && frontShare<1)) return Infinity;
  const front=drive==="RWD" ? 0 : (tyreSetup?.F?.DX_REF ?? grip[0])*frontShare;
  const rear=drive==="FWD" ? 0 : (tyreSetup?.R?.DX_REF ?? grip[1])*(1-frontShare);
  return (front+rear)*9.81;
}

/** Relative acceleration cost from rest to the bench targets, using the current base map. Pure. */
function comparison(input:GearingInput, up:number) {
  const {final,diameter,torque,launch,idle,limits,mass,inertia,clutch,upMs}=input;
  const grip=traction(input);
  const drive=final/(diameter/2000);
  const launchRpm=Math.max(idle,launch ? (launch[0]+launch[1])/2 : idle);
  const shiftSpeed=up*Math.PI*.12/drive;
  // One sample per km/h. A fixed endpoint keeps the comparison fair for short top gears.
  const end=Math.min(160,Math.floor(shiftSpeed/input.ratios.at(-1)!));
  if (end<=0 || launchRpm>=up || !(grip>0)) return;
  // Avoid trading unlimited wheelspin for a quicker launch. Balance the first-gear
  // force shortfall at engagement against the excess at peak torque. Static loads
  // are conservative for rear drive and optimistic for front drive.
  const firstTorque=(nm:number)=>Math.min(clutch ?? Infinity,nm*(limits?.[0] ?? 100)/100);
  const launchTorque=firstTorque(sample(torque,launchRpm) ?? torque[0][1]);
  const peak=firstTorque(Math.max(...torque.filter(([rpm])=>rpm<=up).map(([,nm])=>nm)));
  const maxFirst=grip*mass/drive/((launchTorque+peak)/2);
  function cost(ratios:number[]) {
    let time=0, gear=0;
    for (let speed=.5; speed<end; speed++) {
      const shaft=speed*drive/(Math.PI*.12);
      // Score 0–100 and 80–160 together, including shifts in each range.
      const weight=Number(speed<100)+Number(speed>=80);
      while (gear+1<ratios.length && shaft*ratios[gear]>=up) {
        time+=weight*upMs/1000;
        gear++;
      }
      const ratio=drive*ratios[gear], rpm=shaft*ratios[gear];
      const slipping=gear===0 && rpm<launchRpm;
      const at=slipping ? launchRpm : rpm;
      const nm=sample(torque,Math.max(torque[0][0],Math.min(torque.at(-1)![0],at)))!;
      const force=Math.min(nm*(limits?.[gear] ?? 100)/100,clutch ?? Infinity)*ratio;
      // Reflect spinning inertia to the road only once the clutch has coupled.
      const acceleration=Math.min(grip,force/(mass+(slipping ? 0 : inertia*ratio**2)));
      if (!(acceleration>0)) return Infinity;
      time+=weight/(3.6*acceleration);
    }
    return time;
  }
  return {cost,maxFirst,lastRatio:shiftSpeed/(end-.5)};
}

/** Search the lower gears, leaving the final and top gear intact. Pure. */
export function tuneGearing(input:GearingInput) {
  const {ratios,original,limiter,idle,down,torque}=input;
  // Match the AC bench driver when the selected gearbox has no usable shift map.
  const up=input.up && input.up>0 && input.up<limiter ? input.up : .95*limiter;
  const floor=Math.max(idle,down ?? 0);
  if (!(up>floor && input.mass>0 && input.diameter>0 && input.final>0 && torque.length>=2
    && ratios.length>1 && original.length===ratios.length)) return;
  const model=comparison(input,up);
  if (!model) return;
  // A taller first gear can bring the target within fewer gears. Recheck that
  // boundary with the new ratios until the finite search stops reducing cost.
  let current=ratios;
  while (true) {
    const next=search(current,original,model,up,floor);
    if (!next) break;
    current=next;
  }
  if (current!==ratios) return {ratios:current};
}

/** Compare even RPM drops and the source gearbox spacing at each anchor. Pure. */
function search(ratios:number[],original:number[],model:NonNullable<ReturnType<typeof comparison>>,up:number,floor:number) {
  const {cost,maxFirst,lastRatio}=model;
  const baseline=cost(ratios);
  let best=baseline, proposal=ratios;
  // Anchor searches to the gearbox source so repeated clicks cannot progressively shorten it.
  for (let keep=1; keep<ratios.length; keep++) {
    const anchor=original[keep];
    const spread=original[0]/original[keep];
    for (let step=-20; step<=20; step++) {
      // Log spacing samples both taller and shorter launches at equal relative resolution.
      const first=Math.min(maxFirst,original[0]*2**(step/20));
      if (first<=anchor || first>10) continue;
      for (const even of [false,true]) {
        const candidate=ratios.slice();
        for (let i=0;i<ratios.length-1;i++) {
          // Leave every higher gear intact once the target fits in the preceding one.
          if (i && candidate[i-1]<lastRatio) break;
          if (i>=keep) {
            candidate[i]=original[i];
            continue;
          }
          const fraction=even ? 1-i/keep : Math.log(original[i]/original[keep])/Math.log(spread);
          candidate[i]=Math.round(1000*anchor*(first/anchor)**fraction)/1000;
        }
        if (!candidate.every((r,i)=>r>=.1 && r<=10 && (!i || (r<candidate[i-1] && up*r>floor*candidate[i-1])))) continue;
        const time=cost(candidate);
        if (time<best) {
          best=time;
          proposal=candidate;
        }
      }
      if (first===maxFirst) break;
    }
  }
  // Sub-percent differences are below the resolution of this unloaded-radius comparison.
  if (best<baseline*.99 && Number.isFinite(baseline)) return proposal;
}
