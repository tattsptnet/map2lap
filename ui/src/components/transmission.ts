export type ShiftKey = "upMs"|"downMs"|"cutMs"|"upRpm"|"downRpm"|"clutch"|"blip";
type Settings = Partial<Record<ShiftKey,number>> & {ratios:number[]; final:number; diff:Record<string,number>};
export type Gearbox = Settings & {drive:"RWD"|"FWD"|"AWD"|"AWD2"; driveAvailable:boolean; shifter:boolean; inertia:number;
  mass?:number; frontShare?:number; motorInertia?:number; launch?:[number,number]; grip?:([number,number]|null)[]};
export type Transmission = Partial<Settings> & {source:string; driveSource?:string; clutchSource?:string};

/** Preserve independent chassis adjustments when replacing the gearbox. Pure. */
export function swapGearbox(source:string, edit?:Transmission):Transmission {
  return {source,driveSource:edit?.driveSource,clutchSource:edit?.clutchSource,clutch:edit?.clutch,diff:edit?.diff};
}

export function readTransmission(raw:string):Transmission|undefined {
  if (!raw) return;
  try {
    const data = JSON.parse(raw);
    if (typeof data?.source!=="string" || !data.source) return;
    const valid = (v:unknown)=>typeof v==="number" && Number.isFinite(v) && v>=0;
    for (const [k,v] of Object.entries(data)) {
      if (k==="source" || ((k==="driveSource" || k==="clutchSource") && typeof v==="string" && v)) continue;
      if (k==="ratios") {
        if (!Array.isArray(v) || !v.length || !v.every(n=>valid(n) && n>0)) return;
      } else if (k==="diff") {
        if (!v || typeof v!=="object" || Array.isArray(v) || !Object.values(v).every(valid)) return;
      } else if (!["final","clutch","upMs","downMs","cutMs","upRpm","downRpm","blip"].includes(k) || !valid(v)) return;
    }
    return data;
  } catch { return; }
}

/** Ideal speed in km/h at the limit, using the unloaded driven tyre diameter in mm. Pure. */
export function gearSpeeds(ratios:number[], final:number, rpm:number, diameter:number) {
  return ratios.map(ratio=>Math.PI*diameter*rpm*60/1e6/(ratio*final));
}

/** Match the exporter's limiter adaptation and round ties to even. Pure. */
export function shiftPoint(rpm:number, before:number, after:number) {
  if (before===after) return rpm;
  const n = rpm*after/before;
  const rounded = n%1===.5 && Math.floor(n)%2===0 ? Math.floor(n) : Math.round(n);
  return Math.min(after-1,rounded);
}
