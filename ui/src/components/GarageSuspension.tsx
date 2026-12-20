import {bounds, fields, standard, type Stance, type Adjustment, type AxleEdit} from "../editor/scene/garageStance";
import {clearance, originalSize, type Axle, type Sizes} from "../editor/scene/garageSize";
import type {PaintRegion} from "../editor/scene/garagePaint";
import type {SuspensionAxle} from "../editor/scene/garage";
import {GarageRates, type RateProps, type Sets} from "./GarageRates";
import {useSuspensionHint} from "./SuspensionHint";
import styles from "./GarageSuspension.module.css";

type Data = {front:SuspensionAxle; rear:SuspensionAxle};
type Setup = {angles:Stance; stock:Stance; preview:Stance; sets?:Sets|null; data:Data; stance:Stance; sizes:Sizes; regions:PaintRegion[]; disabled:boolean; set:(next:Stance)=>void};
const labels = {height:"Ride height",camber:"Camber",toe:"Toe"};
const steps = {height:1,camber:.1,toe:.05};

function adjustment(value:number, key:keyof Adjustment) {
  return (value > 0 ? "+" : "")+value+(key === "height" ? " mm" : "°");
}

const descriptions = {
  height:"Height change from stock at this axle. Lowering reduces ground clearance and leaves less room above the tyres.",
  camber:"Estimated tilt per wheel at rest. Negative values tilt the top inward, positive values tilt it outward.",
  toe:"Estimated angle per wheel at rest. Positive values turn each wheel’s front edge outward. Negative values turn it inward.",
};

function StanceSlider({field, value, fallback, set}:{field:keyof Adjustment; value?:number; fallback?:number; set:(v:number)=>void}) {
  const hint = useSuspensionHint(labels[field],descriptions[field]);
  const text = value==null ? "—" : adjustment(Number(value.toFixed(2)),field);
  return <label>
    {hint.term}<output>{text}</output>
    <input {...hint.focus} type="range" min={-bounds[field]} max={bounds[field]} step={steps[field]} value={value ?? fallback ?? 0}
      disabled={value==null && fallback==null}
      aria-label={labels[field]} aria-valuetext={text} onChange={event=>set(event.target.valueAsNumber)}/>
  </label>;
}

function Controls({data, angles, stock, preview, stance, sizes, regions, disabled, set}:Setup) {
  function change(axle:Axle, value:AxleEdit) {
    const next = {...stance};
    if (value.target || fields.some(k => value[k])) next[axle] = value;
    else delete next[axle];
    set(next);
  }
  return <fieldset className={styles.controls} disabled={disabled}>
    {(["F","R"] as const).map(axle => {
      const title = axle === "F" ? "Front axle" : "Rear axle";
      const spec = axle === "F" ? data.front : data.rear;
      const edit:AxleEdit = stance[axle] ?? standard;
      const original=stock[axle];
      const gaps = ["L","R"].map(side => {
        const size = regions.find(r => r.corner === side+axle && r.size)?.size;
        return size && clearance(size,sizes[axle] ?? originalSize,preview[axle] ?? standard);
      });
      const gap = Math.min(...gaps.map(n => n ?? Infinity));
      return <section className={styles.axle} key={axle} role="group" aria-label={title}>
        <div className={styles.heading}>
          <b>{title}</b>
          {original && spec.controls.includes("camber") && spec.controls.includes("toe") &&
            <button onClick={()=>change(axle,{...edit,target:{camber:original.camber,toe:original.toe}})}>Align to stock</button>}
          {stance[axle] && <button onClick={() => change(axle,standard)}>Reset</button>}
        </div>
        {fields.map(k => spec.controls.includes(k) && <StanceSlider key={k} field={k}
          value={k==="height" ? edit.height : angles[axle]?.[k]}
          fallback={k!=="height" && original ? edit.target?.[k] ?? original[k] : undefined}
          set={value=>change(axle,k==="height" ? {...edit,height:value} :
            {...edit,target:{...edit.target,[k]:value}})}/>)}
        {original && !angles[axle] && <p role="alert">Alignment unavailable. Reduce ride height or offset, or reset this axle.</p>}
        {spec.type === "AXLE" && <p>Solid axle · fixed alignment</p>}
        <p className={styles.fit} data-level={gap < 0 ? "warning" : gap < 10 ? "tight" : undefined}>
          {gap < 0 ? "Possible tyre overlap · ≈ "+Math.ceil(-gap)+" mm" :
            gaps.includes(undefined) ? "Arch clearance unknown" : "Arch clearance · ≈ "+Math.round(gap)+" mm"}
        </p>
      </section>;
    })}
  </fieldset>;
}

const tabs = {stance:"Stance",setup:"Setup"};
export type SuspensionTab = keyof typeof tabs;

export function GarageSuspension(props:Setup & RateProps & {
  tab:SuspensionTab; show:(value:SuspensionTab)=>void;
}) {
  const {tab} = props;
  return <section className={styles.panel}>
    <div className={styles.tabs} role="group" aria-label="Suspension views">
      {(Object.keys(tabs) as SuspensionTab[]).map(t=>
        <button key={t} aria-pressed={tab === t} onClick={()=>props.show(t)}>{tabs[t]}</button>)}
    </div>
    <div className={styles.content} key={tab}>
      <GarageRates view={tab} {...props} stance={props.preview}/>
      {tab === "stance" && <Controls {...props}/>}
    </div>
  </section>;
}
