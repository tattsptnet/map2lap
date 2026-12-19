import {useEffect, useState} from "react";
import {get} from "../api";
import {curve, sample, type Curves, type EngineEdit, type Motor, type Point} from "./engineCurves";
import {GarageSource} from "./GarageSource";
import {Seg} from "./Seg";
import styles from "./GarageEngine.module.css";

type Props = {car:string; donors:{id:string;name:string}[]; edit?:EngineEdit; disabled:boolean;
  save:(edit?:EngineEdit)=>void};
type Engines = Record<string,Motor>;
const peak = (points:Point[])=>points.reduce((best,p)=>p[1]>best[1] ? p : best);
const metrics = ["power","torque"] as const;
const colours = {power:styles.power,torque:styles.torque};
const rounded = (n:number)=>+n.toFixed(2);

function Chart({current,stock,factory}:{current:Curves; stock?:Curves; factory:boolean}) {
  const [rpm,probe] = useState<number>();
  const series = stock ? [stock,current] : [current];
  const points = series.flatMap(s=>s.power.concat(s.torque));
  const top = Math.ceil(peak(points)[1]/20)*20;
  const max = Math.ceil(Math.max(...points.map(p=>p[0]))/1000)*1000;
  const x = (n:number)=>32+n/max*268;
  const y = (n:number)=>148-n/top*137;
  const unit = {power:factory?"hp":"PS",torque:"Nm"};
  return <>
    <div className={styles.values}>
      {metrics.map(key=>{
        const [at,value] = peak(current[key]);
        const delta = stock && Math.round(value)-Math.round(peak(stock[key])[1]);
        return <div key={key} className={colours[key]}>
          <span>{!factory && "Base "}{key==="power" ? "Power" : "Torque"}</span>
          <strong>{Math.round(value)} {unit[key]}</strong>
          <small>{at} rpm {delta!=null && <b>{delta>0?"+":""}{delta} {unit[key]}</b>}</small>
        </div>;
      })}
    </div>
    <svg className={styles.graph} viewBox="0 0 318 174" role="img" aria-label="Engine curves"
      onPointerMove={event=>{
        const rect=event.currentTarget.getBoundingClientRect();
        const fraction=((event.clientX-rect.left)/rect.width*318-32)/268;
        probe(Math.round(Math.min(1,Math.max(0,fraction))*max));
      }} onPointerLeave={()=>probe(undefined)}>
      {[0,.25,.5,.75,1].map(f=><g key={f}>
        <line x1="32" x2="300" y1={y(top*f)} y2={y(top*f)}/>
        <text x="26" y={y(top*f)+4} textAnchor="end">{top*f}</text>
        <text x={x(max*f)} y="165" textAnchor="middle">{max*f}</text>
      </g>)}
      {series.map((s,i)=>metrics.map(k=><polyline key={i+k} className={colours[k]} fill="none"
        stroke="currentColor" strokeWidth={s===stock?1.5:2.4} strokeDasharray={s===stock?"4 4":undefined}
        opacity={s===stock ? .65 : 1} points={s[k].map(([a,b])=>x(a)+","+y(b)).join(" ")}/>))}
      {rpm!=null && <path d={"M"+x(rpm)+" 11v137"} stroke="var(--text)" strokeWidth="1"/>}
    </svg>
    <div className={styles.probe}>{rpm==null ?
      (stock ? "Dashed lines show stock · Hover to inspect" : "Hover to inspect the curve by rpm") :
      [rpm+" rpm",...metrics.map(k=>{
        const n = sample(current[k],rpm);
        return (n==null ? "—" : Math.round(n))+" "+unit[k];
      })].join(" · ")}</div>
  </>;
}

function Slider({label,value,min,max,display,set}:{label:string;value:number;min:number;max:number;
  display:string;set:(value:number)=>void}) {
  return <label className={styles.slider}>{label}<output>{display}</output>
    <input type="range" min={min} max={max} value={value} aria-label={label} aria-valuetext={display}
      onChange={e=>set(e.target.valueAsNumber)}/>
  </label>;
}

