import {GarageHardware, type HardwareProps} from "./GarageHardware";
import {bounds, fields, standard, type Stance, type Adjustment} from "../editor/scene/garageStance";
import {clearance, originalSize, type Axle, type Sizes} from "../editor/scene/garageSize";
import type {PaintRegion} from "../editor/scene/garagePaint";
import type {SuspensionAxle} from "../editor/scene/garage";
import {GarageRates, type RateProps} from "./GarageRates";
import styles from "./GarageSuspension.module.css";

const types: Record<string,string> = {DWB:"Double wishbone", STRUT:"Strut", AXLE:"Solid axle"};
const groups = [
  {name:"Geometry", rows:[
    ["TRACK", "Track width", "mm"],
    ["STATIC_CAMBER", "Static camber", "°"],
    ["TOE_OUT", "Toe link offset", "mm"],
    ["ROD_LENGTH", "Rod length", "mm"],
  ]},
  {name:"Springs & travel", rows:[
    ["SPRING_RATE", "Wheel rate", "N/mm"],
    ["ARB", "Anti-roll bar", ""],
    ["BUMP_STOP_RATE", "Bump stop rate", "N/mm"],
    ["PACKER_RANGE", "Packer range", "mm"],
  ]},
  {name:"Dampers", rows:[
    ["DAMP_BUMP", "Bump", ""],
    ["DAMP_REBOUND", "Rebound", ""],
    ["DAMP_FAST_BUMP", "Fast bump", ""],
    ["DAMP_FAST_REBOUND", "Fast rebound", ""],
  ]},
  {name:"Heave · central spring & damper", rows:[
    ["HEAVE_ROD_LENGTH", "Rod length", "mm"],
    ["HEAVE_SPRING_RATE", "Spring rate", "N/mm"],
    ["HEAVE_BUMP_STOP_RATE", "Bump stop rate", "N/mm"],
    ["HEAVE_PACKER_RANGE", "Packer range", "mm"],
    ["HEAVE_DAMP_BUMP", "Bump", ""],
    ["HEAVE_DAMP_REBOUND", "Rebound", ""],
    ["HEAVE_DAMP_FAST_BUMP", "Fast bump", ""],
    ["HEAVE_DAMP_FAST_REBOUND", "Fast rebound", ""],
  ]},
] as const;

function value(axle:SuspensionAxle, key:string, unit:string) {
  const raw = axle.values[key];
  if (raw == null) return <td>—</td>;
  const number = unit === "mm" ? raw*1000 : unit === "N/mm" ? raw/1000 : raw;
  const control = axle.setup[key];
  const hint = control && "AC setup"+(control === "both" ? "" : " · "+control+" only");
  return <td>{control && <i className={styles.dot} role="img" aria-label={hint} title={hint}/>}
    {+number.toFixed(5)}</td>;
}

type Data = {front:SuspensionAxle; rear:SuspensionAxle};
type Setup = {data:Data; stance:Stance; sizes:Sizes; regions:PaintRegion[]; disabled:boolean; set:(next:Stance)=>void};
const labels = {height:"Ride height",camber:"Camber",toe:"Toe"};
const steps = {height:1,camber:.1,toe:.05};

function adjustment(value:number, key:keyof Adjustment) {
  return (value > 0 ? "+" : "")+value+(key === "height" ? " mm" : "°");
}

