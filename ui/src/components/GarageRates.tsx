import {useEffect, useState} from "react";
import {get} from "../api";
import type {Axle, Sizes} from "../editor/scene/garageSize";
import {standard, type Stance, type AxleEdit} from "../editor/scene/garageStance";
import {sameSettings} from "./garageSettings";
import type {CompoundChoice} from "../editor/scene/garagePaint";
import {damperScale, loadCase} from "./suspensionLoad";
import {autoTune, parts, selectedRate, spanFor, springRate, type Key, type Choices, type Part, type Profile,
  type Rate, type Rates, type Range, type Sets, type Speeds, type AxleRates} from "./suspensionTuning";
export {emptyRates, parts, readRates, type Sets, type Rates, type Part} from "./suspensionTuning";
import type {Appearance} from "../editor/scene/garage";
import {alignmentCorrection, suspensionAngles} from "./suspensionGeometry";
import {Seg} from "./Seg";
import {GarageSource} from "./GarageSource";
import {useSuspensionHint} from "./SuspensionHint";
import styles from "./GarageRates.module.css";

const damping = {
  DAMP_BUMP:"Bump", DAMP_REBOUND:"Rebound", DAMP_FAST_BUMP:"Fast bump", DAMP_FAST_REBOUND:"Fast rebound",
};
const controls = {...damping,SPRING_RATE:"Central spring",BUMP_STOP_RATE:"Bump stop rate",PACKER_RANGE:"Packer range"};
type Field = keyof typeof controls;
const fields = Object.keys(controls) as Field[];
const names = {springs:"Springs",dampers:"Dampers",bars:"Anti-roll bars",travel:"Travel",heave:"Heave"};
const sectionHelp = {
  springs:"Springs support the car. A higher rate means less compression under the same load.",
  dampers:"Dampers slow suspension movement. Bump controls compression and rebound controls extension.",
  bars:"The anti-roll bar links the two wheels. A stiffer bar reduces body roll but couples the wheels more over uneven bumps.",
  travel:"Controls when the bump stops engage and how firmly they resist compression. The car keeps its mechanical limits.",
  heave:"The central spring and dampers work alongside the wheel units when both wheels move together.",
};
const fieldHelp = {
  DAMP_BUMP:"Resists compression during slower movements such as braking. Higher values slow the initial dive.",
  DAMP_REBOUND:"Controls how quickly the suspension extends again. Too much can keep it compressed over repeated bumps.",
  DAMP_FAST_BUMP:"Resists rapid compression over sharp bumps or kerbs. Higher values can make impacts feel harsher.",
  DAMP_FAST_REBOUND:"Resists rapid extension after a bump. Higher values slow the wheel’s return to the road.",
  SPRING_RATE:"A stiffer central spring reduces how far the body settles when both wheels compress together.",
  BUMP_STOP_RATE:"Extra stiffness once the bump stop engages. Higher values resist bottoming out more abruptly.",
  PACKER_RANGE:"Compression before the bump stop engages. A smaller gap brings in the extra stiffness sooner.",
};
const sources = {
  springs:["Spring source","Original springs"],
  dampers:["Damper source","Original dampers"],
  bars:["Bar source","Original anti-roll bars"],
  travel:["Travel source","Original bump stops"],
  heave:["Heave source","Original central assembly"],
};
export type RateProps = {
  ratesPending:boolean;
  sizes:Sizes; stance:Stance;
  car:string; donors:{id:string; name:string}[]; kit:{front:string; rear:string};
  rates:Rates; changeRates:(part:Part,value:Choices)=>void; disabled:boolean;
};

const fmt = (n:number) => +n.toFixed(2);
const available = (row:AxleRates,part:Part) => row && (part === "springs" || !!row[part]);

function explanation(field:Field, speeds?:Speeds) {
  const speed = field==="DAMP_FAST_BUMP" ? speeds?.DAMP_FAST_BUMPTHRESHOLD :
    field==="DAMP_FAST_REBOUND" ? speeds?.DAMP_FAST_REBOUNDTHRESHOLD : undefined;
  return fieldHelp[field]+(speed==null ? "" : " Starts at a damper speed of "+fmt(speed*1000)+" mm/s.");
}

