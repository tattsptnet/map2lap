import type {Compound} from "../editor/scene/garage";
import type {CompoundChoice, TyreSetup} from "../editor/scene/garagePaint";
import type {Sizes} from "../editor/scene/garageSize";
import {useState} from "react";
import {clutchCheck, type EngineEdit, type Motor} from "./engineCurves";
import {tuneGearing, type GearingInput} from "./gearTune";
import {GarageSource} from "./GarageSource";
import {BRIEF_TOAST_MS, toasts} from "./toastStore";
import {AutoTuneSwitch} from "./AutoTuneSwitch";
import {Seg} from "./Seg";
import {gearSpeeds, shiftPoint, swapGearbox, type ShiftKey, type Transmission} from "./transmission";
import styles from "./GarageTransmission.module.css";

type Props = {
  sets?:Record<string,Motor>|null;
  previousRatios?:number[]; rememberRatios:(source:string,before:number[],after:number[])=>void;
  page:TransmissionTab; show:(value:TransmissionTab)=>void;
  car:string; donors:{id:string;name:string}[]; engine?:EngineEdit; edit?:Transmission;
  limits?:number[]; compound?:CompoundChoice; tyreSetup?:TyreSetup; mass?:number; frontPercent?:number;
  choosePreset?:(value:string)=>void;
  disabled:boolean; tyres?:Compound["sizes"]; sizes:Sizes; preset?:number; save:(next?:Transmission,resetFinal?:boolean)=>void;
};
type Field = {label:string; group?:string; value:number; min:number; max:number; step?:number; unit?:string; set:(n:number)=>void};

function NumberField({label,group,value,min,max,step=1,unit,set}:Field) {
  const [draft,write] = useState<string>();
  const valid = (v:number)=>Number.isFinite(v) && v>=min && v<=max && (step!==1 || Number.isInteger(v));
  return <label className={styles.field}>
    <span>{label}</span>
    <input type="number" aria-label={group ? group+" "+label : label} min={min} max={max} step={step} value={draft ?? value}
      aria-invalid={draft!=null && (!draft || !valid(+draft))}
      onChange={e=>{
        write(e.target.value);
        if (valid(e.target.valueAsNumber)) set(e.target.valueAsNumber);
      }} onBlur={()=>write(undefined)} onKeyDown={e=>{if(e.key==="Enter") e.currentTarget.blur();}}/>
    <small>{unit}</small>
  </label>;
}

function Chart({speeds,rpm}:{speeds:number[];rpm:number}) {
  const top = Math.ceil(Math.max(...speeds)/40)*40;
  const x = (n:number)=>38+n/top*254;
  return <svg className={styles.chart} viewBox="0 0 310 150" role="img" aria-label="Speed by gear">
    {[0,.5,1].map(f=><g key={f}>
      <line x1="38" x2="292" y1={119-f*97} y2={119-f*97}/>
      <text x="33" y={123-f*97} textAnchor="end">{Math.round(rpm*f)}</text>
    </g>)}
    {[0,.25,.5,.75,1].map(f=><text key={f} x={x(top*f)} y="136" textAnchor="middle">{Math.round(f*top)}</text>)}
    {speeds.map((speed,i)=>{
      const previous = speeds[i-1] ?? 0;
      const y = 119-97*previous/speed;
      return <g key={i}>
        <path d={"M"+x(previous)+" "+y+" L"+x(speed)+" 22"} stroke="var(--accent)" strokeWidth="2"/>
        {i>0 && <path d={"M"+x(previous)+" 22V"+y} stroke="var(--muted)" strokeDasharray="3 3"/>}
        <text x={x(speed)} y="15" textAnchor="middle">{i+1}</text>
      </g>;
    })}
  </svg>;
}

const layouts = ["FWD","RWD","AWD"] as const;
const layout = (type?:string)=>type==="AWD2" ? "AWD" : type;

