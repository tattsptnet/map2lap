import {useEffect, useState} from "react";
import {get} from "../api";
import type {Axle} from "../editor/scene/garageSize";
import {GarageSource} from "./GarageSource";
import styles from "./GarageRates.module.css";

const damping = {
  DAMP_BUMP:"Bump", DAMP_REBOUND:"Rebound", DAMP_FAST_BUMP:"Fast bump", DAMP_FAST_REBOUND:"Fast rebound",
};
const controls = {...damping,SPRING_RATE:"Central spring",BUMP_STOP_RATE:"Bump stop rate",PACKER_RANGE:"Packer range"};
const fields = Object.keys(controls) as Field[];
const names = {springs:"Springs",dampers:"Dampers",bars:"Anti-roll bars",travel:"Travel",heave:"Heave"};
const sources = {
  springs:["Spring source","Original springs"],
  dampers:["Damper source","Original dampers"],
  bars:["Bar source","Original anti-roll bars"],
  travel:["Travel source","Original bump stops"],
  heave:["Heave source","Original central assembly"],
};
export type Part = keyof typeof sources;
type Field = keyof typeof controls;
type Choice = {source:string; step?:number; steps?:Partial<Record<Field,number>>};
type Choices = Partial<Record<Axle,Choice>>;
type Rate = {rate:number; steps:number[]};
type Rows = Partial<Record<Field,Rate>>;
type AxleRates = Rate & {
  progressive:number; central:boolean; auxiliary:boolean; bars?:Rate; dampers?:Rows; travel?:Rows; heave?:Rows;
  thresholds?:{DAMP_FAST_BUMPTHRESHOLD:number; DAMP_FAST_REBOUNDTHRESHOLD:number};
};
type Sets = Record<string,Record<Axle,AxleRates>>;
export const parts = Object.keys(sources) as Part[];
export const emptyRates = {springs:{}, dampers:{}, bars:{}, travel:{}, heave:{}};
export type Rates = Record<Part,Choices>;
export type RateProps = {
  car:string; donors:{id:string; name:string}[]; kit:{front:string; rear:string};
  rates:Rates; changeRates:(part:Part,value:Choices)=>void; disabled:boolean;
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
      if (part !== "springs" && part !== "bars") {
        const steps = Object.fromEntries(fields.filter(k=>valid(edit.steps?.[k])).map(k=>[k,edit.steps[k]]));
        result[axle] = {source:edit.source,steps:Object.keys(steps).length ? steps : undefined};
      } else if (edit.step === undefined || valid(edit.step)) result[axle] = {source:edit.source,step:edit.step};
    }
    return result;
  } catch { return {}; }
}

const fmt = (n:number) => +n.toFixed(2);
const available = (row:AxleRates,part:Part) => row && (part === "springs" || !!row[part]);

function Control({row, stock, label, step, unit, set, note}:{
  row:Rate; stock:number; label:string; step?:number; unit:string;
  set:(index?:number)=>void; note?:string;
}) {
  const {steps} = row;
  const rate = step === undefined ? row.rate : steps[step];
  const original = steps.indexOf(row.rate);
  const show = (v:number)=> v === 0 && label === "Bar rate" ? "Off" : fmt(v)+" "+unit;
  function change(index:number) {
    set(index === original || index < 0 ? undefined : index);
  }
  if (rate == null) return <p role="alert">Setting unavailable. Reset this axle.</p>;
  return <div>
    <div className={styles.rate}><span>{label}</span><strong>{show(rate)}</strong></div>
    {steps.length > 0 && (original < 0 ?
      <select aria-label={label} value={step ?? -1} onChange={e=>change(Number(e.target.value))}>
        <option value="-1">Factory · {show(row.rate)}</option>
        {steps.map((v,i)=><option key={i} value={i}>{show(v)}</option>)}
      </select> :
      <input aria-label={label} type="range" min={0} max={steps.length-1} step={1} value={step ?? original}
        aria-valuetext={show(rate)} onChange={e=>change(e.target.valueAsNumber)}/>)}
    <div className={styles.meta}>
      <span>{steps.length ? fmt(steps[0])+" – "+fmt(steps[steps.length-1])+" · "+steps.length+" settings" : "Fixed"}</span>
      {note && <span>{note}</span>}
    </div>
    {rate !== stock && <div className={styles.meta}>
      <span>Stock {show(stock)}</span>
      {stock > 0 && <span>{rate > stock ? "+" : ""}{fmt((rate/stock-1)*100)}%</span>}
    </div>}
  </div>;
}

