import type {Retrofit} from "../editor/scene/garage";
import {useEffect, useId, useState} from "react";
import {get} from "../api";
import {GarageControls} from "./GarageControls";
import {clutchCheck, curve, maxTorquePercent, sample, motorControls, type Controls, type Curves, type EngineEdit, type Motor, type Point} from "./engineCurves";
import {swapGearbox, type Transmission} from "./transmission";
import {GarageSource} from "./GarageSource";
import {Seg} from "./Seg";
import styles from "./GarageEngine.module.css";

type Props = {car:string; donors:{id:string;name:string}[]; edit?:EngineEdit; disabled:boolean;
  sets?:Engines|null;
  retrofit?:Retrofit|null; controls?:Controls; changeControls:(value:Controls)=>void; gearWarning?:string|null;
  transmission?:Transmission; setTransmission:(edit:Transmission,resetFinal?:boolean)=>void; save:(edit?:EngineEdit)=>void};
type Engines = Record<string,Motor>;
const peak = (points:Point[])=>points.reduce((best,p)=>p[1]>best[1] ? p : best);
const metrics = ["power","torque"] as const;
const colours = {power:styles.power,torque:styles.torque};
const rounded = (n:number)=>+n.toFixed(2);

const lines = [
  {name:"Original",dash:"5 4"},
  {name:"Donor",dash:"2 3"},
  {name:"Tuned",dash:undefined},
] as const;
type Line = typeof lines[number]["name"];