function Control({row, label, help, step, unit, set, note, span, position, factor=1}:{
  row:Rate; label:string; help:string; step?:number; unit:string; span?:Range; position?:number; factor?:number;
  set:(index?:number,position?:number)=>void; note?:string;
}) {
  const {steps} = row;
  const [fine,setFine]=useState(false);
  const show = (v:number)=> v === 0 && label === "Bar rate" ? "Off" : fmt(v*factor)+" "+unit;
  // Preserve native AC click indices even when the original rate falls between clicks.
  const points = steps.map((value,index)=>({value,index:value===row.rate ? undefined : index}));
  if (!steps.includes(row.rate)) {
    points.push({value:row.rate,index:undefined});
    points.sort((a,b)=>a.value-b.value);
  }
  const hint = useSuspensionHint(label,help);
  const free = span && span.max>span.min && (fine || position!=null || points.length===1);
  const rate = span && position!=null ? span.min+position*(span.max-span.min) : step==null ? row.rate : steps[step];
  if (rate == null) return <p role="alert">Setting unavailable. Reset this axle.</p>;
  const factory = rate===row.rate;
  const min = free ? span.min : points[0].value;
  const max = free ? span.max : points[points.length-1].value;
  // Use one thousand divisions so small damper and spring changes survive keyboard input.
  const last = free ? 1000 : points.length-1;
  const index = free ? Math.round((rate-min)/(max-min)*last) : points.findIndex(p=>p.value===rate);
  function adjust(i:number) {
    if (!free) return set(points[i].index);
    // Keep fine adjustment active when a drag crosses the factory point.
    setFine(true);
    if (i===Math.round((row.rate-min)/(max-min)*last)) set();
    else set(undefined,i/last);
  }
  return <div>
    <div className={styles.rate}>{hint.term}<strong>{show(rate)}</strong></div>
    {last>0 && <>
      <input {...hint.focus} aria-label={label} type="range" min={0} max={last} step={1} value={index}
        aria-valuetext={(factory ? "Factory · " : "")+show(rate)}
        onChange={e=>adjust(e.target.valueAsNumber)}/>
      <div className={styles.meta}>
        <span>{fmt(min*factor)}</span>
        {factory ? <span>Factory</span> : <button onClick={()=>set()}>Restore {show(row.rate)}</button>}
        {span && points.length>1 && <button onClick={()=>{
          if (position!=null) {
            const nearest=points.reduce((best,p)=>Math.abs(p.value-rate)<Math.abs(best.value-rate) ? p : best);
            set(nearest.index);
          }
          setFine(!free);
        }}>{free ? "AC steps" : "Fine tune"}</button>}
        <span>{fmt(max*factor)}</span>
      </div>
    </>}
    {note && <div className={styles.meta}>{note}</div>}
  </div>;
}