/** Show fixed values in the collapsed row, with bump before rebound. Pure. */
function fixedValue(row:AxleRates, part:Part) {
  if (part === "dampers" && row.dampers?.DAMP_BUMP && row.dampers.DAMP_REBOUND)
    return fmt(row.dampers.DAMP_BUMP.rate)+" / "+fmt(row.dampers.DAMP_REBOUND.rate)+" N·s/m";
  if (part === "travel" && row.travel?.PACKER_RANGE) return fmt(row.travel.PACKER_RANGE.rate)+" mm";
  const rate = part === "springs" ? row.rate : part === "bars" ? row.bars?.rate :
    part === "travel" ? row.travel?.BUMP_STOP_RATE?.rate : row.heave?.SPRING_RATE?.rate;
  if (rate == null) return "Fixed";
  return part === "bars" && rate === 0 ? "Off" : fmt(rate)+" N/mm";
}

function ComponentControls({sets, axle, car, donors, rates, changeRates, part}:RateProps & {sets:Sets; axle:Axle; part:Part}) {
  const [expanded,expand] = useState(false);
  const title = names[part];
  const [preview,browse] = useState<string>();
  const edit = rates[part][axle];
  const installed = edit?.source ?? car;
  const source = preview === undefined ? installed : preview || car;
  const stock = sets[car][axle];
  const row = sets[source]?.[axle];
  const current = preview === undefined ? edit : undefined;
  function choose(id:string, step?:number, steps?:Choice["steps"]) {
    const next = {...rates[part]};
    if (id === car && step === undefined && !steps) delete next[axle];
    else next[axle] = {source:id, step, steps};
    changeRates(part,next);
  }
  function changeField(field:Field, index?:number) {
    const steps = {...current?.steps};
    if (index === undefined) delete steps[field];
    else steps[field] = index;
    choose(source,undefined,Object.keys(steps).length ? steps : undefined);
  }
  const [label,original] = sources[part];
  const valid = available(stock,part) && available(row,part);
  const multiple = part !== "springs" && part !== "bars" ? part : undefined;
  const adjustable = valid && (multiple ? Object.values(row[multiple]!).some(r=>r.steps.length) :
    (part === "bars" ? row.bars! : row).steps.length > 0);
  const donor = donors.find(c=>c.id === source);
  const summary = donor?.name ?? (!valid ? "Unavailable" : adjustable ? "Adjustable" : fixedValue(row,part));
  return <div className={styles.component}>
    <div className={styles.heading}>
      <button className={styles.toggle} aria-label={title} aria-expanded={expanded} onClick={()=>expand(!expanded)}>
        {title}
        <span title={donor?.name ?? (part === "dampers" ? "Bump / rebound" : undefined)}>{summary}</span>
      </button>
      {edit && <button onClick={()=>choose(car)}>Reset</button>}
    </div>
    {!valid ? <p role="alert">Setting unavailable for this axle.</p> :
      !expanded && !adjustable ? null : multiple ? <>
        {fields.map(field=>{
          const control = row[multiple]?.[field];
          const base = stock[multiple]?.[field];
          if (!control || !base || (!expanded && !control.steps.length)) return null;
          const unit = field === "PACKER_RANGE" ? "mm" : field.startsWith("DAMP") ? "N·s/m" : "N/mm";
          return <Control key={field} row={control} stock={base.rate}
            label={part === "heave" && field.startsWith("DAMP") ? "Central "+controls[field].toLowerCase() : controls[field]} step={current?.steps?.[field]} unit={unit} set={v=>changeField(field,v)}/>;
        })}
        {expanded && part === "dampers" && row.thresholds && <p>Fast bump from {fmt(1000*row.thresholds.DAMP_FAST_BUMPTHRESHOLD)} mm/s ·
          rebound from {fmt(1000*row.thresholds.DAMP_FAST_REBOUNDTHRESHOLD)} mm/s</p>}
      </> : part === "bars" ?
        <Control row={row.bars!} stock={stock.bars!.rate} label="Bar rate" step={current?.step} unit="N/mm" set={v=>choose(source,v)}/> :
        <Control row={row} stock={stock.rate} label={stock.central ? "Central spring" : "Wheel rate"}
          step={current?.step} unit="N/mm" set={v=>choose(source,v)} note={row.progressive ? "Progressive" : "Linear"}/>}
    {expanded && <>
      {part === "dampers" && stock.central && <p>Central damper</p>}
      {part === "heave" && <p>Central spring and dampers work alongside the wheel units.</p>}
      {part === "travel" && <p>Packer ranges use the source dimensions. Mechanical stops stay with the car.</p>}
      <GarageSource label={label} original={original} mixed="" preview={browse} keepStats
        value={installed === car ? "" : installed} cars={donors.filter(c=>available(sets[c.id]?.[axle],part))}
        choose={id=>choose(id || car)}/>
    </>}
  </div>;
}

