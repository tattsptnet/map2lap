import {useState, type PointerEvent} from "react";
import {asHex, asHsv, fromHsv, inRange, rgb} from "../editor/scene/garagePaint";
import styles from "./GarageColour.module.css";

const paints = ["#F5F3EB","#B7BEC5","#687680","#343840","#101314","#653B26","#E7BD7A","#FFAA0A","#FC5B14",
  "#CA1325","#7E1024","#DE428D","#7135B9","#194DCC","#048CDC","#00AEA4","#06704F","#97BF22"];

function Hex({color, set}: {color: string; set: (hex: string) => void}) {
  const [draft, write] = useState<string>();
  function done() { write(undefined); }
  return <input aria-label="Hex colour" maxLength={7} spellCheck={false} value={draft ?? color}
    onChange={e => {
      const text = e.target.value.toUpperCase();
      write(text);
      if (/^#?[A-F0-9]{6}$/.test(text)) set("#"+text.replace("#",""));
    }} onBlur={done} onKeyDown={e => { if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }} />;
}

function NumberInput({label, value, max, set}: {label: string; value: number; max: number; set: (n: number) => void}) {
  const [draft, write] = useState<string>();
  return <input type="number" aria-label={label} min={0} max={max} value={draft ?? Math.round(value)}
    onChange={e => {
      write(e.target.value);
      if (e.target.value !== "") set(inRange(Math.round(e.target.valueAsNumber), 0, max));
    }} onBlur={() => write(undefined)} onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }} />;
}

export function GarageColour({color, set}: {color: string; set: (hex: string) => void}) {
  const [space, setSpace] = useState<"RGB" | "HSV">("RGB");
  // Hue isn't recoverable from a grey RGB triplet. Keep it while dragging through grey or black.
  const [position, move] = useState<[number,number,number]>();
  const [h,s,v] = position && fromHsv(...position) === color ? position : asHsv(color);
  function hsv(next: [number,number,number]) { move(next); set(fromHsv(...next)); }
  function aim(event: PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    hsv([h, inRange(100*(event.clientX-rect.left)/rect.width), inRange(100*(rect.bottom-event.clientY)/rect.height)]);
  }
  const channels = space === "RGB" ? rgb(color) : [h,s,v];
  return <>
    <div className={styles.square} style={{backgroundColor: `hsl(${h} 100% 50%)`}}
      onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId); aim(e); }}
      onPointerMove={e => { if (e.currentTarget.hasPointerCapture(e.pointerId)) aim(e); }}>
      <i style={{left: s+"%", top: (100-v)+"%", backgroundColor: color}}/>
    </div>
    <input className={styles.hue} type="range" min={0} max={360} step={1} value={Math.round(h)}
           aria-label="Hue" onChange={e => hsv([e.target.valueAsNumber,s,v])} />
    <div className={styles.fields}>
      <Hex color={color} set={set} />
      <button title="Switch between RGB and HSV" onClick={() => setSpace(space === "RGB" ? "HSV" : "RGB")}>{space}</button>
      {channels.map((value, i) => <NumberInput key={space+i} label={(space === "RGB" ? ["Red","Green","Blue"] :
        ["Hue degrees","Saturation","Brightness"])[i]} value={value} max={space === "RGB" ? 255 : i ? 100 : 360}
        set={n => {
          const values = channels.slice();
          values[i] = n;
          if (space === "RGB") set(asHex(values)); else hsv([values[0],values[1],values[2]]);
        }} />)}
    </div>
    <div className={styles.palette} role="group" aria-label="Colour palette">
      {paints.map(hex => <button key={hex} style={{background: hex}} aria-label={"Colour "+hex} title={hex}
        aria-pressed={color === hex} onClick={() => set(hex)} />)}
    </div>
  </>;
}
