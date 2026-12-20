import type {Axle} from "../editor/scene/garageSize";
import {damperScale} from "./suspensionLoad";

export type Part = "springs"|"dampers"|"bars"|"travel"|"heave";
type Field = "SPRING_RATE"|"DAMP_BUMP"|"DAMP_REBOUND"|"DAMP_FAST_BUMP"|"DAMP_FAST_REBOUND"|"BUMP_STOP_RATE"|"PACKER_RANGE";
export type Key = Field|"ARB";
export type Profile = "street"|"sport"|"race";
export type Range = Record<Profile|"min"|"max",number>;
type Positions = Partial<Record<Key,number>>;
export type Choice = {source:string; tune?:Positions; step?:number; steps?:Partial<Record<Field,number>>};
export type Choices = Partial<Record<Axle,Choice>>;
export type Rate = {rate:number; steps:number[]};
type Rows = Partial<Record<Field,Rate>>;
export type Speeds = {DAMP_FAST_BUMPTHRESHOLD:number; DAMP_FAST_REBOUNDTHRESHOLD:number};
export type AxleRates = Rate & {
  tuning?:Partial<Record<Key|`HEAVE_${Field}`,Range>>;
  mass?:number; compression?:number; rebound?:number; supportLimited?:boolean;
  progressive:number; central:boolean; auxiliary:boolean; bars?:Rate; dampers?:Rows; travel?:Rows; heave?:Rows;
  thresholds?:Speeds; heaveSpeeds?:Speeds;
};
export type Sets = Record<string,Record<Axle,AxleRates>>;
export const parts:Part[] = ["springs","dampers","bars","travel","heave"];
export const emptyRates = {springs:{}, dampers:{}, bars:{}, travel:{}, heave:{}};
export type Rates = Record<Part,Choices>;
const keys:Record<Part,Key[]> = {
  springs:["SPRING_RATE"],bars:["ARB"],
  dampers:["DAMP_BUMP","DAMP_REBOUND","DAMP_FAST_BUMP","DAMP_FAST_REBOUND"],
  heave:["SPRING_RATE","DAMP_BUMP","DAMP_REBOUND","DAMP_FAST_BUMP","DAMP_FAST_REBOUND"],
  travel:["BUMP_STOP_RATE","PACKER_RANGE"],
};

export function readRates(raw:string,part:Part): Choices {
  if (!raw) return {};
  try {
    const draft = JSON.parse(raw);
    const result:Choices = {};
    const valid = (value:number) => Number.isSafeInteger(value) && value >= 0;
    for (const axle of ["F","R"] as const) {
      const edit = draft?.[axle];
      if (typeof edit?.source !== "string" || !edit.source) continue;
      const choice:Choice = {source:edit.source};
      for (const k of keys[part]) {
        const pos = edit.tune?.[k];
        if (Number.isFinite(pos) && pos>=0 && pos<=1) (choice.tune ??= {})[k]=pos;
        else if (part==="springs" || part==="bars") {
          if (valid(edit.step)) choice.step=edit.step;
        } else if (k!=="ARB" && valid(edit.steps?.[k])) (choice.steps ??= {})[k]=edit.steps[k];
      }
      result[axle]=choice;
    }
    return result;
  } catch { return {}; }
}

export function spanFor(row:AxleRates,part:Part,key:Key) {
  return row.tuning?.[part==="heave" && key!=="ARB" ? `HEAVE_${key}` as const : key];
}

/** Re-evaluate the saved position against the current fitted hardware. Pure. */
export function selectedRate(row:AxleRates|undefined,part:Part,key:Key,edit?:Choice) {
  if (!row) return;
  const span=spanFor(row,part,key);
  const position=edit?.tune?.[key];
  if (span && position!=null) return span.min+(span.max-span.min)*position;
  const single=part==="springs" || part==="bars";
  const rate=part==="springs" ? row : part==="bars" ? row.bars : key!=="ARB" ? row[part]?.[key] : undefined;
  const step=single ? edit?.step : key!=="ARB" ? edit?.steps?.[key] : undefined;
  return step==null ? rate?.rate : rate?.steps[step];
}

export function springRate(sets:Sets, car:string, rates:Rates, axle:Axle) {
  const edit = rates.springs[axle];
  return selectedRate(sets[edit?.source ?? car]?.[axle],"springs","SPRING_RATE",edit);
}

/** Convert the absolute profile target to the unscaled damper slider position. Pure. */
function damperTarget(row:AxleRates,part:Part,profile:Profile,selected:number,donor:boolean) {
  const spring=part==="heave" ? row.heave?.SPRING_RATE : row;
  const reference=spanFor(row,part,"SPRING_RATE")?.[profile];
  if (!spring || !reference) return 1;
  const rate=part==="heave" ? reference : selected;
  return damperScale(rate,reference)/(donor ? damperScale(rate,spring.rate) : 1);
}

/** Generate ordinary editable choices once, preserving each fitted source. Pure. */
export function autoTune(sets:Sets,car:string,rates:Rates,axles:readonly Axle[],profile?:Profile):Rates {
  const next={...rates};
  for (const part of parts) {
    const choices={...rates[part]};
    for (const axle of axles) {
      if (!profile) { delete choices[axle]; continue; }
      const source=choices[axle]?.source ?? car;
      const row=sets[source]?.[axle];
      if (!row?.tuning) continue;
      const tune:Positions={};
      const spring=springRate(sets,car,next,axle) ?? row.rate;
      for (const key of keys[part]) {
        const span=spanFor(row,part,key);
        if (!span || span.max<=span.min) continue;
        const factor=key.startsWith("DAMP") ? damperTarget(row,part,profile,spring,source!==car) : 1;
        const value=Math.max(span.min,Math.min(span.max,span[profile]*factor));
        if (value!==selectedRate(row,part,key)) tune[key]=(value-span.min)/(span.max-span.min);
      }
      if (Object.keys(tune).length) choices[axle]={source,tune};
      else if (source===car) delete choices[axle];
      else choices[axle]={source};
    }
    next[part]=choices;
  }
  return next;
}