const axles = ["F","R"] as const;

function Kit({sets,car,rates,changeRates,donors}:RateProps & {sets:Sets}) {
  const [preview,browse] = useState<string>();
  const entries = parts.flatMap(part=>axles.flatMap(axle=>rates[part][axle] ?? []));
  const first = entries[0]?.source;
  const supports = (part:Part,axle:Axle,id:string) => available(sets[id]?.[axle],part);
  const matching = first && parts.every(part=>axles.every(axle=>{
    const edit = rates[part][axle];
    return supports(part,axle,first) ? edit?.source === first && edit.step == null && !edit.steps : !edit;
  }));
  const selected = !first ? "" : matching ? first : "*";
  const source = preview ?? selected;
  function fit(id:string) {
    for (const part of parts) {
      const next:Choices = {};
      for (const axle of axles) if (id && supports(part,axle,id)) next[axle] = {source:id};
      changeRates(part,next);
    }
  }
  return <section className={styles.axle}>
    <div className={styles.heading}>
      <b>Suspension kit</b>
      {first && <button onClick={()=>fit("")}>Reset kit</button>}
    </div>
    <div className={styles.summary}>
      <span>Components</span><span>Front</span><span>Rear</span>
      {parts.filter(part=>axles.some(a=>supports(part,a,car))).map(part=>
        <div key={part}>
          <span>{names[part]}</span>
          {axles.map(a=><span key={a}>{!supports(part,a,car) ? "—" : source === "*" ?
            rates[part][a] ? "Edited" : "Stock" : source && supports(part,a,source) ? "Fitted" : "Stock"}</span>)}
        </div>)}
    </div>
    <GarageSource label="Suspension kit" original="Original suspension" mixed="Custom setup" preview={browse}
      value={selected} cars={donors.filter(c=>sets[c.id])} choose={fit} keepStats/>
    <p>Fits both axles and replaces individual settings. Unavailable components stay stock. Stance and colours stay as set.</p>
    <p>Rates are adapted to each axle. Check travel and clearance in AC after fitting a different kit.</p>
  </section>;
}

export function GarageRates({view,...props}:RateProps & {view:"setup"|"kit"}) {
  const [sets,report] = useState<Sets|null>();
  const query = new URLSearchParams({front:props.kit.front,rear:props.kit.rear});
  const url = "/api/garage/"+encodeURIComponent(props.car)+"/rates?"+query;
  useEffect(()=>{
    const controller = new AbortController();
    void get<Sets>(url,controller.signal).then(result=>{
      if (!controller.signal.aborted) report(result?.[props.car] ? result : null);
    });
    return ()=>controller.abort();
  },[url,props.car]);
  if (sets === undefined) return <p role="status">Reading installed suspension…</p>;
  if (!sets) return <p role="alert">Suspension data unavailable for this car.</p>;
  return <fieldset className={styles.controls} disabled={props.disabled}>
    {view === "kit" ? <Kit sets={sets} {...props}/> : <>
      <p className={styles.hint}>Open a component for details and donor options.</p>
      {axles.map(axle=>{
        const title = axle === "F" ? "Front axle" : "Rear axle";
        return <section key={axle} className={styles.axle} role="group" aria-label={title}>
          <b className={styles.axleTitle}>{title}</b>
          {parts.filter(part=>available(sets[props.car][axle],part)).map(part=>
            <ComponentControls key={part} sets={sets} axle={axle} part={part} {...props}/>)}
        </section>;
      })}
      <p>Rates adapt to the sprung mass on each axle. Export with physics to apply them in AC.
        The showroom shows static stance.</p>
    </>}
  </fieldset>;
}
