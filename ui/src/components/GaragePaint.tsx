import {useCallback, useMemo, useState, type PointerEvent} from "react";
import {useStored} from "../hooks/useStored";
import type {Appearance} from "../editor/scene/garage";
import {names, type Assignments} from "../editor/scene/garageLayout";
import {asHex, asHsv, changeCoats, fromHsv, inRange, layersOf, presets, readPaint, rgb, savedCoats,
  type Coats, type Finish, type PaintRegion, type PaintZone} from "../editor/scene/garagePaint";
import styles from "./GaragePaint.module.css";

const paints = ["#F5F3EB","#B7BEC5","#687680","#343840","#101314","#653B26","#E7BD7A","#FFAA0A","#FC5B14",
  "#CA1325","#7E1024","#DE428D","#7135B9","#194DCC","#048CDC","#00AEA4","#06704F","#97BF22"];
const labels = {...names, body: "Bodywork", trunk: "Boot lid", roof: "Roof", mirrors: "Mirror caps", all: "Whole body"};
const order: PaintZone[] = ["body", "hood", "roof", "door_l", "door_r", "trunk", "front_bumper", "rear_bumper",
  "skirts", "fenders", "mirrors", "rims", "splitter", "diffuser", "front_wing", "rear_wing"];
const finishes = {solid: "Solid", gloss: "Gloss", satin: "Satin", matte: "Matte", metallic: "Metallic"};
const knobs = {gloss: "Gloss", metal: "Metallic amount", flakes: "Flake size", clear: "Clear coat"};
type Choice = PaintZone | "all" | number;
const originalPaint: Coats = {};

export function useGaragePaint(car: string, info: Appearance | undefined, assignments: Assignments, edited: () => void) {
  const geometry = info?.geometry ?? "";
  const [regions, report] = useState<PaintRegion[]>([]);
  const [raw, save] = useStored<string>("map2lap.paint."+car, "");
  const [choice, setChoice] = useState<Choice>("all");
  const [miss, showMiss] = useState(false);
  const draft = useMemo(() => info && readPaint(raw, info.geometry, regions.length, info.skin, info.skins),
    [raw, info, regions.length]);
  const coats = draft?.active && draft.skin === info?.skin ? draft.coats : originalPaint;
  const zones = useMemo(() => regions.map(({piece, zone}) => {
    const override = assignments[piece];
    return override && order.includes(override) ? override : zone;
  }), [regions, assignments]);
  const groups = useMemo(() => {
    const table = new Map<PaintZone | "all", number[]>();
    const body = zones.flatMap((zone,i) => zone === "rims" ? [] : [i]);
    if (body.length) table.set("all", body);
    for (const zone of order) {
      const ids = zones.flatMap((z,i) => z === zone ? [i] : []);
      if (ids.length) table.set(zone, ids);
    }
    return table;
  }, [zones]);
  const pick = useCallback((id?: number) => {
    showMiss(id == null);
    if (id != null) setChoice(id);
  }, []);
  const key = typeof choice === "number" ? zones[choice] : choice;
  const zone = groups.has(key) ? key : groups.has("all") ? "all" : "rims";
  const members = groups.get(zone) ?? [];
  const single = typeof choice === "number" && members.includes(choice) ? choice : undefined;
  const ids = single == null ? members : [single];
  const current = coats[ids[0]];
  const mixed = ids.some(id => JSON.stringify(coats[id]) !== JSON.stringify(current));
  function original(id: number): Finish {
    const color = info?.materials[regions[id]?.material]?.baseColor ?? "#929E9D";
    return {...presets.gloss, color};
  }
  const coat = current ?? original(ids[0]);
  const changed = Object.keys(coats).length > 0;
  function choose(value: Choice) {
    showMiss(false);
    setChoice(value);
  }
  function store(next: Coats, skin: string, active: boolean) {
    const layers = layersOf(next);
    save(layers.length ? JSON.stringify({version: 1, geometry, skin, active, layers}) : "");
  }
  function selectSkin(value: string) {
    if (draft) store(draft.coats, draft.skin, !value);
    showMiss(false);
    return value || draft?.skin || "";
  }
  function apply(next?: Partial<Finish>) {
    if (!info || !ids.length) return;
    showMiss(false);
    const updated = changeCoats(coats, ids, original, next);
    store(updated, info.skin, true);
    edited();
  }
  function reset() {
    if (changed) save("");
    choose("all");
    edited();
  }
  return {report, groups, zone, members, single, coats, coat, ids, mixed, pick, choose, apply, reset, miss,
    changed, custom: !!draft, selectSkin, layers: changed ? {geometry, layers: layersOf(coats)} : undefined};
}

type Shop = ReturnType<typeof useGaragePaint>;