function Chart({current,stock,donor,adjusted,factory}:{current:Curves; stock:Curves; donor?:Curves; adjusted:boolean; factory:Curves|null}) {
  const [rpm,probe] = useState<number>();
  const [hidden,hide] = useState<Partial<Record<Line,boolean>>>({});
  const maps = {Original:stock,Donor:donor,Tuned:adjusted?current:undefined};
  const active = adjusted ? "Tuned" : donor ? "Donor" : "Original";
  const available = lines.filter(line=>maps[line.name]);
  const shown = available.filter(line=>!hidden[line.name]);
  const visible = shown.length ? shown : available.filter(line=>line.name===active);
  const series = visible.map(line=>maps[line.name]!);
  const points = series.flatMap(s=>s.power.concat(s.torque));
  const top = Math.ceil(peak(points)[1]/20)*20;
  const max = Math.ceil(Math.max(...points.map(p=>p[0]))/1000)*1000;
  const x = (n:number)=>32+n/max*268;
  const y = (n:number)=>148-n/top*137;
  const unit = {power:"PS",torque:"Nm"};
  return <>
    <div className={styles.values}>
      {metrics.map(key=>{
        const [at,value] = peak(current[key]);
        const delta = active!=="Original" ? Math.round(value)-Math.round(peak(stock[key])[1]) : undefined;
        return <div key={key} className={colours[key]}>
          <span>Base {key==="power" ? "Power" : "Torque"}</span>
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
      {visible.map(({name,dash})=>metrics.map(k=><polyline key={name+k} className={colours[k]} fill="none"
        stroke="currentColor" strokeWidth={name===active?2.4:1.7} strokeDasharray={name===active?undefined:dash}
        opacity={name===active?1:.75} points={maps[name]![k].map(([a,b])=>x(a)+","+y(b)).join(" ")}/>))}
      {rpm!=null && <>
        <path d={"M"+x(rpm)+" 11v137"} stroke="var(--text)" strokeWidth="1"/>
        <g transform={"translate("+(rpm<max/2?162:33)+" 10)"}>
          <rect width="138" height={24+visible.length*17} rx="5" fill="var(--panel)" stroke="var(--line)"/>
          <text x="7" y="15">{rpm} rpm</text>
          {visible.map(({name},i)=><g key={name} transform={"translate(0 "+(32+i*17)+")"}>
            <text x="7">{name}</text>
            {metrics.map((k,j)=>{
              const n = sample(maps[name]![k],rpm);
              return <text key={k} className={colours[k]} x={j?132:84} textAnchor="end">
                {n==null?"—":Math.round(n)+" "+unit[k]}
              </text>;
            })}
          </g>)}
        </g>
      </>}
    </svg>
    <div className={styles.legend} role="group" aria-label="Visible engine curves">
      {lines.map(line=>{
        const on = visible.includes(line);
        return <button key={line.name} aria-pressed={on} aria-label={line.name+" curves"}
          disabled={!maps[line.name] || (on && visible.length===1)}
          onClick={()=>hide(Object.fromEntries(lines.map(l=>[l.name,l===line?on:!!maps[l.name] && !visible.includes(l)])))}>
          <svg width="16" height="6" aria-hidden="true"><path d="M0 3H16" stroke="currentColor" strokeWidth="2"
            strokeDasharray={line.name===active?undefined:line.dash}/></svg>{line.name}
        </button>;
      })}
    </div>
    {factory && <div className={styles.reference}>
      <span>Factory</span>
      {metrics.map(k=>{
        const [at,n] = peak(factory[k]);
        return <b key={k} title={at+" rpm"}>{Math.round(n)} {k==="power"?"hp":"Nm"}</b>;
      })}
    </div>}
  </>;
}

function Slider({label,value,min,max,display,set}:{label:string;value:number;min:number;max:number;
  display:string;set:(value:number)=>void}) {
  return <label className={styles.slider}>{label}<output>{display}</output>
    <input type="range" min={min} max={max} value={value} aria-label={label} aria-valuetext={display}
      onChange={e=>set(e.target.valueAsNumber)}/>
  </label>;
}

function DonorOption({label,checked,choose,fitted,spec}:{label:string; checked:boolean; choose:(use:boolean)=>void;
  fitted:string; spec?:string}) {
  const id = useId();
  return <>
    <label className={styles.option}>
      <input type="checkbox" checked={checked} aria-describedby={checked ? undefined : id}
        onChange={e=>choose(e.target.checked)}/>
      {label}
    </label>
    {!checked && <p className={styles.fitted} id={id}>Fitted · {fitted}{spec && " · "+spec}</p>}
  </>;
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
    <Slider label="Torque scale" min={50} max={maxTorquePercent} value={scale} display={scale+"%"}
      set={v=>change({...edit,torque:v===100?undefined:v})}/>
    <details className={styles.points}>
      <summary>Edit torque points</summary>
      <select aria-label="Curve point" value={rpm} onChange={e=>select(Number(e.target.value))}>
        {points.map(([x])=><option key={x} value={x}>{x} rpm{edit.points?.[x] ? " · edited" : ""}</option>)}
      </select>
      <Slider label="Point torque" min={50} max={maxTorquePercent} value={point} display={rounded(base*point/100)+" Nm · "+point+"%"}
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

export function useMotors(car:string, enabled:boolean) {
  const [sets,report] = useState<Engines|null>();
  useEffect(()=>{
    if (!enabled) return;
    const controller = new AbortController();
    void get<Engines>("/api/garage/engines/sets",controller.signal).then(result=>{
      if (!controller.signal.aborted) report(result?.[car] ? result : null);
    });
    return ()=>controller.abort();
  },[car,enabled]);
  return sets;
}

export function GarageEngine({sets,car,donors,edit,disabled,save,transmission,setTransmission,controls,changeControls,gearWarning,retrofit}:Props) {
  const [preview,browse] = useState<string>();
  const [mode,show] = useState<"physics"|"controls">("physics");
  if (sets===undefined) return <p className={styles.message} role="status">Reading installed engines…</p>;
  if (!sets) return <p className={styles.message} role="alert">Engine data unavailable.</p>;
  const source = preview===undefined ? edit?.source ?? car : preview || car;
  const motor = sets[source];
  const original = sets[car];
  const active:EngineEdit = preview===undefined && edit ? edit : {source};
  const adjusted = !!(active.torque || active.limiter || active.points);
  const {tuned,source:clutchSource,capacity,warning} = clutchCheck(sets,car,active,transmission);
  const limit = active.limiter ?? motor?.limiter;
  const boxSource = transmission?.source ?? car;
  const partName = (id:string)=>id===car ? "Original" : donors.find(c=>c.id===id)?.name ?? "Unavailable";
  const baseline = curve(original,{source:car});
  function change(next:EngineEdit) {
    save(next.source===car && !next.torque && !next.points && !next.limiter && !next.boost ? undefined : next);
  }
  function selectEngine(id:string) {
    if (id && sets?.[id]) changeControls(motorControls(controls,id,sets[id],edit?.source));
    else if (controls) changeControls({...controls,...(controls.tc===source && {tc:undefined,tcOff:undefined,tcSetup:undefined}),
      ...(controls.abs===source && {abs:undefined,absOff:undefined,absSetup:undefined})});
    change({source:id || car});
  }
  const fitted = sets[boxSource]?.gearbox;
  const controlProps = {retrofit,sets,car,motor,engine:active,edit:controls,
    change:changeControls,count:fitted?.ratios.length ?? 0,warning:gearWarning,disabled};
  return <div className={styles.panel}>
    <Seg choices={[[ "physics","Physics"],["controls","Controls"]]} value={mode} onChoose={show}/>
    {mode==="controls" ? <GarageControls {...controlProps}/> : <>
    {motor ? <>
      <Chart current={tuned} stock={baseline} donor={source!==car ? curve(motor,{source}) : undefined}
        adjusted={adjusted} factory={motor.factory}/>
      {!!motor.gates.length && <p className={styles.boost}>Before turbo boost</p>}
      {(original.hybrid || motor.hybrid) && <p>Base curves exclude electric assistance.</p>}
    </> : <p role="alert">Engine unavailable. Choose a different source or reset the engine.</p>}
    <fieldset disabled={disabled}>
      <GarageSource label="Engine source" original="Original engine" mixed="" preview={browse} keepStats
        value={!edit || edit.source===car ? "" : edit.source} cars={donors.filter(c=>sets[c.id])}
        choose={selectEngine}/>
      {source!==car && motor && <p>
        {preview!=null ? "Included on selection" : "Fitted"} · {[
          (preview!=null ? controls?.tc!==true && motor.tc : !controls?.tcOff && controls?.tc===source) && "donor TC",
          (preview!=null ? controls?.abs!==true && motor.abs : !controls?.absOff && controls?.abs===source) && "donor ABS",
        ].filter(Boolean).join(" + ") || "no donor aids"}.
      </p>}
      {source!==car && original.gearbox && motor?.gearbox &&
        <DonorOption label={`Use donor gearbox · ${motor.gearbox.ratios.length}-speed`} checked={boxSource===source}
          fitted={partName(boxSource)} spec={fitted ? fitted.ratios.length+"-speed" : undefined}
          choose={use=>setTransmission(swapGearbox(use ? source : car,transmission),true)}/>}
      {source!==car && !!motor?.clutch && !!original.clutch &&
        <DonorOption label={`Use donor clutch · ${motor.clutch} Nm`} checked={clutchSource===source && transmission?.clutch==null}
          fitted={partName(clutchSource)} spec={capacity!=null ? capacity+" Nm" : undefined}
          choose={use=>{
            if (transmission?.clutchSource || transmission?.clutch!=null) {
              setTransmission({...transmission,clutchSource:undefined,clutch:undefined});
            }
            change({...active,clutch:use || undefined});
          }}/>}
      {transmission && limit && ((transmission.upRpm ?? 0)>=limit || (transmission.downRpm ?? 0)>=limit) &&
        <div className={styles.warning} role="alert">
          Manual shift points must be below {limit} rpm.{" "}
          <button className={styles.reset} onClick={()=>setTransmission({...transmission,upRpm:undefined,downRpm:undefined})}>Reset shift points</button>
        </div>}
      {warning && <p className={styles.warning} role="alert">{warning}</p>}
      <div className={styles.heading}>
        <b>{!motor ? "Missing engine" : motor.gates.length ? "Turbocharged" : "No turbo configured"}</b>
        {edit && <button className={styles.reset} onClick={()=>selectEngine("")}>Reset engine</button>}
      </div>
      {motor && <Tune key={source} edit={active} motor={motor} change={change}/>}
    </fieldset>
    </>}
  </div>;
}