function Tune({motor,edit,change}:{motor:Motor;edit:EngineEdit;change:(edit:EngineEdit)=>void}) {
  const [selected,select] = useState<number>();
  const points = motor.curve.filter(([x,y])=>x>0 && y>0);
  const [rpm,base] = points.find(([x])=>x===selected) ?? peak(points);
  const scale = edit.torque ?? 100;
  const point = edit.points?.[rpm] ?? scale;
  const boost = edit.boost ?? 100;
  const limit = edit.limiter ?? motor.limiter;
  function changePoint(value:number) {
    const next:Record<string,number> = {...edit.points,[rpm]:value};
    if (value===scale) delete next[rpm];
    change({...edit,points:Object.keys(next).length ? next : undefined});
  }
  return <>
    <Slider label="Torque scale" min={50} max={150} value={scale} display={scale+"%"}
      set={v=>change({...edit,torque:v===100?undefined:v})}/>
    <details className={styles.points}>
      <summary>Edit torque points</summary>
      <select aria-label="Curve point" value={rpm} onChange={e=>select(Number(e.target.value))}>
        {points.map(([x])=><option key={x} value={x}>{x} rpm{edit.points?.[x] ? " · edited" : ""}</option>)}
      </select>
      <Slider label="Point torque" min={50} max={150} value={point} display={rounded(base*point/100)+" Nm · "+point+"%"}
        set={changePoint}/>
      <p>Each edited point overrides the overall scale at that rpm. Set it back to the overall scale to clear it.</p>
      {edit.points && <button className={styles.reset} onClick={()=>change({...edit,points:undefined})}>Reset points</button>}
    </details>
    <Slider label="Rev limiter" min={motor.minRpm} max={motor.maxRpm} value={limit} display={limit+" rpm"}
      set={v=>change({...edit,limiter:v===motor.limiter?undefined:v})}/>
    <p>Idle {motor.idle} rpm · Original limit {motor.limiter} rpm</p>
    {!!motor.gates.length && <>
      <Slider label="Wastegate" min={50} max={motor.maxBoost} value={boost} display={boost+"%"}
        set={v=>change({...edit,boost:v===100?undefined:v})}/>
      <p>Boost setting · {[...new Set(motor.gates.map(n=>rounded(n*boost/100)))].join(" / ")} bar
        {motor.controlled && " · Dynamic boost controllers active"}</p>
    </>}
  </>;
}

export function GarageEngine({car,donors,edit,disabled,save}:Props) {
  const [sets,report] = useState<Engines|null>();
  const [preview,browse] = useState<string>();
  const [mode,show] = useState<"physics"|"factory">("physics");
  useEffect(()=>{
    const controller = new AbortController();
    void get<Engines>("/api/garage/engines/sets",controller.signal).then(result=>{
      if (!controller.signal.aborted) report(result?.[car] ? result : null);
    });
    return ()=>controller.abort();
  },[car]);
  if (sets===undefined) return <p className={styles.message} role="status">Reading installed engines…</p>;
  if (!sets) return <p className={styles.message} role="alert">Engine data unavailable.</p>;
  const source = preview===undefined ? edit?.source ?? car : preview || car;
  const motor = sets[source];
  const original = sets[car];
  const active:EngineEdit = preview===undefined && edit ? edit : {source};
  const factory = mode==="factory" && !!motor?.factory;
  const changed = source!==car || !!(active.torque || active.limiter || active.points || active.boost);
  const tuned = motor && curve(motor,active);
  const capacity = active.clutch ? motor?.clutch : original.clutch;
  const baseline = factory ? original.factory : curve(original,{source:car});
  function change(next:EngineEdit) {
    save(next.source===car && !next.torque && !next.points && !next.limiter && !next.boost ? undefined : next);
  }
  return <div className={styles.panel}>
    <Seg choices={[[ "physics","Physics"],["factory","Factory"]]} value={factory?"factory":"physics"}
      onChoose={show} disabledChoice={motor?.factory ? undefined : "factory"}/>
    {motor ? <>
      <Chart current={factory ? motor.factory! : tuned}
        stock={(factory ? source!==car : changed) ? baseline ?? undefined : undefined} factory={factory}/>
      <p>{factory ? "AC catalogue curves for the original engines. Tuning is shown under Physics." :
        "Base map in PS and Nm. Boost and hybrid assistance are excluded."}
        {!motor.factory && " No factory curves available."}</p>
    </> : <p role="alert">Engine unavailable. Choose a different source or reset the engine.</p>}
    <fieldset disabled={disabled}>
      <GarageSource label="Engine source" original="Original engine" mixed="" preview={browse} keepStats
        value={!edit || edit.source===car ? "" : edit.source} cars={donors.filter(c=>sets[c.id])}
        choose={id=>change({source:id || car})}/>
      {source!==car && !!motor?.clutch && !!original.clutch && <label className={styles.clutch}>
        <input type="checkbox" checked={!!active.clutch} onChange={e=>change({...active,clutch:e.target.checked || undefined})}/>
        Use donor clutch · {motor.clutch} Nm
      </label>}
      {!!capacity && tuned && peak(tuned.torque)[1]>capacity &&
        <p className={styles.warning} role="alert">Base torque exceeds the {capacity} Nm clutch limit. The clutch may slip.</p>}
      <div className={styles.heading}>
        <b>{!motor ? "Missing engine" : motor.gates.length ? "Turbocharged" : "No turbo configured"}</b>
        {edit && <button className={styles.reset} onClick={()=>save()}>Reset engine</button>}
      </div>
      {motor && !factory && <Tune key={source} edit={active} motor={motor} change={change}/>}
      {motor && <p>Changing source resets engine adjustments. Gear ratios, sound and 3D model stay with the car.
        {(original.hybrid || motor.hybrid) && " Hybrid systems stay with the car."}</p>}
      <p>Experimental physics export. Automatic shift points follow the rev limit. Check clutch slip and engine damage in AC.</p>
    </fieldset>
  </div>;
}