function Controls({data, stance, sizes, regions, disabled, set}:Setup) {
  function change(axle:Axle, value:Adjustment) {
    const next = {...stance};
    if (fields.some(k => value[k])) next[axle] = value;
    else delete next[axle];
    set(next);
  }
  return <fieldset className={styles.controls} disabled={disabled}>
    {(["F","R"] as const).map(axle => {
      const title = axle === "F" ? "Front axle" : "Rear axle";
      const spec = axle === "F" ? data.front : data.rear;
      const edit = stance[axle] ?? standard;
      const gaps = ["L","R"].map(side => {
        const size = regions.find(r => r.corner === side+axle && r.size)?.size;
        return size && clearance(size,sizes[axle] ?? originalSize,edit);
      });
      const gap = Math.min(...gaps.map(n => n ?? Infinity));
      return <section className={styles.axle} key={axle} role="group" aria-label={title}>
        <div className={styles.heading}>
          <b>{title}</b>
          {stance[axle] && <button onClick={() => change(axle,standard)}>Reset</button>}
        </div>
        {fields.map(k => spec.controls.includes(k) && <label key={k}>
          {labels[k]}<output>{adjustment(edit[k],k)}</output>
          <input type="range" min={-bounds[k]} max={bounds[k]} step={steps[k]} value={edit[k]}
            aria-label={labels[k]} aria-valuetext={adjustment(edit[k],k)}
            onChange={event => change(axle,{...edit,[k]:event.target.valueAsNumber})}/>
        </label>)}
        {spec.type === "AXLE" && <p>Solid axle · fixed alignment</p>}
        <p className={styles.fit} data-level={gap < 0 ? "warning" : gap < 10 ? "tight" : undefined}>
          {gap < 0 ? "Possible tyre overlap · ≈ "+Math.ceil(-gap)+" mm" :
            gaps.includes(undefined) ? "Arch clearance unknown" : "Arch clearance · ≈ "+Math.round(gap)+" mm"}
        </p>
      </section>;
    })}
    <p>Changes from stock, per wheel. Negative camber tilts the top inward. Positive toe points the front edge outward.</p>
    <p>Static preview. Steering and suspension travel can change clearance. AC may limit adjustments in the car setup.</p>
  </fieldset>;
}

const tabs = {stance:"Stance",kit:"Suspension Kit",setup:"Setup",colour:"Colour"};
export type SuspensionTab = keyof typeof tabs;

export function GarageSuspension(props:Setup & RateProps & HardwareProps & {
  tab:SuspensionTab; show:(value:SuspensionTab)=>void;
}) {
  const {front,rear} = props.data;
  const canPaint = props.hardware.options.length > 0;
  const tab = props.tab === "colour" && !canPaint ? "stance" : props.tab;
  return <section className={styles.panel}>
    <div className={styles.tabs} role="group" aria-label="Suspension views">
      {(Object.keys(tabs) as SuspensionTab[]).filter(t=>t!=="colour" || canPaint).map(t=>
        <button key={t} aria-pressed={tab === t} onClick={()=>props.show(t)}>{tabs[t]}</button>)}
    </div>
    <div className={styles.content} key={tab}>
      {tab === "colour" ? <GarageHardware {...props}/> : tab !== "stance" ?
        <GarageRates view={tab} {...props}/> : <>
      <Controls {...props}/>
      <details className={styles.stock}>
      <summary>Stock values</summary>
      <p className={styles.legend}><i className={styles.dot}/>Adjustable in the AC setup</p>
      <table className={styles.specs} aria-label="Stock suspension">
        <thead><tr><th scope="col">Axle</th><th scope="col">Front</th><th scope="col">Rear</th></tr></thead>
        <tbody><tr className={styles.type}><th scope="row">Layout</th>
          {[front,rear].map((axle,i) => <td key={i}>{types[axle.type] ?? (axle.type || "—")}</td>)}
        </tr></tbody>
        {groups.map(({name,rows}) => {
          const present = rows.filter(([key]) => key in front.values || key in rear.values);
          return present.length > 0 && <tbody key={name}>
            <tr><th scope="rowgroup" colSpan={3}>{name}</th></tr>
            {present.map(([key,label,unit]) => <tr key={key}>
              <th scope="row">{label} {unit && <span>{unit}</span>}</th>
              {value(front,key,unit)}{value(rear,key,unit)}
            </tr>)}
          </tbody>;
        })}
      </table>
      <p>Original car data. Rod length affects ride height. Toe link offset is a length in the steering geometry.</p>
      <p>Anti-roll bar rates are in N/m. Damping coefficients are in N·s/m.</p>
      </details>
      </>}
    </div>
  </section>;
}
