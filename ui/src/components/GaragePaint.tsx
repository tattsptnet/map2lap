import {useCallback, useMemo, useState} from "react";
import {useStored} from "../hooks/useStored";
import type {Appearance} from "../editor/scene/garage";
import {names, type Assignments} from "../editor/scene/garageLayout";
import {changeCoats, layersOf, presets, readPaint, savedCoats,
  type Coats, type Sidewall, type Sidewalls, type Finish, type PaintRegion, type PaintZone} from "../editor/scene/garagePaint";
import {GarageColour} from "./GarageColour";
import {GarageSidewall} from "./GarageSidewall";
import styles from "./GaragePaint.module.css";

const labels = {...names, body: "Bodywork", trunk: "Boot lid", roof: "Roof", mirrors: "Mirror caps", all: "Whole body"};
const order: PaintZone[] = ["body", "hood", "roof", "door_l", "door_r", "trunk", "front_bumper", "rear_bumper",
  "skirts", "fenders", "mirrors", "rims", "tyres", "splitter", "diffuser", "front_wing", "rear_wing"];
const finishes = {solid: "Solid", gloss: "Gloss", satin: "Satin", matte: "Matte", metallic: "Metallic"};
const knobs = {gloss: "Gloss", metal: "Metallic amount", flakes: "Flake size", clear: "Clear coat"};
const wheels = {all: "All wheels", LF: "Front left", RF: "Front right", LR: "Rear left", RR: "Rear right", other: "Other"};
const areas = {main: "Rim", hub: "Hub", outer: "Outer rim"};
type Wheel = keyof typeof wheels;
type Choice = PaintZone | "all" | number | {zone: "rims" | "tyres"; wheel: Wheel; printing?: boolean};

/** Count each wheel once, even when a model supports only some surfaces on that wheel. Pure. */
function wheelGroups(rims: number[], tyres: number[], regions: PaintRegion[]) {
  const wheelIds = [...rims, ...tyres];
  const cornerOf = (id: number) => regions[id].corner ?? "other";
  const byWheel = new Set<Wheel>(wheelIds.map(cornerOf));
  const count = byWheel.size - Number(byWheel.has("other"));
  const label = count + (count === 1 ? " wheel" : " wheels") + (byWheel.has("other") ? " + other" : "");
  const available = (ids: number[]) => new Set<Wheel>(ids.length ? ["all", ...ids.map(cornerOf)] : []);
  const surfaces = {rims: available(rims), tyres: available(tyres),
    sidewall: available(tyres.filter(id => regions[id].corner && regions[id].sidewall))};
  return {wheelIds, cornerOf, byWheel: count ? byWheel : undefined, wheelLabel: count ? label : undefined, surfaces};
}

/** Expand a paint selection into the original region IDs, including manual assignments. Pure. */
function selection(choice: Choice, zones: PaintZone[], groups: Map<PaintZone | "all", number[]>, regions: PaintRegion[]) {
  const key = typeof choice === "number" ? zones[choice] : typeof choice === "object" ? choice.zone : choice;
  const zone = groups.has(key) ? key : groups.has("all") ? "all" : groups.has("rims") ? "rims" : "tyres";
  const group = groups.get(zone) ?? [];
  const picked = typeof choice === "number" && group.includes(choice) ? choice : undefined;
  const {wheelIds, cornerOf, byWheel, wheelLabel, surfaces} =
    wheelGroups(groups.get("rims") ?? [], groups.get("tyres") ?? [], regions);
  const wheelZone = zone === "rims" || zone === "tyres" ? zone : undefined;
  const corner = typeof choice === "object" ? choice.wheel : picked != null ? cornerOf(picked) : "all";
  const wheel = wheelZone && byWheel && surfaces[wheelZone].has(corner) ? corner : "all";
  const members = wheel === "all" ? group : group.filter(id => cornerOf(id) === wheel);
  const printing = zone === "tyres" && surfaces.sidewall.has(wheel) && typeof choice === "object" && !!choice.printing;
  // A tyre can have separate tread and sidewall meshes. Pick the entire rubber on that wheel.
  const single = zone === "tyres" && wheel !== "other" && byWheel ? undefined : picked;
  const ids = single != null ? [single] : members;
  const area = zone === "rims" && single != null ? regions[single].area : undefined;
  const detail = single != null && members.length > 1
    ? (area ? areas[area]+" · " : "")+"Piece "+(members.indexOf(single)+1) : "";
  const label = zone === "tyres" ? printing ? "Sidewall" : "Rubber" : labels[zone];
  const title = wheelZone && byWheel ? label+" · "+wheels[wheel] : label;
  const focus = choice !== "all" && (wheelZone || ids.length === 1) ? ids : null;
  return {zone, single, members, wheelIds, wheelLabel, byWheel: wheelZone ? byWheel : undefined, wheelZone, wheel,
    ids, focus, surfaces, printing,
    title: detail ? title+" · "+detail : title};
}