function Drive({car,donors,engine,edit,sets,save}:Pick<Props,"car"|"donors"|"engine"|"save"> & {
  sets:Record<string,Motor>; edit:Transmission;
}) {
  const box = sets[edit.driveSource ?? car]?.gearbox;
  const stock = layout(sets[car].gearbox?.drive);
  const current = layout(box?.drive);
  const options = donors.filter(c=>sets[c.id]?.gearbox?.driveAvailable);
  const matching = (type:string)=>options.filter(c=>layout(sets[c.id].gearbox?.drive)===type);
  const choices = layouts.filter(type=>type===stock || matching(type).length).map(type=>[type,type] as const);
  function select(type:string) {
    if (type===current) return;
    const candidates = matching(type);
    // A conventional AWD baseline exposes the torque split. Keep a fitted donor's own coupling first.
    const donor = candidates.find(c=>c.id===engine?.source) ?? candidates.find(c=>c.id===edit.source)
      ?? candidates.find(c=>sets[c.id].gearbox?.drive==="AWD") ?? candidates[0];
    save({...edit,driveSource:type===stock ? undefined : donor.id,diff:undefined});
  }
  return <>
    <Seg choices={choices} value={current} onChoose={select}/>
    {(edit.driveSource || edit.diff) && <div className={styles.heading}>
      <button onClick={()=>save({...edit,driveSource:undefined,diff:undefined})}>Reset drive</button>
    </div>}
    {box && <Differential key={edit.driveSource ?? car} stock={box.diff} edit={edit} change={save}/>}
  </>;
}

const locks = ["POWER","COAST","PRELOAD"];
const groups = [
  ["","",locks],["FRONT_DIFF_","Front",locks],["REAR_DIFF_","Rear",locks],["CENTRE_DIFF_","Centre",locks],
  ["CENTRE_","Centre",["RAMP_TORQUE","MAX_TORQUE"]],["FRONT_","Torque split",["SHARE"]],
] as const;
function Differential({stock,edit,change}:{stock:Record<string,number>; edit:Transmission; change:(n:Transmission)=>void}) {
  return <>
    {groups.map(([prefix,title,fields])=>{
      const keys = fields.map(field=>prefix+field).filter(k=>k in stock);
      if (!keys.length) return null;
      return <div key={prefix} className={styles.group}>
        {title && <strong>{title}</strong>}
        {keys.map(key=>{
          const name = key.slice(prefix.length);
          const label = ({POWER:"Power lock",COAST:"Coast lock",PRELOAD:"Preload",RAMP_TORQUE:"Ramp torque",
            MAX_TORQUE:"Max torque",SHARE:"Front share"} as Record<string,string>)[name];
          const scale = name==="POWER" || name==="COAST" ? 100 : 1;
          const percent = scale===100 || name==="SHARE";
          return <NumberField key={key} label={label} group={prefix.includes("DIFF") ? title : undefined}
            value={+((edit.diff?.[key] ?? stock[key])*scale).toFixed(3)} min={0} max={percent?100:5000}
            unit={percent?"%":"Nm"} set={n=>{
              const diff = {...edit.diff,[key]:n/scale};
              if (diff[key]===stock[key]) delete diff[key];
              change({...edit,diff:Object.keys(diff).length ? diff : undefined});
            }}/>;
        })}
      </div>;
    })}
  </>;
}

const shiftLabels: Record<ShiftKey,string> = {upMs:"Upshift time",downMs:"Downshift time",cutMs:"Torque cut",
  clutch:"Clutch capacity",blip:"Auto blip",upRpm:"Auto upshift",downRpm:"Auto downshift"};
export type TransmissionTab = "box"|"ratios"|"shift"|"drive";

