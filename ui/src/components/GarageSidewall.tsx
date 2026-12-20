import {useId} from "react";
import {sidewallStyles, symbols, type Cap, type Artwork, type Sidewall} from "../editor/scene/garagePaint";
import {GarageColour} from "./GarageColour";
import {GarageDecals} from "./GarageDecals";
import styles from "./GarageSidewall.module.css";

type Style = Sidewall["style"];
const white = "#F5F2E6";
const defaults: Record<Style, Pick<Sidewall, "width" | "stripe" | "ink">> = {
  whitewall: {width: 72, stripe: white, ink: "#191C1E"},
  pinstripe: {width: 6, stripe: white, ink: white},
  twin: {width: 8, stripe: white, ink: white},
  letters: {width: 10, stripe: white, ink: white},
  race: {width: 17, stripe: "#FFCE21", ink: "#FFCE21"},
};
const glyphs = {
  none: "M3 11H21V13H3Z",
  star: "M12 1L15 8L23 9L17 14L19 22L12 18L5 22L7 14L1 9L9 8Z",
  bolt: "M12 1H21L14 10H20L4 23L9 14H3Z",
  flag: "M2 2H4V23H2Z M4 2H10V7H4Z M16 2H22V7H16Z M10 7H16V12H10Z M4 12H10V17H4Z M16 12H22V17H16Z",
  diamond: "M12 1L22 12L12 23L2 12Z",
  heart: "M12 22L3 13C-4 5 6 -2 12 6C18 -2 28 5 21 13Z",
};

function Sample({style}: {style?: Style}) {
  const stripe = style && defaults[style].stripe;
  const marked = style === "race" || style === "letters";
  return <svg viewBox="0 0 56 56" aria-hidden="true">
    <circle cx="28" cy="28" r="26" fill="#121619" stroke="#52595C"/>
    <circle cx="28" cy="28" r="14" fill="#383F43" stroke="#757D80"/>
    {style && style !== "letters" && <circle cx="28" cy="28" r="20" fill="none" stroke={stripe}
      strokeWidth={defaults[style].width/10+.6} strokeDasharray={marked ? "26 36.83" : undefined}
      strokeDashoffset={marked ? 13 : 0}/>}
    {style === "twin" && <circle cx="28" cy="28" r="23" fill="none" stroke={stripe}/>}
    {marked && [0,180].map(angle => <g key={angle} transform={`rotate(${angle} 28 28)`}>
      {[-30,-20,-10,0,10,20,30].map(a => <rect key={a} transform={`rotate(${a} 28 28)`}
        x="26.8" y="5" width="2.4" height="6" fill={stripe}/>)}
    </g>)}
  </svg>;
}

function Swatch({label, color, set, disabled}: {
  label: string; color: string; set: (hex: string) => void; disabled?: boolean;
}) {
  const id = useId();
  return <>
    <button className={styles.swatch} style={{backgroundColor: color}} disabled={disabled}
      aria-label={label} aria-haspopup="dialog" popoverTarget={id}/>
    <div id={id} role="dialog" aria-label={label} popover="auto" className={styles.picker}>
      <div className={styles.line}>
        <strong>{label}</strong>
        <button popoverTarget={id} popoverTargetAction="hide">Done</button>
      </div>
      <GarageColour color={color} set={set}/>
    </div>
  </>;
}

type ArtworkProps = {current:Artwork; name:string; disabled?:boolean; update:(patch:Partial<Artwork>)=>void};

export function LetteringControls({current, name, disabled, update}:ArtworkProps) {
  return <>
    <div className={styles.line}>Lettering
      <Swatch label="Lettering colour" disabled={disabled} color={current.ink} set={ink => update({ink})}/>
    </div>
    <input className={styles.text} aria-label={name+" text"} placeholder="Your text" maxLength={32}
      value={current.text} onChange={e => update({text:e.target.value})}/>
    {current.text.trim() && <div className={styles.stripe}>
      <label>Letter height<output>{current.letterHeight ?? 100}%</output>
        <input type="range" min="50" max="150" value={current.letterHeight ?? 100} aria-label="Letter height"
          onChange={e => update({letterHeight:e.target.valueAsNumber})}/></label>
      <label>Letter spacing<output>{current.letterSpacing ?? 0}%</output>
        <input type="range" min="-10" max="50" value={current.letterSpacing ?? 0} aria-label="Letter spacing"
          onChange={e => update({letterSpacing:e.target.valueAsNumber})}/></label>
    </div>}
  </>;
}

export function SymbolControls({current,name,update}:ArtworkProps) {
  const fullColour = current.symbol === "upload" || current.symbol.startsWith("flag-");
  function choose({symbol, image}: Pick<Sidewall, "symbol" | "image">) {
    update({symbol, image, symbolInk: undefined});
  }
  return <>
    <div className={styles.options} role="group" aria-label={name+" symbol"}>
      {(Object.keys(symbols) as (keyof typeof symbols)[]).map(key =>
        <button key={key} aria-label={symbols[key]} title={symbols[key]} aria-pressed={current.symbol === key}
          onClick={() => choose({symbol:key})}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d={glyphs[key]}/></svg>
        </button>)}
    </div>
    <GarageDecals current={current} select={choose}/>
    {current.symbol !== "none" && <div className={styles.stripe}>
      <div className={styles.line}>Symbol colour
        {current.symbolInk && <Swatch label="Symbol colour" color={current.symbolInk}
          set={symbolInk => update({symbolInk})}/>}
      </div>
      <div className={styles.options} role="group" aria-label="Symbol colour mode">
        <button aria-pressed={!current.symbolInk} onClick={() => update({symbolInk:undefined})}>
          {fullColour ? "Original" : name==="Sidewall" ? "Match text" : "Default"}
        </button>
        <button aria-pressed={!!current.symbolInk} onClick={() => update({symbolInk:current.symbolInk ?? current.ink})}>Custom</button>
      </div>
    </div>}
  </>;
}