function sample(coats: Coats, ids: number[]) {
  const colors = [...new Set(ids.map(id => coats[id]?.color))];
  if (colors.length === 1) return colors[0];
  return "linear-gradient(125deg,"+colors.map(c => c ?? "var(--raised)").join(",")+")";
}

export function PaintList({shop, disabled}: {shop: Shop; disabled: boolean}) {
  const {coats, groups, members, single, zone} = shop;
  return <div className={styles.list}>
    <div className={styles.head}><b>Paint surfaces</b>
      {shop.changed && <button onClick={shop.reset} disabled={disabled}>Reset paint</button>}
    </div>
    <div className={styles.targets} role="group" aria-label="Paint surfaces">
      {[...groups].map(([key, ids]) => <button key={key} aria-pressed={zone === key} aria-label={labels[key]}
        disabled={disabled} onClick={() => shop.choose(key)}>
        <i style={{background: sample(coats, ids)}} />{labels[key]}
        {key !== "all" && <span>{ids.length}</span>}
      </button>)}
    </div>
    {zone !== "all" && members.length > 1 && <label className="field">Part
      <select value={single ?? "all"} disabled={disabled}
              onChange={event => shop.choose(event.target.value === "all" ? zone : Number(event.target.value))}>
        <option value="all">All {members.length} pieces</option>
        {members.map((id,i) => <option value={id} key={id}>Piece {i+1}</option>)}
      </select>
    </label>}
    <p className={styles.note}>{shop.miss ? "This surface has no editable paint. Pick a painted panel or rim." :
      "Pick one piece on the car, or select a group above. Whole body leaves the wheels as they are."}</p>
  </div>;
}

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

function Picker({color, set}: {color: string; set: (hex: string) => void}) {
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
  </>;
}

function Saved({coat, use}: {coat: Finish; use: (c: Finish) => void}) {
  const [raw, write] = useStored<string>("map2lap.savedPaint", "");
  const items = savedCoats(raw);
  const same = items.findIndex(item => JSON.stringify(item) === JSON.stringify(coat));
  return <div className={styles.saved}>
    <div className={styles.head}><b>Saved colours</b>
      <button disabled={same >= 0} onClick={() => write(JSON.stringify([coat, ...items]))}>{same >= 0 ? "Saved" : "Save colour"}</button>
    </div>
    {items.map((item, i) => {
      const name = item.color+" "+finishes[item.finish];
      return <div key={i}>
        <button aria-label={"Use saved "+name} onClick={() => use(item)}><i style={{background: item.color}}/>{name}</button>
        <button aria-label={"Remove saved "+name} onClick={() => write(JSON.stringify(items.filter((_, n) => n !== i)))}>×</button>
      </div>;
    })}
  </div>;
}

export function PaintEditor({shop, disabled}: {shop: Shop; disabled: boolean}) {
  const {coat, coats, ids, mixed, zone, single, members, apply} = shop;
  const set = (color: string) => apply({color});
  return <fieldset className={styles.editor} disabled={disabled} aria-label="Paint editor">
    <div className={styles.head}>
      <div className={styles.current}><i style={{background: coat.color}}/>
        <strong>{labels[zone]}{single != null && members.length > 1 ? " · "+(members.indexOf(single)+1) : ""}</strong>
      </div>
      {ids.some(id => coats[id]) ? <button onClick={() => apply()}>Restore</button> : <span>Original</span>}
    </div>
    {mixed && <p className={styles.note}>Mixed colours. Changes apply to the selected group.</p>}
    <Picker key={single ?? zone} color={coat.color} set={set}/>
    <div className={styles.palette} role="group" aria-label="Colour palette">
      {paints.map(hex => <button key={hex} style={{background: hex}} aria-label={"Colour "+hex} title={hex}
        aria-pressed={coat.color === hex} onClick={() => set(hex)} />)}
    </div>
    <h3>Finish</h3>
    <div className={styles.finishes}>
      {(Object.keys(finishes) as Finish["finish"][]).map(key =>
        <button key={key} aria-pressed={key === coat.finish} onClick={() => apply(presets[key])}>
          <i data-finish={key} style={{backgroundColor: coat.color}}/>{finishes[key]}
        </button>)}
    </div>
    <div className={styles.knobs}>
      {(Object.keys(knobs) as (keyof typeof knobs)[]).map(key => <label key={key}>
        <span>{knobs[key]}</span><output>{coat[key]}%</output>
        <input aria-label={knobs[key]} type="range" min={0} max={100} value={coat[key]}
          onChange={e => apply({[key]: e.target.valueAsNumber})}/>
      </label>)}
    </div>
    <label className={styles.cover}><input type="checkbox" checked={!!coat.cover}
      onChange={e => apply({cover: e.target.checked || undefined})}/>Paint over livery</label>
    <Saved coat={coat} use={item => apply({...item, cover: item.cover})}/>
  </fieldset>;
}
