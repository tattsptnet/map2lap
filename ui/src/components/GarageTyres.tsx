import {useEffect, useState} from "react";
import {get} from "../api";
import {tyreRanges, type CompoundChoice, type TyreField, type TyreSetup} from "../editor/scene/garagePaint";
import type {Axle, Sizes} from "../editor/scene/garageSize";
import {Seg} from "./Seg";
import {useSuspensionHint} from "./SuspensionHint";
import {BRIEF_TOAST_MS, toasts} from "./toastStore";
import styles from "./GarageTyres.module.css";

type Fit = {car:string; kit:{front:string; rear:string}; sizes:Sizes; compound?:CompoundChoice};
const terms = {
  FZ0:["Reference load","Load per tyre in newtons at which the two grip coefficients apply. Changing it shifts the grip curve without changing the car’s weight."],
  DX_REF:["Longitudinal grip","Grip coefficient at the reference load. Higher values allow more force for acceleration and braking."],
  DY_REF:["Lateral grip","Grip coefficient at the reference load. Higher values allow more cornering force."],
  LS_EXPX:["Drive sensitivity","Load exponent for acceleration and braking. Closer to 1 means the tyre loses less grip per unit of load as it carries more weight."],
  LS_EXPY:["Corner sensitivity","Load exponent for cornering. Closer to 1 means the outside tyre loses less grip per unit of load as weight transfers in a turn."],
};

/** Ask the export code for the fitted baseline. Slider changes only override individual fields. */
function useFittedTyres({car,kit,sizes,compound}:Fit) {
  const [result,report] = useState<{url:string; values:TyreSetup}>();
  const query = new URLSearchParams({front:kit.front,rear:kit.rear});
  if (compound!=null) query.set("compound",JSON.stringify(compound));
  if (Object.keys(sizes).length) query.set("sizes",JSON.stringify(sizes));
  const url = "/api/garage/"+encodeURIComponent(car)+"/tyre-values?"+query;
  useEffect(()=>{
    const controller = new AbortController();
    const timer = window.setTimeout(async ()=>{
      const values = await get<TyreSetup & {error?:string}>(url,controller.signal);
      if (controller.signal.aborted) return;
      if (values && !values.error) report({url,values});
      else toasts.post({id:"garage-tyres",tone:"error",title:"Could not load tyre settings",duration:BRIEF_TOAST_MS});
    },100);
    return ()=>{window.clearTimeout(timer); controller.abort();};
  },[url]);
  return result?.url===url ? result.values : undefined;
}

function Control({field,base,edit,set}:{field:TyreField; base:number; edit?:number; set:(value?:number)=>void}) {
  const [label,help] = terms[field];
  const hint = useSuspensionHint(label,help);
  const [min,max,step] = tyreRanges[field];
  const value = edit ?? base;
  const text = field==="FZ0" ? Math.round(value)+" N" : String(+value.toFixed(4));
  return <div className={styles.control}>
    <div className={styles.line}>
      {hint.term}<small>{field}</small>
      {edit!=null && <button type="button" aria-label={"Reset "+field} title="Reset to fitted value" onClick={()=>set()}>↺</button>}
      <output>{text}</output>
    </div>
    <input type="range" min={min} max={max} step={step} value={value}
      aria-label={field} aria-valuetext={text} {...hint.focus}
      onChange={event=>set(event.target.valueAsNumber)}/>
  </div>;
}

export function GarageTyres(props:Fit & {rear:boolean; edits?:TyreSetup; change:(edits:TyreSetup)=>void}) {
  const [axle,select] = useState<Axle>(props.rear ? "R" : "F");
  const values = useFittedTyres(props);
  const row = values?.[axle];
  const edits = props.edits?.[axle];
  function update(field?:TyreField,value?:number) {
    const next = {...props.edits};
    const changes = {...edits};
    if (field && value!=null && value!==row?.[field]) changes[field] = value;
    else if (field) delete changes[field];
    if (field && Object.keys(changes).length) next[axle] = changes;
    else delete next[axle];
    props.change(next);
  }
  if (!values || !(Object.keys(values.F ?? {}).length || Object.keys(values.R ?? {}).length)) return null;
  return <section className={styles.settings} aria-label="Tyre physics">
    <div className={styles.line}>
      <strong>Tyre physics</strong>
      {edits && <button type="button" onClick={()=>update()}>Reset axle</button>}
    </div>
    <Seg choices={[["F","Front axle"],["R","Rear axle"]]} value={axle} onChoose={select} className={styles.axles}/>
    {(Object.keys(tyreRanges) as TyreField[]).map(field=>row?.[field]!=null &&
      <Control key={field} field={field} base={row[field]} edit={edits?.[field]} set={value=>update(field,value)}/>)}
  </section>;
}
