import {OptionSwitch} from "./OptionSwitch";
import {aidRanges, type AidSettings, curve, motorControls, pedalCurve, sample, type Controls, type EngineEdit, type Motor} from "./engineCurves";
import type {Retrofit} from "../editor/scene/garage";
import {Seg} from "./Seg";
import styles from "./GarageControls.module.css";

type Props = {
  sets:Record<string,Motor>; car:string; motor?:Motor; engine:EngineEdit;
  retrofit?:Retrofit|null;
  edit?:Controls; change:(value:Controls)=>void; count:number; warning?:string|null; disabled:boolean;
};

function AidSetup({kind,aid,settings,save}:{kind:"tc"|"abs"; aid:NonNullable<Motor["tc"]>;
  settings?:AidSettings; save:(settings?:AidSettings)=>void}) {
  const name = kind.toUpperCase();
  const fixed = settings?.slip!=null;
  const slip = +((settings?.slip ?? aid.slip)*100).toFixed(2);
  const ranges = aidRanges[kind];
  function update(key:keyof AidSettings,value?:number) {
    const next = {...settings,[key]:value};
    if (value==null || (value===aid[key] && !(key==="slip" && aid.levels))) delete next[key];
    save(Object.keys(next).length ? next : undefined);
  }
  return <>
    {aid.levels && <>
      <div className={styles.row}>
        Fixed slip
        <OptionSwitch label={name+" fixed slip"} checked={fixed} onToggle={()=>update("slip",fixed?undefined:aid.slip)}/>
      </div>
      <small>{fixed ? "One threshold replaces all AC levels." : "Adjustable levels in AC."}</small>
    </>}
    {(!aid.levels || fixed) && <label>Slip limit<output>{slip}%</output>
      <input type="range" min={ranges.slip[0]*100} max={ranges.slip[1]*100} step=".01"
        value={slip} aria-label={name+" slip limit"} onChange={e=>update("slip",+(e.target.valueAsNumber/100).toFixed(4))}/>
    </label>}
    {kind==="tc" && <label>Active from<output>{settings?.minimum ?? aid.minimum} km/h</output>
      <input type="range" min={aidRanges.tc.minimum[0]} max={aidRanges.tc.minimum[1]} value={settings?.minimum ?? aid.minimum ?? 0}
        aria-label="TC minimum speed" onChange={e=>update("minimum",e.target.valueAsNumber)}/>
    </label>}
    <label>Frequency<output>{settings?.hz ?? aid.hz} Hz</output>
      <input type="range" min={ranges.hz[0]} max={ranges.hz[1]} value={settings?.hz ?? aid.hz}
        aria-label={name+" frequency"} onChange={e=>update("hz",e.target.valueAsNumber)}/>
    </label>
    {settings && <div className={styles.heading}><button onClick={()=>save()}>Reset {name} setup</button></div>}
  </>;
}

const aidNames = {tc:"Traction control",abs:"ABS"};
function selectAid({edit,change}:Props,kind:"tc"|"abs",source?:string|true) {
  const setup = kind==="tc" ? "tcSetup" : "absSetup";
  const off = kind==="tc" ? "tcOff" : "absOff";
  change({...edit,[kind]:source,[off]:undefined,[setup]:source===edit?.[kind] ? edit?.[setup] : undefined});
}

function Aid(props:Props & {kind:"tc"|"abs"}) {
  const {kind,car,sets,edit,change,engine,retrofit} = props;
  const label = aidNames[kind];
  const off = kind==="tc" ? "tcOff" : "absOff";
  const setup = kind==="tc" ? "tcSetup" : "absSetup";
  const id = edit?.[kind];
  const aid = id===true ? retrofit?.[kind] : sets[id ?? car]?.[kind];
  const donor = engine.source!==car && !!sets[engine.source]?.[kind];
  // Retain independently selected sources in older builds until the user changes mode.
  const independent = typeof id==="string" && id!==engine.source;
  const mode = edit?.[off] ? "off" : id===true || independent ? "on" : id ? "donor" : aid ? "original" : "off";
  return <div className={styles.aid}>
    <div className={styles.row}>
      <strong title={label}>{kind.toUpperCase()}</strong>
      <select aria-label={label+" source"} value={mode} onChange={e=>{
        const choice = e.target.value;
        if (choice==="off") change({...edit,[off]:true});
        else if (choice==="on") selectAid(props,kind,independent ? id : true);
        else selectAid(props,kind,choice==="donor" ? engine.source : undefined);
      }}>
        <option value="off">Off</option>
        <option disabled={!retrofit && !independent} value="on">On</option>
        <option disabled={!sets[car][kind]} value="original">Original</option>
        <option disabled={!donor} value="donor">Donor</option>
      </select>
    </div>
    {mode!=="off" && <details className={styles.setup}>
      <summary>{kind.toUpperCase()} setup</summary>
      {aid ? <AidSetup kind={kind} aid={aid} settings={edit?.[setup]} save={value=>change({...edit,[setup]:value})}/>
        : <small role="alert">Donor unavailable</small>}
    </details>}
  </div>;
}

