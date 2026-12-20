import {clearance, sizeRange, originalSize, tyreLabel, type Axle, type Dimensions, type SizeChange, type Sizes} from "../editor/scene/garageSize";
import type {Compound} from "../editor/scene/garage";
import type {Corner, PaintRegion} from "../editor/scene/garagePaint";
import styles from "./GarageSize.module.css";

const axes = {F:"Front", R:"Rear"};
const controls = {rim:"Rim diameter", width:"Tyre width", diameter:"Outer diameter", offset:"Offset change"};

function Fit({seats, edit}: {seats: Dimensions[]; edit: SizeChange}) {
  const gaps = seats.map(s => clearance(s,edit));
  if (gaps.length < 2 || gaps.some(g => g == null)) return <span className={styles.fit}>Clearance unknown</span>;
  const gap = Math.min(...gaps as number[]);
  // One centimetre is a caution band for coarse body meshes and tyre shoulders.
  const level = gap < 0 ? "overlap" : gap < 10 ? "tight" : "clear";
  return <span className={styles.fit} data-fit={level}>
    {gap < 0 ? "Possible clipping" : gap < 10 ? "Tight fit" : "Static clearance"} · ≈ {Math.round(Math.abs(gap))} mm
  </span>;
}

function widthNote(width: number, reference: number, limit: number) {
  if (!limit) return "Width leaves the load response unchanged";
  if (width===reference) return "Original compound width";
  const ratio = Math.log(width / reference);
  if (Math.abs(ratio) <= limit) return "Estimated load response";
  return "Estimated load response capped at "+Math.round(reference*Math.exp(Math.sign(ratio)*limit))+" mm";
}

export function GarageSize({regions, sizes, set, focus, nominal, widthLimits, donorWidths}: {
  nominal?: Compound["sizes"];
  widthLimits?: Compound["widthLimits"];
  donorWidths?: Record<Axle,number>;
  regions: PaintRegion[]; sizes: Sizes; set: (axle: Axle, edit?: SizeChange) => void; focus: (axle: Axle) => void;
}) {
  const wheels = new Map<Corner,Dimensions>();
  for (const {corner,size} of regions) if (corner && size) wheels.set(corner,{...size,...nominal?.[corner[1] as Axle]});
  return <div className={styles.sizing}>
    {(Object.keys(axes) as Axle[]).map(axle => {
      const seats = [...wheels].filter(([corner]) => corner[1] === axle).map(([,s]) => s);
      const size = seats[0], edit = sizes[axle] ?? originalSize;
      const title = axes[axle]+" axle";
      return <div className={styles.axle} key={axle} role="group" aria-label={title}>
        <div className={styles.header}>
          <b>{title}</b>
          {sizes[axle] && <button onClick={() => set(axle)}>Reset</button>}
          {size && <button onClick={() => focus(axle)} aria-label={"View "+axes[axle].toLowerCase()+" wheel"}>View</button>}
        </div>
        {seats.length < 2 ? <span className={styles.fit}>No matching pair of separate rims and tyres.</span> : <>
          <div className={styles.readout}>
            <strong>{tyreLabel(size,edit)}</strong>
            <Fit seats={seats} edit={edit}/>
          </div>
          {(Object.keys(controls) as (keyof SizeChange)[]).map(key => {
            if (key === "offset" && size.track == null && !edit.offset) return null;
            const value = (key === "offset" ? 0 : size[key])+edit[key];
            const unit = key === "rim" ? "″" : " mm";
            return <label className={styles.control} key={key}>
              {controls[key]}<output>{key === "offset" && value > 0 ? "+" : ""}{Math.round(value*10)/10}{unit}</output>
              <input aria-label={controls[key]} aria-valuetext={value+unit} type="range" {...sizeRange(key,seats,edit)}
                value={edit[key]} onChange={e => set(axle,{...edit,[key]:e.target.valueAsNumber})}/>
            </label>;
          })}
          {size.track != null && <span className={styles.help}>Track width {Math.round((size.track - 2*edit.offset)*1000)/1000} mm</span>}
          {(!!edit.width || donorWidths?.[axle]!=null && donorWidths[axle]!==size.width) && widthLimits &&
            <span className={styles.help}>{widthNote(size.width+edit.width, donorWidths?.[axle] ?? size.width, widthLimits[axle])}</span>}
        </>}
      </div>;
    })}
    {!!wheels.size && <p className={styles.help}>Rims follow tyre width. A larger rim lowers the sidewall at the same outer diameter.
      Positive offset narrows the track. The hub stays fixed. For supported compounds, width changes how grip responds to wheel load.
      Clearance estimates exclude steering and suspension travel.</p>}
  </div>;
}