function ComponentControls({sets, axle, car, donors, rates, changeRates, part, expanded, toggle}:RateProps & {
  sets:Sets; axle:Axle; part:Part; expanded:boolean; toggle:()=>void;
}) {
  const title = names[part];
  const hint = useSuspensionHint(title,sectionHelp[part]);
  const [preview,browse] = useState<string>();
  const edit = rates[part][axle];
  const installed = edit?.source ?? car;
  const source = preview === undefined ? installed : preview || car;
  const stock = sets[car][axle];
  const row = sets[source]?.[axle];
  const current = preview === undefined ? edit : undefined;
  const [label,original] = sources[part];
  const valid = available(stock,part) && available(row,part);
  const multiple = part !== "springs" && part !== "bars" ? part : undefined;
  function choose(id:string,settings:Omit<NonNullable<typeof edit>,"source">={}) {
    const next = {...rates[part]};
    if (id===car && !Object.keys(settings).length) delete next[axle];
    else next[axle] = {source:id,...settings};
    changeRates(part,next);
  }
  function binding(field:Key) {
    const single=field==="ARB" || !multiple;
    return {
      span:spanFor(row,part,field),position:current?.tune?.[field],
      step:single ? current?.step : current?.steps?.[field],
      set:(index?:number,position?:number)=>{
        const steps={...current?.steps},tune={...current?.tune};
        if (position==null) delete tune[field];
        else tune[field]=position;
        if (!single) {
          if (index==null) delete steps[field];
          else steps[field]=index;
        }
        choose(source,{
          ...(Object.keys(tune).length ? {tune} : {}),
          ...(Object.keys(steps).length ? {steps} : {}),
          ...(single && index!=null ? {step:index} : {}),
        });
      }
    };
  }
  const donor = donors.find(c=>c.id === source);
  const spring = row?.heave?.SPRING_RATE;
  let factor = 1;
  if (source!==car && row && part==="dampers")
    factor = damperScale(springRate(sets,car,rates,axle) ?? row.rate,row.rate);
  if (source!==car && spring && part==="heave")
    factor = damperScale(selectedRate(row,part,"SPRING_RATE",current) ?? spring.rate,spring.rate);
  function summary() {
    if (!valid) return "Unavailable";
    const selected = (field:Key)=>selectedRate(row,part,field,current);
    if (part==="dampers") {
      const bump = selected("DAMP_BUMP"), rebound = selected("DAMP_REBOUND");
      return bump!=null && rebound!=null ? fmt(bump*factor)+" / "+fmt(rebound*factor)+" N·s/m" : "Unavailable";
    }
    const packer = selected("PACKER_RANGE");
    if (part==="travel" && packer!=null) return fmt(packer)+" mm";
    const rate = multiple ? selected(part==="travel"?"BUMP_STOP_RATE":"SPRING_RATE") :
      selected(part==="bars" ? "ARB" : "SPRING_RATE");
    if (rate==null) return "Unavailable";
    return part==="bars" && rate===0 ? "Off" : fmt(rate)+" N/mm";
  }
  return <div className={styles.component}>
    <div className={styles.heading}>
      <button className={styles.toggle} {...hint.focus} aria-label={title} aria-expanded={expanded} onClick={toggle}>
        {hint.term}
        {!expanded && <span data-edited={!!edit} title={donor?.name ?? (part === "dampers" ? "Bump / rebound" : undefined)}>{summary()}</span>}
      </button>
      {expanded && edit && <button onClick={()=>choose(car)}>Reset</button>}
    </div>
    {expanded && <>
      {!valid ? <p role="alert">Setting unavailable for this axle.</p> : multiple ? <>
        {fields.map(field=>{
          const value = row[multiple]?.[field];
          if (!value || !stock[multiple]?.[field]) return null;
          const unit = field === "PACKER_RANGE" ? "mm" : field.startsWith("DAMP") ? "N·s/m" : "N/mm";
          const central = part === "heave" && field.startsWith("DAMP");
          return <Control key={source+field} row={value} help={explanation(field,central ? row.heaveSpeeds : row.thresholds)}
            label={central ? "Central "+controls[field].toLowerCase() : controls[field]}
            {...binding(field)} unit={unit} factor={field.startsWith("DAMP") ? factor : 1}/>;
        })}
      </> : part === "bars" ?
        <Control key={source} row={row.bars!} label="Bar rate" help={sectionHelp.bars}
          {...binding("ARB")} unit="N/mm"/> :
        <Control key={source} row={row} label={stock.central ? "Central spring" : "Wheel rate"}
          help={stock.central ? fieldHelp.SPRING_RATE : "Force needed to move the wheel by 1 mm. A progressive spring gets stiffer as it compresses."}
          {...binding("SPRING_RATE")} unit="N/mm" note={row.progressive ? "Progressive" : "Linear"}/>}
      {part === "springs" && row?.supportLimited && <p>Spring range adjusted to this axle’s limits.</p>}
      {part === "dampers" && stock.central && <p>Central damper</p>}
      <GarageSource label={label} original={original} mixed="" preview={browse} keepStats
        value={installed === car ? "" : installed} cars={donors.filter(c=>available(sets[c.id]?.[axle],part))}
        choose={id=>choose(id || car)}/>
    </>}
  </div>;
}

const axles = ["F","R"] as const;

type FittedRates = RateProps & {sets:Sets};

type StaticSetup=Pick<FittedRates,"sets"|"car"|"rates"|"stance">;