export function GarageTransmission({sets,car,donors,engine,edit,disabled,tyres,sizes,preset,choosePreset,save,
  limits,compound,tyreSetup,mass,frontPercent,page,show,previousRatios,rememberRatios}:Props) {
  const [preview,browse] = useState<string>();
  const [clutchPreview,browseClutch] = useState<string>();
  const stock = sets?.[car]?.gearbox;
  if (!stock) return <p className={styles.panel}>{sets===undefined ? "Reading gearboxes…" : "Transmission data unavailable."}</p>;
  const current = preview==null ? edit ?? {source:car} : swapGearbox(preview || car,edit);
  const source = sets![current.source];
  const box = source?.gearbox;
  const motor = sets![engine?.source ?? car];
  const rpm = engine?.limiter ?? motor?.limiter;
  const ratios = current.ratios ?? box?.ratios ?? [];
  const final = (preview==null ? preset : undefined) ?? current.final ?? box?.final;
  const drive = sets![current.driveSource ?? car]?.gearbox;
  const axle = drive?.drive==="FWD" ? "F" : "R";
  const diameter = tyres?.[axle] && tyres[axle].diameter+(sizes[axle]?.diameter ?? 0);
  const speeds = diameter && final && rpm ? gearSpeeds(ratios,final,rpm,diameter) : [];
  const {source:installed,clutch,capacity,tuned,warning:clutchWarning}=clutchCheck(sets!,car,engine,current,clutchPreview);
  const clutchSource=installed===car ? "" : installed;
  const shifting = clutchWarning ? <span className={styles.shiftLabel} title={clutchWarning}>
    Shifting<span className={styles.badge} aria-hidden="true">!</span>
  </span> : "Shifting";
  const auto = (k:"upRpm"|"downRpm")=>{
    const donor = box?.[k]!=null;
    const value = donor ? box[k] : stock[k];
    if (value!=null && rpm) return shiftPoint(value,donor?source.limiter:sets![car].limiter,rpm);
  };
  function shift(k:ShiftKey) {
    const base = k==="clutch" ? clutch : k==="upRpm" || k==="downRpm" ? auto(k) : box?.[k];
    if (base==null) return null;
    const scale = k==="blip"?100:1;
    const unit = k==="clutch"?"Nm":k==="blip"?"%":k.endsWith("Rpm")?"rpm":"ms";
    const max = k==="clutch"?5000:k==="blip"?100:unit==="rpm"?rpm-1:1000;
    return <NumberField key={k} label={shiftLabels[k]} unit={unit} value={+((k==="clutch" ? capacity ?? base : current[k] ?? base)*scale).toFixed(3)}
      min={k==="cutMs" || k==="blip"?0:1} max={max} set={n=>save({...current,[k]:n/scale===base?undefined:n/scale})}/>;
  }
  const up = current.upRpm ?? auto("upRpm"), down = current.downRpm ?? auto("downRpm");
  const grip=typeof compound==="object" ? sets![compound.model]?.gearbox?.grip?.[compound.index] : stock.grip?.[compound ?? 0];
  const weight=mass ?? stock.mass;
  const input:GearingInput|undefined = box && drive && motor && diameter && weight && final ? {
    ratios,original:box.ratios,final,diameter,mass:weight,drive:drive.drive,grip,tyreSetup,limits,clutch:capacity,
    frontShare:frontPercent==null ? stock.frontShare : frontPercent/100,
    torque:tuned.torque,idle:motor.idle,limiter:rpm,up,down,upMs:current.upMs ?? box.upMs ?? 0,
    launch:box.launch,inertia:(motor.gearbox?.motorInertia ?? 0)+box.inertia,
  } : undefined;
  function changeRatios(next:number[]) {
    save({...current,ratios:next.every((v,j)=>v===box?.ratios[j])?undefined:next});
  }
  function toggleGearing() {
    if (previousRatios) return changeRatios(previousRatios);
    const tuned=input && tuneGearing(input);
    if (!tuned) {
      const id="garage-gearing";
      toasts.post({id,tone:"info",title:"Auto Tune Gearing",
        message:input ? "No clear gain. Current ratios kept." : "Engine, gearbox and tyre data required.",
        duration:BRIEF_TOAST_MS,onDismiss:()=>toasts.remove(id)});
      return;
    }
    toasts.remove("garage-gearing");
    rememberRatios(current.source,ratios,tuned.ratios);
    changeRatios(tuned.ratios);
  }
  return <div className={styles.panel}>
    <Seg choices={[["box","Gearbox"],["ratios","Gearing"],["shift",shifting],["drive","Drive"]]}
      value={page} onChoose={show} className={styles.tabs}/>
    <div className={styles.heading}>
      <strong>{layout(drive?.drive) ?? "Unavailable"} · {ratios.length} gears</strong>
      {(edit || preset) && <button disabled={disabled} onClick={()=>save(undefined,true)}>Reset transmission</button>}
    </div>
    <fieldset disabled={disabled}>
      {box && final && (page==="box" || page==="ratios") && <>
        <div className={styles.stats}>
          <span>Final drive<b>{final}</b></span>
          <span>Rev limit<b>{rpm ?? "—"} rpm</b></span>
        </div>
        {!!speeds.length && <>
          <Chart speeds={speeds} rpm={rpm}/>
          <p>RPM against km/h · Ideal speeds at the limiter, before slip and drag.{drive?.drive.startsWith("AWD") && " Rear tyre reference."}</p>
        </>}
      </>}
      {page==="box" && <>
        <div className={styles.group}>
          {box ? <>
            <div className={styles.row}><span>Gearbox</span><span>Stock</span><span>Selected</span></div>
            {([["Gears",stock.ratios.length,ratios.length],["Final drive",stock.final,final],
              ["Upshift",stock.upMs+" ms",(current.upMs ?? box.upMs)+" ms"],
              ["Downshift",stock.downMs+" ms",(current.downMs ?? box.downMs)+" ms"],
              ["Inertia",stock.inertia,box.inertia],["H-shifter",stock.shifter?"Yes":"No",box.shifter?"Yes":"No"]]).map(([label,a,b])=>
                <div key={label} className={styles.row}><span>{label}</span><span>{a}</span><b>{b}</b></div>)}
          </> : <p role="alert">Gearbox unavailable. Choose a different source.</p>}
        </div>
        <GarageSource label="Gearbox source" original="Original gearbox" mixed="" preview={browse} keepStats
          value={edit && edit.source!==car ? edit.source : ""} cars={donors.filter(c=>sets![c.id]?.gearbox)}
          choose={id=>save(swapGearbox(id || car,edit),true)}/>
        <p>Changing gearbox keeps the drive layout, differential and clutch.</p>
      </>}
      {box && page==="ratios" && <>
        <AutoTuneSwitch label="Auto Tune Gearing" tuneOpen={!!previousRatios} setTuneOpen={toggleGearing}
          hint="On sets the recommended gear ratios. Off restores your previous ratios."/>
        {previousRatios && <div className={styles.group}>
          <div className={styles.row}><span>Gear</span><span>Previous</span><span>Current</span></div>
          {ratios.map((ratio,i)=>ratio!==previousRatios[i] && <div key={i} className={styles.row}>
            <span>{i+1}</span><span>{previousRatios[i]}</span><b>{ratio}</b>
          </div>)}
        </div>}
        {choosePreset && <Seg choices={[[ "stock","Stock"],["short","Short"],["long","Long"]]}
          value={preset===3.73?"short":preset===2.93?"long":current.final==null?"stock":undefined} onChoose={choosePreset}/>}
        <NumberField label="Final drive ratio" value={final!} min={.5} max={10} step={.01}
          set={n=>save({...current,final:n===box.final?undefined:n},true)}/>
        {ratios.map((ratio,i)=><NumberField key={i} label={"Gear "+(i+1)+" ratio"} min={ratios[i+1]!=null ? ratios[i+1]+.00001 : .1}
          max={i ? ratios[i-1]-.00001 : 10} step={.001} value={ratio} unit={speeds[i]?Math.round(speeds[i])+" km/h":""}
          set={n=>changeRatios(ratios.map((r,j)=>j===i?n:r))}/>)}
        <p>Higher ratios give shorter gearing. Each successive ratio must be lower.</p>
      </>}
      {box && page==="shift" && <>
        {stock.clutch!=null && <GarageSource label="Clutch source" original={"Original clutch · "+stock.clutch+" Nm"}
          mixed="" value={clutchSource} preview={browseClutch} keepStats
          cars={donors.filter(c=>sets![c.id]?.clutch).map(c=>({...c,name:c.name+" · "+sets![c.id].clutch+" Nm"}))}
          choose={id=>save({...current,clutchSource:id || car,clutch:undefined})}/>}
        {shift("clutch")}
        {clutchSource && clutch==null && <p role="alert">Clutch unavailable. Choose another source.</p>}
        {clutchWarning && <p className={styles.warning} role="alert">{clutchWarning}</p>}
        {(["upMs","downMs","cutMs","blip","upRpm","downRpm"] as const).map(shift)}
        {(current.upRpm!=null || current.downRpm!=null) && <div className={styles.heading}>
          <button onClick={()=>save({...current,upRpm:undefined,downRpm:undefined})}>Reset shift points</button>
        </div>}
        {((up!=null && down!=null && up<=down) || (current.upRpm ?? 0)>=rpm || (current.downRpm ?? 0)>=rpm) && <p role="alert" className={styles.warning}>Set downshift below upshift and check the rev limit.</p>}
        <p>Automatic shift points follow the selected rev limit until manually adjusted. Boost and hybrid torque can still cause clutch slip.</p>
      </>}
      {page==="drive" && <>
        {drive?.drive.startsWith("AWD") && tyres?.F && tyres.R && tyres.F.diameter+(sizes.F?.diameter ?? 0)!==tyres.R.diameter+(sizes.R?.diameter ?? 0) &&
          <p role="alert">Different front and rear tyre diameters. Check rolling speeds with AWD.</p>}
        <Drive car={car} donors={donors} engine={engine} sets={sets!} edit={current} save={save}/>
      </>}
    </fieldset>
  </div>;
}