const originalPaint: Coats = {};
const originalWalls: Sidewalls = {};

export function useGaragePaint(car: string, info: Appearance | undefined, assignments: Assignments, edited: () => void) {
  const geometry = info?.geometry ?? "";
  const [regions, report] = useState<PaintRegion[]>([]);
  const [raw, save] = useStored<string>("map2lap.paint."+car, "");
  // Picking the same piece again recentres the camera after a manual orbit or Reset.
  const [request, setChoice] = useState<{choice: Choice; keepView?: boolean}>({choice: "all"});
  const [miss, showMiss] = useState(false);
  const draft = useMemo(() => info && readPaint(raw, info.geometry, regions.length, info.skin, info.skins),
    [raw, info, regions.length]);
  const active = draft?.active && draft.skin === info?.skin && regions.length ? draft : null;
  const coats = active?.coats ?? originalPaint;
  const sidewalls = active?.sidewalls ?? originalWalls;
  const zones = useMemo(() => regions.map(({piece, zone}) => {
    const override = assignments[piece];
    return override && order.includes(override) ? override : zone;
  }), [regions, assignments]);
  const groups = useMemo(() => {
    const table = new Map<PaintZone | "all", number[]>();
    const body = zones.flatMap((zone,i) => zone === "rims" || zone === "tyres" ? [] : [i]);
    if (body.length) table.set("all", body);
    for (const zone of order) {
      const ids = zones.flatMap((z,i) => z === zone ? [i] : []);
      if (ids.length) table.set(zone, ids);
    }
    return table;
  }, [zones]);
  const pick = useCallback((id?: number) => {
    showMiss(id == null);
    if (id != null) setChoice({choice: id});
  }, []);
  const target = useMemo(() => selection(request.choice, zones, groups, regions), [request, zones, groups, regions]);
  const previewIds = useCallback((id: number) => selection(id, zones, groups, regions).ids, [zones, groups, regions]);
  const {ids} = target;
  const current = coats[ids[0]];
  const mixed = ids.some(id => JSON.stringify(coats[id]) !== JSON.stringify(current));
  function original(id: number): Finish {
    const color = info?.materials[regions[id]?.material]?.baseColor ?? "#929E9D";
    if (zones[id] === "tyres") return {...presets.matte, color};
    if (zones[id] === "rims") return {...presets.gloss, color, cover: true};
    return {...presets.gloss, color};
  }
  const coat = current ?? original(ids[0]);
  const corners = [...new Set(ids.flatMap(id => {
    const {corner, sidewall} = regions[id];
    return target.zone === "tyres" && corner && sidewall ? [corner] : [];
  }))];
  const changed = Object.keys(coats).length > 0 || Object.keys(sidewalls).length > 0;
  function choose(value: Choice) {
    showMiss(false);
    setChoice({choice: value});
  }
  function switchSurface(zone: "rims" | "tyres", printing = false) {
    showMiss(false);
    setChoice({choice: {zone, wheel: target.wheel, printing}, keepView: true});
  }
  function store(next: Coats, skin: string, active: boolean, walls = sidewalls) {
    const layers = layersOf(next);
    save(layers.length || Object.keys(walls).length
      ? JSON.stringify({version: 1, geometry, skin, active, layers, sidewalls: walls}) : "");
  }
  function selectSkin(value: string) {
    if (draft) store(draft.coats, draft.skin, !value, draft.sidewalls);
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
  function mark(value?: Sidewall) {
    if (!info || !corners.length) return;
    const updated = {...sidewalls};
    for (const corner of corners) {
      if (value) updated[corner] = value;
      else delete updated[corner];
    }
    store(coats, info.skin, true, updated);
    edited();
  }
  function reset() {
    if (changed) save("");
    choose("all");
    edited();
  }
  return {report, groups, ...target, coats, coat, mixed, corners, sidewalls, mark, pick, choose, apply, reset, miss,
    switchSurface, keepView: request.keepView, previewIds,
    changed, custom: !!draft, selectSkin, layers: changed ? {geometry, layers: layersOf(coats),
      sidewalls: Object.keys(sidewalls).length ? sidewalls : undefined} : undefined};
}

type Shop = ReturnType<typeof useGaragePaint>;

function sample(coats: Coats, ids: number[]) {
  const colors = [...new Set(ids.map(id => coats[id]?.color))];
  if (colors.length === 1) return colors[0];
  return "linear-gradient(125deg,"+colors.map(c => c ?? "var(--raised)").join(",")+")";
}

export function PaintList({shop, disabled}: {shop: Shop; disabled: boolean}) {
  const {coats, groups, members, single, zone, wheelZone} = shop;
  return <div className={styles.list}>
    <div className={styles.head}><b>Paint surfaces</b>
      {shop.changed && <button onClick={shop.reset} disabled={disabled}>Reset paint</button>}
    </div>
    <div className={styles.targets} role="group" aria-label="Paint surfaces">
      {[...groups].map(([key, ids]) => {
        if (key === "tyres" && groups.has("rims")) return null;
        const isWheel = key === "rims" || key === "tyres";
        const label = isWheel ? "Wheels" : labels[key];
        return <button key={key} aria-pressed={isWheel ? !!wheelZone : zone === key} aria-label={label}
          disabled={disabled} onClick={() => shop.choose(key)}>
          <i style={{background: sample(coats, isWheel ? shop.wheelIds : ids)}} />{label}
          {key !== "all" && <span>{isWheel ? shop.wheelLabel : ids.length}</span>}
        </button>;
      })}
    </div>
    {!wheelZone && zone !== "all" && members.length > 1 && <label className="field">Part
      <select value={single ?? "all"} disabled={disabled}
        onChange={e => shop.choose(e.target.value === "all" ? zone : Number(e.target.value))}>
        <option value="all">All {members.length} pieces</option>
        {members.map((id,i) => <option value={id} key={id}>Piece {i+1}</option>)}
      </select>
    </label>}
    {(shop.miss || !wheelZone) && <p className={styles.note}>{shop.miss
      ? "This surface has no editable paint. Pick a painted panel, rim or tyre."
      : "Pick one piece on the car, or select a group above. Whole body leaves the wheels as they are."}</p>}
  </div>;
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
  const {coat, coats, ids, mixed, title, apply, corners, sidewalls, mark} = shop;
  const {byWheel, wheel, wheelZone, printing, surfaces} = shop;
  const design = sidewalls[corners[0]];
  const varied = corners.some(corner => JSON.stringify(sidewalls[corner]) !== JSON.stringify(design));
  const set = (color: string) => apply({color});
  return <fieldset className={styles.editor} disabled={disabled} aria-label="Paint editor">
    {wheelZone && <div className={styles.surface} role="group" aria-label="Wheel surface">
      {surfaces.rims.size > 0 && <button aria-pressed={wheelZone === "rims"} disabled={!surfaces.rims.has(wheel)}
        onClick={() => shop.switchSurface("rims")}>Rims</button>}
      {surfaces.tyres.size > 0 && <button aria-pressed={wheelZone === "tyres" && !printing} disabled={!surfaces.tyres.has(wheel)}
        onClick={() => shop.switchSurface("tyres")}>Rubber</button>}
      {surfaces.sidewall.size > 0 && <button aria-pressed={printing} disabled={!surfaces.sidewall.has(wheel)}
        onClick={() => shop.switchSurface("tyres", true)}>Sidewall</button>}
    </div>}
    {byWheel && wheelZone && <div className={styles.wheels} role="group" aria-label="Wheel">
      {(Object.keys(wheels) as Wheel[]).map(key => (key === "all" || byWheel.has(key)) &&
        <button key={key} data-wheel={key} aria-pressed={wheel === key}
          disabled={!surfaces[printing ? "sidewall" : wheelZone].has(key)}
          onClick={() => shop.choose({zone: wheelZone, wheel: key, printing})}>{wheels[key]}</button>)}
    </div>}
    {printing && corners.length > 0 ? <GarageSidewall design={design} title={title} mixed={varied} set={mark}/> : <>
    <div className={styles.head}>
      <div className={styles.current}><i style={{background: coat.color}}/>
        <strong>{title}</strong>
      </div>
      {ids.some(id => coats[id]) ? <button onClick={() => apply()}>Restore</button> : <span>Original</span>}
    </div>
    {mixed && <p className={styles.note}>Mixed colours. Changes apply to the selected group.</p>}
    <GarageColour key={title} color={coat.color} set={set}/>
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
    {shop.zone === "rims" && !coat.cover && ids.some(id => coats[id]) &&
      <p className={styles.note}>If the original texture hides the colour, enable Paint over livery.</p>}
    <Saved coat={coat} use={item => apply({...item, cover: item.cover})}/>
    </>}
  </fieldset>;
}