function suspensionLoad({sets,car,rates,stance}:StaticSetup, axle:Axle) {
  const stock = sets[car][axle];
  const wheel = springRate(sets,car,rates,axle);
  if (!stock.mass || !wheel) return;
  const centre = rates.heave[axle];
  const heave = selectedRate(sets[centre?.source ?? car]?.[axle],"heave","SPRING_RATE",centre);
  const travel = rates.travel[axle];
  const fitted = (k:"PACKER_RANGE"|"BUMP_STOP_RATE")=>
    selectedRate(sets[travel?.source ?? car]?.[axle],"travel",k,travel) ?? stock.travel?.[k]?.rate;
  const edit = stance[axle] ?? standard;
  const packer = fitted("PACKER_RANGE");
  // A central spring supports both sides in symmetric compression.
  const rate = (main:number, middle=0)=>stock.central ? main/2 : main+middle/2;
  const scale = stock.central ? .5 : 1;
  return loadCase({mass:stock.mass,compression:stock.compression,rebound:stock.rebound,
    stock:rate(stock.rate,stock.heave?.SPRING_RATE?.rate),rate:rate(wheel,heave),
    packer,stop:(fitted("BUMP_STOP_RATE") ?? 0)*scale,
    stockPacker:stock.travel?.PACKER_RANGE?.rate,stockStop:(stock.travel?.BUMP_STOP_RATE?.rate ?? 0)*scale},edit.height);
}

/** Keep AC link corrections separate from visible changes relative to the stock meshes. Pure. */
export function standingPose(props:Omit<StaticSetup,"sets"> & {sizes:Sizes},sets:Sets|null|undefined,data:Appearance["suspension"]) {
  const angles:Stance={}, stock:Stance={}, preview:Stance={}, physics:Stance={...props.stance};
  for (const axle of axles) {
    const edit:AxleEdit=props.stance[axle] ?? standard;
    if (props.stance[axle]) {
      // Older drafts store plain, relative deltas. Avoid showing a potentially
      // large compensating correction as a visual angle while loading a target.
      preview[axle]=edit.target ? {...standard,height:edit.height} : edit;
    }
    if (!sets?.[props.car] || !data) continue;
    const load=suspensionLoad({...props,sets},axle);
    const {geometry,values}=axle==="F" ? data.front : data.rear;
    const rod=sets[props.car][axle].central ? values.HEAVE_ROD_LENGTH : values.ROD_LENGTH;
    if (!load || rod==null || !geometry) continue;
    const original=suspensionAngles(geometry,load.stockRest-rod*1000,0,0,0);
    if (!original) continue;
    stock[axle]={height:0,...original};
    const offset=props.sizes[axle]?.offset ?? 0;
    const travel=load.rest-rod*1000-edit.height;
    const delta=edit.target ? alignmentCorrection(geometry,travel,offset,edit.target,edit) : edit;
    if (!delta) continue;
    const current=suspensionAngles(geometry,travel,offset,delta.camber,delta.toe);
    if (!current) continue;
    if (edit.target) physics[axle]={...edit,...delta};
    angles[axle]={height:edit.height,...current};
    // Original wheel meshes already include the artist's stock alignment.
    if (props.stance[axle] || offset || load.drop)
      preview[axle]={height:edit.height,camber:current.camber-original.camber,toe:current.toe-original.toe};
  }
  const unresolved=axles.some(k=>props.stance[k]?.target && !angles[k]);
  // An offset alone can affect the showroom even without an explicit stance edit.
  const visualStance=Object.fromEntries(axles.filter(k=>props.stance[k]).map(k=>[k,preview[k]]));
  return {angles,stock,preview,physics,visualStance,unresolved};
}

const profiles = [["street","Street"],["sport","Sport"],["race","Race"]] as const;

function AutoTune({sets,car,rates,changeRates,axle,ratesPending}:FittedRates & {axle?:Axle}) {
  const targets= axle ? [axle] : axles;
  const edited=parts.some(part=>targets.some(key=>rates[part][key]));
  function apply(profile?:Profile) {
    const next=autoTune(sets,car,rates,targets,profile);
    for (const part of parts) changeRates(part,next[part]);
  }
  if (!sets[car].F.tuning) return null;
  const matches = edited && !ratesPending
    ? profiles.filter(([key])=>sameSettings(rates,autoTune(sets,car,rates,targets,key))) : [];
  return <div className={styles.auto} role="group" aria-label="Auto Tune Suspension">
    <div className={styles.heading}>
      <strong>Auto Tune</strong>
      {edited && <button onClick={()=>apply()}>{axle ? "Reset axle" : "Reset setup"}</button>}
    </div>
    <Seg choices={profiles} className={styles.profiles} disabled={ratesPending}
      value={matches.length===1 ? matches[0][0] : undefined} onChoose={apply}/>
  </div>;
}

