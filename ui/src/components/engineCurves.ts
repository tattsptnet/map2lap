import type {DriverAid} from "../editor/scene/garage";
import type {Gearbox, Transmission} from "./transmission";
export type Point = [rpm:number,value:number];
export type Curves = {power:Point[]; torque:Point[]};
export type Motor = {tc?:DriverAid|null; abs?:DriverAid|null; pedal?:Point[];gearbox?:Gearbox|null; clutch?:number|null; idle:number; limiter:number; minRpm:number; maxRpm:number; curve:Point[]; factory:Curves|null;
  gates:number[]; maxBoost:number; controlled:boolean; hybrid:boolean};
export type EngineEdit = {clutch?:true; source:string; torque?:number; points?:Record<string,number>; limiter?:number; boost?:number};
export const maxTorquePercent = 300;

export function readEngine(raw:string):EngineEdit|undefined {
  if (!raw) return;
  try {
    const e = JSON.parse(raw);
    const percent = (v:unknown,max:number)=>typeof v==="number" && Number.isInteger(v) && v>=50 && v<=max;
    if (typeof e?.source!=="string" || !e.source || Object.keys(e).some(key=>!["source","limiter","torque","boost","points","clutch"].includes(key))) return;
    if ("clutch" in e && e.clutch!==true) return;
    if ("limiter" in e && !(Number.isSafeInteger(e.limiter) && e.limiter>0)) return;
    if ("boost" in e && !percent(e.boost,150) || "torque" in e && !percent(e.torque,maxTorquePercent)) return;
    if ("points" in e && (typeof e.points!=="object" || Array.isArray(e.points) ||
        Object.entries(e.points).some(([x,v])=>!/^\d+$/.test(x) || !percent(v,maxTorquePercent)))) return;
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

/** Resolve the fitted clutch and compare it with positive torque up to the rev limit. Pure. */
export function clutchCheck(sets:Record<string,Motor>, car:string, engine?:EngineEdit, box?:Transmission, preview?:string) {
  const active=engine ?? {source:car};
  const motor=sets[active.source];
  const tuned=motor && curve(motor,active);
  const source=box?.clutchSource ?? (active.clutch ? active.source : car);
  const clutch=sets[(preview ?? source) || car]?.clutch;
  const capacity=preview==null ? box?.clutch ?? clutch : clutch;
  const warning=capacity!=null && tuned?.torque.some(([,nm])=>nm>capacity)
    ? `Base torque exceeds the ${capacity} Nm clutch limit. The clutch may slip.` : undefined;
  return {source,clutch,capacity,tuned,warning};
}

export type AidSettings = {slip?:number; hz?:number; minimum?:number};
export type Controls = {tc?:string|true; abs?:string|true; tcOff?:true; absOff?:true; tcSetup?:AidSettings; absSetup?:AidSettings;
  pedal?:number; gears?:number[]};

// Include the installed AC slip tables and rates. A zero minimum allows TC at launch.
export const aidRanges = {tc:{slip:[.04,.35],hz:[55,667],minimum:[0,50]},abs:{slip:[.06,.22],hz:[150,333]}} as const;
function validSetup(kind:"tc"|"abs",settings:unknown) {
  if (!settings || typeof settings!=="object" || Array.isArray(settings)) return false;
  return Object.entries(settings).every(([key,v])=>{
    if (key!=="slip" && key!=="hz" && !(key==="minimum" && kind==="tc")) return false;
    const [min,max] = key==="minimum" ? aidRanges.tc.minimum : aidRanges[kind][key];
    return typeof v==="number" && (key==="slip" || Number.isInteger(v)) && v>=min && v<=max;
  });
}

export function readControls(raw:string):Controls|undefined {
  if (!raw) return;
  try {
    const data = JSON.parse(raw);
    if (!data || typeof data!=="object" || !Object.keys(data).length) return;
    for (const [k,v] of Object.entries(data)) {
      if (k==="tc" || k==="abs") {
        if (v!==true && (typeof v!=="string" || !v)) return;
      } else if (k==="tcOff" || k==="absOff") {
        if (v!==true) return;
      } else if (k==="tcSetup" || k==="absSetup") {
        if (!validSetup(k==="tcSetup"?"tc":"abs",v)) return;
      } else if (k==="pedal") {
        if (typeof v!=="number" || !Number.isInteger(v) || v<10 || v>90) return;
      } else if (k!=="gears" || !Array.isArray(v) || !v.length ||
        !v.every(n=>Number.isInteger(n) && n>=1 && n<=100)) return;
    }
    return data;
  } catch { return; }
}

/** A motor swap keeps standalone retrofits. Explicitly fitting donor aids replaces them. Pure. */
export function motorControls(edit:Controls|undefined,id:string,motor:Motor,previous?:string,force=false):Controls {
  const next = {...edit};
  for (const kind of ["tc","abs"] as const) {
    if (!force && edit?.[kind]===true) continue;
    if (!motor[kind] && (!previous || edit?.[kind]!==previous)) continue;
    next[kind] = motor[kind] ? id : undefined;
    next[kind==="tc"?"tcOff":"absOff"] = undefined;
    next[kind==="tc"?"tcSetup":"absSetup"] = undefined;
  }
  return next;
}

/** Same eleven LUT samples as the exported pedal response. Pure. */
export function pedalCurve(midpoint:number):Point[] {
  return Array.from({length:11},(_,i)=>[i*10,100*(i/10)**(Math.log(midpoint/100)/Math.log(.5))]);
}
