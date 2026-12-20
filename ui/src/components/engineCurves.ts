export type Point = [rpm:number,value:number];
export type Curves = {power:Point[]; torque:Point[]};
export type Motor = {clutch?:number|null; idle:number; limiter:number; minRpm:number; maxRpm:number; curve:Point[]; factory:Curves|null;
  gates:number[]; maxBoost:number; controlled:boolean; hybrid:boolean};
export type EngineEdit = {clutch?:true; source:string; torque?:number; points?:Record<string,number>; limiter?:number; boost?:number};

export function readEngine(raw:string):EngineEdit|undefined {
  if (!raw) return;
  try {
    const e = JSON.parse(raw);
    const percent = (v:unknown)=>typeof v==="number" && Number.isInteger(v) && v>=50 && v<=150;
    if (typeof e?.source!=="string" || !e.source || Object.keys(e).some(key=>!["source","limiter","torque","boost","points","clutch"].includes(key))) return;
    if ("clutch" in e && e.clutch!==true) return;
    if ("limiter" in e && !(Number.isSafeInteger(e.limiter) && e.limiter>0)) return;
    if ("boost" in e && !percent(e.boost) || "torque" in e && !percent(e.torque)) return;
    if ("points" in e && (typeof e.points!=="object" || Array.isArray(e.points) ||
        Object.entries(e.points).some(([x,v])=>!/^\d+$/.test(x) || !percent(v)))) return;
    return e;
  } catch { return; }
}

export function sample(points:Point[], rpm:number) {
  const end = points.findIndex(([x])=>x>=rpm);
  if (end<0 || points[0][0]>rpm) return;
  const [x,y] = points[end];
  if (x===rpm) return y;
  const [a,b] = points[end-1];
  return b+(y-b)*(rpm-a)/(x-a);
}

/** Positive RPM changes match garageengine._torque. One metric horsepower is 735.49875 W. Pure. */
export function curve(motor:Motor,edit:EngineEdit):Curves {
  const limit = edit.limiter ?? motor.limiter;
  const full = motor.curve.map(([rpm,y]):Point=>[rpm,rpm>0 && y>0 ? y*(edit.points?.[rpm] ?? edit.torque ?? 100)/100 : y]);
  const torque = full.filter(([x])=>x<=limit);
  const last = sample(full,limit);
  if (last!==undefined && torque.at(-1)?.[0]!==limit) torque.push([limit,last]);
  const power = torque.map(([x,y]):Point=>[x,x*y*2*Math.PI/60/735.49875]);
  return {power,torque};
}