function Kit(props:FittedRates) {
  const {sets,rates,changeRates,donors} = props;
  const entries = parts.flatMap(part=>axles.flatMap(axle=>rates[part][axle] ?? []));
  const first = entries[0]?.source;
  const supports = (part:Part,axle:Axle,id:string) => available(sets[id]?.[axle],part);
  const matching = first && parts.every(part=>axles.every(axle=>{
    const edit = rates[part][axle];
    return supports(part,axle,first) ? edit?.source === first && edit.step == null && !edit.steps && !edit.tune : !edit;
  }));
  const selected = !first ? "" : matching ? first : "*";
  function kit(id:string) {
    const next:Rates = {springs:{},dampers:{},bars:{},travel:{},heave:{}};
    for (const part of parts) for (const axle of axles)
      if (id && supports(part,axle,id)) next[part][axle] = {source:id};
    return next;
  }
  function fit(id:string) {
    const next = kit(id);
    for (const part of parts) changeRates(part,next[part]);
  }
  return <section className={styles.source}>
    <GarageSource label="Suspension source" original="Original suspension" mixed="Custom setup" preview={()=>{}}
      value={selected} cars={donors.filter(c=>sets[c.id])} choose={fit} keepStats/>
    <AutoTune {...props}/>
  </section>;
}

export function useRateSets(props:Pick<RateProps,"kit"|"car"|"stance"|"sizes"> & {compound?:CompoundChoice},enabled:boolean,immediate:boolean) {
  const [loaded,report] = useState<{url:string;model:string;sets:Sets|null}>();
  const query = new URLSearchParams({front:props.kit.front,rear:props.kit.rear});
  const model = "/api/garage/"+encodeURIComponent(props.car)+"/rates?"+query;
  if (props.compound!=null) query.set("compound",JSON.stringify(props.compound));
  if (Object.keys(props.sizes).length) query.set("sizes",JSON.stringify(props.sizes));
  for (const [key,label] of [["F","frontDrop"],["R","rearDrop"]] as const) {
    const height = props.stance[key]?.height ?? 0;
    if (height) query.set(label,String(-height));
  }
  const url = "/api/garage/"+encodeURIComponent(props.car)+"/rates?"+query;
  useEffect(()=>{
    if (!enabled) return;
    const controller = new AbortController();
    // While dragging ride height, wait for a pause before fitting all donors.
    const timer = window.setTimeout(()=>{
      void get<Sets>(url,controller.signal).then(result=>{
        if (!controller.signal.aborted) report({url,model,sets:result?.[props.car] ? result : null});
      });
    },immediate ? 0 : 150);
    return ()=>{ window.clearTimeout(timer); controller.abort(); };
  },[url,model,props.car,enabled,immediate]);
  // Keep the controls and last fitted rates in place during a height drag.
  // A different car or body kit has a different mass and needs a fresh result.
  return {sets:loaded?.model===model ? loaded.sets : undefined, pending:enabled && loaded?.url!==url};
}

export function GarageRates({view,sets,...props}:RateProps & {view:"setup"|"stance"; sets?:Sets|null}) {
  const [axle,select] = useState<Axle>("F");
  const [opened,open] = useState<Part>();
  if (sets === undefined) return <p role="status">Reading installed suspension…</p>;
  if (!sets) return <p role="alert">Suspension sources unavailable for this car.</p>;
  if (view==="stance") return <fieldset className={styles.controls} disabled={props.disabled}>
    <Kit sets={sets} {...props}/>
  </fieldset>;
  return <>
    <Seg choices={[["F","Front axle"],["R","Rear axle"]]} value={axle} className={styles.axles}
      tabs={{label:"Suspension axles",buttonPrefix:"suspension-tab-",panelPrefix:"suspension-panel-"}}
      onChoose={next=>{if (next!==axle) open(undefined); select(next);}}/>
    {axles.map(key=><section key={key} role="tabpanel" id={"suspension-panel-"+key}
      aria-labelledby={"suspension-tab-"+key} hidden={key!==axle}>
      {key===axle && <fieldset className={styles.controls+" "+styles.axle} disabled={props.disabled}>
        <AutoTune {...props} sets={sets} axle={key}/>
        {parts.filter(part=>available(sets[props.car][key],part)).map(part=>
          <ComponentControls key={part} sets={sets} axle={key} part={part} {...props}
            expanded={opened===part} toggle={()=>open(opened===part ? undefined : part)}/>)}
      </fieldset>}
    </section>)}
  </>;
}