function Pedal({motor,edit,change}:Pick<Props,"motor"|"edit"|"change">) {
  const midpoint = edit?.pedal;
  const points = midpoint!=null ? pedalCurve(midpoint) : motor?.pedal;
  const half = points && sample(points,50);
  return <div className={styles.group}>
    <strong>Pedal response</strong>
    <Seg choices={[[ "source","Source"],["soft","Gentle"],["linear","Linear"]]}
      value={midpoint==null?"source":midpoint===25?"soft":midpoint===50?"linear":undefined}
      onChoose={mode=>change({...edit,pedal:mode==="source"?undefined:mode==="soft"?25:50})}/>
    {points && <svg viewBox="0 0 300 94" role="img" aria-label="Pedal input and throttle output">
      <path d="M22 8V82H278 M150 8V82 M22 45H278" stroke="var(--line)" fill="none"/>
      <path d="M22 82L278 8" stroke="var(--muted)" strokeDasharray="4 4"/>
      <polyline points={points.map(([x,y])=>(22+x*2.56)+","+(82-y*.74)).join(" ")} fill="none" stroke="var(--accent)" strokeWidth="2.5"/>
      {half!=null && <circle cx="150" cy={82-half*.74} r="4" fill="var(--accent)"/>}
    </svg>}
    <label>Throttle at half pedal <output>{half==null ? "—" : Math.round(half)+"%"}</output>
      <input type="range" min="10" max="90" value={Math.round(half ?? 50)} aria-label="Throttle at half pedal"
        onChange={e=>change({...edit,pedal:e.target.valueAsNumber})}/>
    </label>
    <small>Custom curves keep full throttle at 100%. Source restores the engine’s original maps.</small>
  </div>;
}

export function GarageControls(props:Props) {
  const {motor,engine,edit,change,count,warning,disabled} = props;
  const torque = motor && Math.max(...curve(motor,engine).torque.map(p=>p[1]));
  return <fieldset className={styles.controls} disabled={disabled}>
    <div className={styles.heading}>
      <strong>Driver aids</strong>
      {edit && <button onClick={()=>change({})}>Reset controls</button>}
    </div>
    {engine.source!==props.car && motor &&
      ((motor.tc && (edit?.tcOff || edit?.tc!==engine.source)) || (motor.abs && (edit?.absOff || edit?.abs!==engine.source))) &&
      <div className={styles.heading}>
        <button onClick={()=>change(motorControls(edit,engine.source,motor,undefined,true))}>Fit engine donor aids</button>
        <small>{[motor.tc && "TC",motor.abs && "ABS"].filter(Boolean).join(" + ")}</small>
      </div>}
    <Aid {...props} kind="tc"/>
    <Aid {...props} kind="abs"/>
    <Pedal {...props}/>
    {!!count && <div className={styles.group}>
      <div className={styles.heading}>
        <strong>Torque by gear</strong>
        {edit?.gears && <button onClick={()=>change({...edit,gears:undefined})}>Reset limits</button>}
      </div>
      <small>{warning ?? "Below 100% requires CSP extended physics. Each percentage scales the tuned base map before boost or hybrid assistance."}</small>
      {edit?.gears && edit.gears.length!==count && <small role="alert">Gear count changed. Reset limits.</small>}
      {Array.from({length:count},(_,i)=>{
        const value = edit?.gears?.[i] ?? 100;
        return <label key={i}>Gear {i+1}
          <output>{torque!=null && Math.round(torque*value/100)+" Nm · "}{value}%</output>
          <input type="range" min="1" max="100" disabled={!!warning} value={value} aria-label={"Gear "+(i+1)+" torque"}
            aria-valuetext={value+"%"} onChange={e=>{
              const gears = Array.from({length:count},(_,j)=>i===j ? e.target.valueAsNumber : edit?.gears?.[j] ?? 100);
              change({...edit,gears:gears.every(n=>n===100)?undefined:gears});
            }}/>
        </label>;
      })}
    </div>}
  </fieldset>;
}