export function GarageSidewall({design, title, mixed, set}: {
  design?: Sidewall; title: string; mixed: boolean; set: (value?: Sidewall) => void;
}) {
  const current: Sidewall = design ?? {style:"letters", ...defaults.letters, text:"", symbol:"none", repeat:1};
  function update(change: Partial<Sidewall>) {
    const next = {...current, ...change};
    set(next.style === "letters" && !next.text && next.symbol === "none" ? undefined : next);
  }
  function preset(style: Style) {
    const lettering = style === "race" || style === "letters";
    set({...current, style, ...defaults[style], text: design?.text || (lettering && current.symbol === "none" ? "MAP2LAP" : ""),
      repeat: design?.repeat ?? (lettering ? 2 : 1)});
  }
  return <div className={styles.panel}>
    <strong>{title}</strong>
    {mixed && <p>Different sidewalls. Changes apply to all selected tyres.</p>}
    <div className={styles.samples} role="group" aria-label="Sidewall design">
      <button aria-pressed={!design && !mixed} onClick={() => set()}><Sample/>None</button>
      {(Object.keys(sidewallStyles) as Style[]).map(style =>
        <button key={style} aria-pressed={!mixed && design?.style === style} onClick={() => preset(style)}>
          <Sample style={style}/>{sidewallStyles[style]}
        </button>)}
    </div>
    {design && design.style !== "letters" && <div className={styles.stripe}>
        <div className={styles.line}>Stripe colour
          <Swatch label="Stripe colour" color={design.stripe} set={stripe => update({stripe})}/>
        </div>
        <label>Width<output>{design.width}%</output>
          <input type="range" min="1" max={design.style === "twin" ? 28 : 80} value={design.width}
            aria-label="Stripe width" onChange={e => update({width:e.target.valueAsNumber})}/></label>
      </div>}
    <LetteringControls current={current} name="Sidewall" disabled={!design} update={update}/>
    <SymbolControls current={current} name="Sidewall" update={update}/>
    {current.symbol !== "none" && <div className={styles.stripe}>
      <label>Size<output>{current.symbolSize ?? 100}%</output>
        <input type="range" min="50" max="150" value={current.symbolSize ?? 100} aria-label="Symbol size"
          onChange={e => update({symbolSize:e.target.valueAsNumber})}/></label>
      <label>Rotation<output>{current.rotation ?? 0}°</output>
        <input type="range" min="-180" max="180" value={current.rotation ?? 0} aria-label="Symbol rotation"
          onChange={e => update({rotation:e.target.valueAsNumber})}/></label>
      {current.text.trim() && <>
        <b>Position relative to text</b>
        <div className={styles.options} role="group" aria-label="Symbol position">
          {(["before","between","after"] as const).map(position => <button key={position}
            aria-pressed={(current.position ?? "between") === position} onClick={() => update({position})}>
            {position[0].toUpperCase()+position.slice(1)}
          </button>)}
        </div>
      </>}
    </div>}
    <label className={styles.line}>Repeat around tyre
      <select disabled={!design} value={current.repeat} onChange={e => update({repeat:Number(e.target.value)})}>
        {[1,2,3,4].map(n => <option key={n} value={n}>{n}×</option>)}
      </select>
    </label>
    <p>Repeats start at the top. Leave the text empty to print symbols alone.</p>
  </div>;
}

export function GarageCap({design, mixed, set}: {design?: Cap; mixed: boolean; set: (cap?: Partial<Cap>) => void}) {
  const cap: Cap = design ?? {color:"#929E9D", symbol:"none", diameter:0};
  return <div className={styles.panel}>
    <strong>Centre cap</strong>
    {mixed && <p>Different caps. Changes apply to the selected wheels.</p>}
    <div className={styles.options}>
      <button aria-pressed={!design && !mixed} onClick={() => set()}>Original cap</button>
      <button aria-pressed={!!design && cap.symbol === "none" && !mixed}
        onClick={() => set({symbol:"none", image:undefined, symbolInk:undefined})}>Plain cap</button>
    </div>
    <GarageDecals current={cap} select={({symbol, image}) => set({symbol, image, symbolInk:undefined})}/>
    {!design ? <p>Choose a brand, a symbol or your own artwork. The cap centres on the hub, even on an unmarked rim.</p> : <>
      <div className={styles.line}>Cap colour
        <Swatch label="Cap colour" color={cap.color} set={color => set({color, matchRim:false})}/>
      </div>
      <div className={styles.options}>
        <button aria-pressed={!!cap.matchRim} onClick={() => set({matchRim:true})}>Match rim</button>
      </div>
      {cap.symbol !== "none" && <>
        <div className={styles.line}>Emblem colour
          <Swatch label="Emblem colour" color={cap.symbolInk ?? "#FFFFFF"} set={symbolInk => set({symbolInk})}/>
        </div>
        {cap.symbolInk && <div className={styles.options}>
          <button onClick={() => set({symbolInk:undefined})}>Restore emblem colours</button>
        </div>}
      </>}
      <div className={styles.stripe}>
        <label>Diameter<output>{cap.diameter ? cap.diameter+" mm" : "Auto"}</output>
          <input type="range" min="20" max="120" value={cap.diameter || 64} aria-label="Cap diameter"
            onChange={event => set({diameter:event.target.valueAsNumber})}/></label>
        <div className={styles.options}>
          <button aria-pressed={!cap.diameter} onClick={() => set({diameter:0})}>Auto fit</button>
        </div>
      </div>
    </>}
  </div>;
}
