import {useEffectEvent, useEffect, useMemo, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {get, post} from "../api";
import {garageView, type Appearance} from "../editor/scene/garage";
import {useStored} from "../hooks/useStored";
import type {CompoundChoice, PaintPick} from "../editor/scene/garagePaint";
import {readStance, type Stance} from "../editor/scene/garageStance";
import type {Sizes} from "../editor/scene/garageSize";
import {PaintEditor, useGaragePaint} from "./GaragePaint";
import {PaintLayout, PartInspector, PartList, VehicleOverview, useGarageParts} from "./GarageParts";
import {emptyRates, parts as rateParts, readRates} from "./GarageRates";
import {useHardware} from "./GarageHardware";
import {GarageEngine} from "./GarageEngine";
import {readEngine, type EngineEdit} from "./engineCurves";
import {GarageSuspension, type SuspensionTab} from "./GarageSuspension";
import {Seg} from "./Seg";
import type {Track} from "../types";
import styles from "./Garage.module.css";

type Car = {id: string; name: string; edited: boolean};
type Mode = "assembled" | "exploded" | "customize" | "suspension" | "engine" | "tuning";
type ExportMode = "visual" | "physics";
type WriteAction = "Export" | "Save" | "Save as";
type Kit = {front: string; rear: string; final: string};
type SavedBuild = Kit & {source:string; revision:string; skin:string; paint?:object; stance?:Stance; engine?:EngineEdit}
  & Partial<Record<typeof rateParts[number],object>>;

// Only the continuation owns these keys. Its geometry, car data and donor lists use the original ID.
function draftPrefix(id:string) {
  return "map2lap.variant."+id+".";
}

function clearContinuation(id:string) {
  try {
    const prefix = draftPrefix(id);
    for (const key of Object.keys(localStorage)) if (key.startsWith(prefix)) localStorage.removeItem(key);
  } catch { /* Storage may be disabled. */ }
}
type Figures = {mass: number; frontPercent: number; downforce: number; drag: number; reference: number;
  final: number; rpm: number; speeds: number[]; acSpeeds: number[]};
type Props = {view: HTMLElement | null; details: HTMLElement | null; tracks: Track[]; busy: boolean;
  onDrive: (track: Track, model: string, skin: string, remember:(name:string)=>void) => void};
const STOCK = {front: "stock", rear: "stock", final: "stock"};
const sections = [
  ["front", "Front splitter", ["Stock", "Club", "Race"]],
  ["rear", "Rear wing", ["Stock", "Sport", "GT"]],
  ["final", "Final drive", ["Stock", "Short", "Long"]],
] as const;

function Showroom({info, name, stance, kit, report, message, parts, inspecting, diagram, shop, painting, compare, isolation, editing, separated, onPick}: {
  editing:boolean; separated:boolean; onPick:(id?:PaintPick)=>void;
  isolation:ReturnType<typeof useHardware>["isolation"];
  shop: ReturnType<typeof useGaragePaint>; painting: boolean; compare: boolean;
  info: Appearance; name: string; stance:Stance; kit: Kit; report: (text: string) => void; message: string;
  parts: ReturnType<typeof useGarageParts>; inspecting: boolean; diagram: React.RefObject<HTMLCanvasElement | null> | null;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const geometry = info.geometry, installed = info.paintable === false;
  const scene = useRef<ReturnType<typeof garageView> | null>(null);
  const {report: profile, inspection} = parts;
  const pickPiece = useEffectEvent(parts.pick);
  const pickZone = useEffectEvent(onPick);
  const expanded = useMemo(() => separated ? {...inspection,selected:undefined,picked:undefined,solo:false} : null,
    [separated,inspection]);
  const {car, report: zones, caps, sizes, coats, focus, treading, sidewalls, previewIds} = shop;
  const keepView = editing && (!painting || shop.keepView);
  const rims = shop.preview?.rims ?? shop.rims;
  const treads = shop.preview?.treads ?? shop.treads;
  const brakeSource = shop.brakePreview ?? shop.brakes?.source ?? "";
  const brakesOpen = painting && shop.braking && !compare;
  const hideRims = brakesOpen && !separated && shop.hideRims;
  useEffect(() => {
    const current = garageView(canvas.current!, geometry, report, profile, (id, paint) => pickPiece(id, paint), zones, installed);
    scene.current = current;
    return () => { current.dispose(); scene.current = null; };
  }, [geometry, report, profile, zones, installed]);
  useEffect(() => {
    scene.current?.resizeWheels(compare ? {} : sizes, compare ? {} : stance);
  }, [geometry, sizes, stance, compare]);
  useEffect(() => { scene.current?.paint(info); }, [info]);
  useEffect(() => { scene.current?.select(kit.front, kit.rear); }, [info, kit.front, kit.rear]);
  useEffect(() => {
    scene.current?.inspect(diagram ? inspection : isolation ?? expanded, diagram?.current ?? null, inspecting || separated);
  }, [geometry, inspecting, separated, inspection, diagram, isolation, expanded]);
  useEffect(() => {
    scene.current?.respray(compare ? {} : coats, editing && !compare ? id=>pickZone(id) : null, previewIds, compare, hideRims, shop.brakes);
  }, [geometry, coats, compare, editing, previewIds, hideRims, shop.brakes]);
  useEffect(() => { scene.current?.fitBrakes(brakeSource); }, [geometry, brakeSource]);
  const spinning = painting && !separated && !compare && shop.wheelZone && !shop.sizing && shop.wheel !== "other" ? shop.wheel : null;
  useEffect(() => { scene.current?.playback(spinning, shop.playing); }, [geometry, spinning, shop.playing]);
  const inserts = new URLSearchParams(rims).toString();
  useEffect(() => { scene.current?.fitRims(inserts); }, [geometry, inserts]);
  useEffect(() => {
    scene.current?.fitCaps(car, rims, compare ? {} : caps);
  }, [geometry, car, rims, caps, compare]);
  useEffect(() => { scene.current?.tread(compare ? {} : treads, coats); }, [geometry, compare, treads, coats]);
  useEffect(() => { scene.current?.mark(compare ? {} : sidewalls); }, [geometry, compare, sidewalls]);
  useEffect(() => { scene.current?.focusPaint(painting ? focus : null, keepView, treading); }, [geometry, painting, focus, keepView, treading]);
  return <>
    <canvas className={styles.canvas} ref={canvas} aria-label={name+" 3D preview"} data-testid="garage-view" aria-busy={!!message} />
    {message && <div role="status" className={styles.message}>{message}</div>}
    <div className={styles.views} aria-label="Camera">
      {(["Front", "Side", "Rear", "Reset"] as const).map(angle =>
        <button key={angle} onClick={() => scene.current?.position(angle)}>{angle}</button>)}
    </div>
  </>;
}

function Readout({figures, baseline, gears, setGears, kit}: {
  figures: Figures; baseline: Figures; gears: boolean; setGears: (value: boolean) => void; kit: Kit;
}) {
  const [airSpeed, setAirSpeed] = useState(figures.reference);
  // The reference already contains density, area and CL/CD. Only dynamic pressure changes here.
  const pressureRatio = (airSpeed / figures.reference) ** 2;
  const maxSpeed = Math.max(...figures.acSpeeds, ...baseline.acSpeeds);
  return <section aria-label="Vehicle analysis" className={styles.readout}>
    <div className={styles.mode}>
      <button aria-pressed={!gears} onClick={() => setGears(false)}>Balance &amp; aero</button>
      <button aria-pressed={gears} onClick={() => setGears(true)}>Gearing</button>
    </div>
    {gears ? <>
      <div className={styles.values}>
        <div><span>Final drive</span><strong>{figures.final.toFixed(2)}</strong></div>
        <div><span>Rev limit</span><strong>{figures.rpm}</strong> rpm</div>
      </div>
      <h3>Speed at rev limit <span>km/h</span></h3>
      {figures.speeds.map((speed, i) => <div key={i} className={styles.gear}>
        <span>Gear {i+1}</span><span className={styles.ideal}>Ideal {speed.toFixed(0)}</span>
        <b>{figures.acSpeeds[i].toFixed(0)}</b>
        <div className={styles.bar}><i style={{width: 100*figures.acSpeeds[i]/maxSpeed+"%"}} /></div>
      </div>)}
      <p className={styles.note}>Estimated in AC at {figures.rpm} rpm. Ideal uses unloaded tyre radius. Power and drag limit actual top speed.</p>
    </> : <>
      <div className={styles.values}>
        <div><span>Dry + driver</span><strong data-testid="garage-mass">{figures.mass.toFixed(1)}</strong> kg</div>
        <div><span>Front CG share</span><strong>{figures.frontPercent.toFixed(2)}</strong> %</div>
      </div>
      <div className={styles.balance}>
        <div className={styles.axis}><i style={{left: figures.frontPercent+"%"}} /></div>
        <div><span>Rear axle</span><span>Front axle</span></div>
      </div>
      <p className={styles.note}>Stock {baseline.mass.toFixed(0)} kg · Centre of gravity {baseline.frontPercent.toFixed(1)}% from the rear axle.</p>
      <label className={styles.speed}>
        <span>Air speed</span><output>{airSpeed} km/h</output>
        <input type="range" min={0} max={300} step={5} value={airSpeed} aria-label="Air speed"
               aria-valuetext={airSpeed+" km/h"} onChange={event => setAirSpeed(event.target.valueAsNumber)} />
      </label>
      <div className={styles.values}>
        <div><span>Extra downforce</span><strong>{(figures.downforce * pressureRatio).toFixed(1)}</strong> N</div>
        <div><span>Extra drag</span><strong>{(figures.drag * pressureRatio).toFixed(1)}</strong> N</div>
      </div>
      <p className={styles.note}>Kit mass and aero forces are design estimates.</p>
    </>}
    {(kit.front !== "stock" || kit.rear !== "stock") && <div className={styles.fitment}>
      <h3>Fitted parts</h3>
      {kit.front !== "stock" && <div><b>{kit.front === "club" ? "Club" : "Race"} splitter</b>
        <p>Mounts under the factory bumper.</p></div>}
      {kit.rear !== "stock" && <div><b>{kit.rear === "sport" ? "Sport" : "GT"} wing</b>
        <p>Keeps the factory spoiler in place.</p></div>}
    </div>}
  </section>;
}

function Options({kit, change, disabled}: {kit: Kit; change: (value: Kit) => void; disabled: boolean}) {
  return <div className={styles.options}>
    {sections.map(([key, title, labels]) => <div key={key} role="group" aria-label={title}>
      <h3>{title}</h3>
      <div className={styles.choices}>{labels.map(label =>
        <button key={label} disabled={disabled} aria-pressed={kit[key] === label.toLowerCase()}
                onClick={() => change({...kit, [key]: label.toLowerCase()})}>{label}</button>)}
      </div>
    </div>)}
  </div>;
}

function useAppearance(model: string, skin: string): {info?: Appearance; error?: string; pending?: boolean} {
  const url = "/api/garage/"+encodeURIComponent(model)+"/appearance?skin="+encodeURIComponent(skin);
  const [state, set] = useState<{url: string; info?: Appearance; error?: string}>();
  useEffect(() => {
    const abort = new AbortController();
    void get<Appearance & {error?: string}>(url, abort.signal).then(async response => {
      // A once-selected skin may have been uninstalled.
      const result = skin && response?.error ? await get<Appearance>(url.split("?")[0], abort.signal) : response;
      if (!abort.signal.aborted) set(result?.geometry ? {url, info: result} :
        {url, error: response?.error ?? "Could not load this car."});
    });
    return () => abort.abort();
  }, [url, skin]);
  return state?.url === url ? state : {info: state?.info, pending: true};
}

function useFigures(model: string, skin: string, kit: Kit, sizes: Sizes, compound?: CompoundChoice, engine?:EngineEdit): {baseline?: Figures; figures?: Figures; error?: string; pending?: boolean} {
  const [data, set] = useState<{key: string; baseline?: Figures; figures?: Figures; error?: string}>();
  const diameter = sizes.R?.diameter ?? 0;
  const key = JSON.stringify({model, skin, ...kit, diameter, compound, engine});
  useEffect(() => {
    if (!skin) return;
    let alive = true;
    const run = (parts: Kit, change = 0, tyre?: CompoundChoice, motor?:EngineEdit) => post<Figures>("/api/garage/preview", {model, skin, ...parts, engine:motor, exportMode:motor ? "physics" : undefined,
      paint: change || tyre != null ? {compound:tyre, sizes:change ? {R:{diameter:change, rim:0, width:0, offset:0}} : undefined} : undefined});
    const base = run(STOCK);
    void Promise.all([base, !engine && compound == null && !diameter && sections.every(([k]) => kit[k] === "stock") ? base : run(kit, diameter, compound, engine)]).then(([stock, result]) => {
      if (alive) set(stock.speeds && result.speeds
        ? {key, baseline: stock as Figures, figures: result as Figures}
        : {key, error: stock.error || result.error || "Physics unavailable"});
    });
    return () => { alive = false; };
  }, [key, kit, model, skin, diameter, compound, engine]);
  return data?.key === key ? data : {baseline: data?.baseline, figures: data?.figures, pending: true};
}

const sectionIcons = {
  Body: "M3 16H2v-5l4-1 4-5h7l4 5 1 1v5h-2M9 16h6M6 10h15M14 5v5M9 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M20 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0",
  Wheels: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0M12 6v6l5.7-1.9M12 12l3.5 4.9M12 12l-3.5 4.9M12 12l-5.7-1.9",
  Suspension: "M12 2v3M6 5h12M7 8l10 2-10 2 10 2-10 2M6 19h12M12 19v3",
  Engine: "M8 4h8M12 4v3M5 9h2l2-2h7v3h2v3h2v-3h2v8h-2v-2h-2v3H9l-3-3H5zM2 9v8M2 13h3",
  Tuning: "M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
};

function Customization({shop, info, active, disabled, open}: {
  shop: ReturnType<typeof useGaragePaint>; info: Appearance; active: Mode; disabled: boolean; open: (mode: Mode) => void;
}) {
  const section = active === "engine" ? "Engine" : active === "suspension" ? "Suspension" : active === "tuning" ? "Tuning" : shop.wheelZone ? "Wheels" : "Body";
  function item(name: keyof typeof sectionIcons, detail: string, mode: Mode) {
    return <button aria-label={name} aria-pressed={section === name} disabled={disabled} onClick={() => {
      if (mode === "customize" && section !== name) {
        if (name === "Body" && shop.wheelZone) shop.choose("all");
        if (name === "Wheels" && !shop.wheelZone) shop.choose(shop.groups.has("rims") ? "rims" : "tyres");
      }
      open(mode);
    }}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={sectionIcons[name]}/></svg>
      {name}<span>{detail}</span>
    </button>;
  }
  return <div className={styles.sections} role="group" aria-label="Customization">
    {shop.hasBody && item("Body", "Paint & finish", "customize")}
    {!!shop.wheelIds.length && item("Wheels", shop.wheelLabel ?? "Rims & tyres", "customize")}
    {info.suspension && item("Suspension", "Stance & setup", "suspension")}
    {info.engine && item("Engine", "Power & torque", "engine")}
    {info.tuning && item("Tuning", "Aero & gearing", "tuning")}
  </div>;
}

function Workshop({view, details, tracks, busy, onDrive, car, donors, installed, justInstalled, mode, setMode, saving, setSaving, draft, resume}: Props & {
  draft?: SavedBuild & {id:string}; resume:(draft:SavedBuild)=>void;
  car: Car; donors: Car[]; installed: (copy: Car) => void; justInstalled: string; saving: boolean; setSaving: (value: boolean) => void;
  mode: Mode; setMode: (view: Mode) => void;
}) {
  const inspecting = mode === "exploded";
  const customizing = (mode === "customize" || mode === "tuning" || mode === "engine" || mode === "suspension") && !car.edited;
  const [separate, setSeparate] = useState(false);
  const separated = customizing && separate;
  const assembled = !inspecting && !customizing;
  const setting = (name:string) => draft ? draftPrefix(draft.id)+name : "map2lap."+name+"."+car.id;
  const initial = (name:"engine"|"stance"|typeof rateParts[number]) =>
    draft?.[name] ? JSON.stringify(draft[name]) : "";
  const [skin, setSkin] = useStored<string>(setting("garageSkin"), draft?.skin ?? "");
  const {info, error, pending} = useAppearance(car.id, skin);
  const tuning = mode === "tuning" && info?.tuning;
  const suspension = mode === "suspension" && customizing ? info?.suspension : undefined;
  const engineOpen = mode === "engine" && customizing && info?.engine;
  const painting = customizing && !tuning && !suspension && !engineOpen;
  const [storedEngine, saveEngine] = useStored<string>(setting("engine"), initial("engine"));
  const engine = useMemo(()=>info?.engine && !car.edited ? readEngine(storedEngine) : undefined,
    [storedEngine,info?.engine,car.edited]);
  // Keep the original kit's stored choices when opening an existing draft.
  const key = !draft && car.id === "bmw_m3_e30" ? "map2lap.e30." : setting("garageKit")+".";
  const [front, setFront] = useStored<string>(key+"front", draft?.front ?? "stock", ["stock", "club", "race"]);
  const [rear, setRear] = useStored<string>(key+"rear", draft?.rear ?? "stock", ["stock", "sport", "gt"]);
  const [final, setFinal] = useStored<string>(key+"final", draft?.final ?? "stock", ["stock", "short", "long"]);
  const kit = useMemo(() => info?.tuning ? {front, rear, final} : STOCK, [info?.tuning, front, rear, final]);
  const [gears, setGears] = useState(false);
  const [compare, setCompare] = useState(false);
  const [failure, setFailure] = useState("");
  const [choosingExport, setChoosingExport] = useState<WriteAction>();
  const [message, report] = useState("Preparing showroom…");
  const [trackName, setTrack] = useStored<string>("map2lap.garageTrack", "");
  const available = tracks.filter(t => t.kn5_bytes);
  const track = available.find(t => t.name === trackName) ?? available[0];
  const parts = useGarageParts(car.id, info?.geometry ?? "", car.edited, assembled);
  const inspectingMounted = assembled && !!parts.inspection.selected;
  const diagram = useRef<HTMLCanvasElement>(null);
  const initialPaint = useMemo(() => draft?.paint ? JSON.stringify(draft.paint) : "",[draft]);
  const shop = useGaragePaint(car.id, info, parts.assignments, () => {
    setCompare(false);
    setFailure("");
  },setting("paint"),initialPaint);
  const [tab,show] = useState<SuspensionTab>("stance");
  const hardware = useHardware(shop.regions,parts.profile,!!suspension && tab==="colour");
  const numbers = useFigures(car.id, info?.tuning ? info.skin : "", kit, shop.sizes, shop.compound, engine);
  const kitChanged = sections.some(([key]) => kit[key] !== "stock");
  const [storedStance, saveStance] = useStored<string>(setting("stance"), initial("stance"));
  const stance = useMemo(() => info?.suspension && !car.edited ? readStance(storedStance) : {},
    [storedStance, info?.suspension, car.edited]);
  const hasStance = !!Object.keys(stance).length;
  const [storedSprings, saveSprings] = useStored<string>(setting("springs"), initial("springs"));
  const [storedDampers, saveDampers] = useStored<string>(setting("dampers"), initial("dampers"));
  const [storedBars, saveBars] = useStored<string>(setting("bars"), initial("bars"));
  const [storedTravel, saveTravel] = useStored<string>(setting("travel"), initial("travel"));
  const [storedHeave, saveHeave] = useStored<string>(setting("heave"), initial("heave"));
  const saveRates = {springs:saveSprings,dampers:saveDampers,bars:saveBars,travel:saveTravel,heave:saveHeave};
  const rates = useMemo(() => info?.suspension && !car.edited ? {
    springs:readRates(storedSprings,"springs"), dampers:readRates(storedDampers,"dampers"), bars:readRates(storedBars,"bars"),
    travel:readRates(storedTravel,"travel"), heave:readRates(storedHeave,"heave"),
  } : emptyRates, [storedSprings,storedDampers,storedBars,storedTravel,storedHeave,info?.suspension,car.edited]);
  const rateChanges = Object.fromEntries(rateParts.filter(k=>Object.keys(rates[k]).length).map(k=>[k,rates[k]]));
  const hasRates = !!Object.keys(rateChanges).length;
  const changed = shop.changed || kitChanged || hasStance || hasRates || !!engine;
  const shownParts = changed && !compare ? {...parts, modelLabel:"Custom build"} : parts;
  const affectsPhysics = !!engine || hasRates || hasStance || kitChanged || !!shop.brakes?.source || shop.compound != null || !!shop.layers?.sizes;
  const physicsUnavailable = !!info?.tuning && (numbers.pending || !numbers.figures);
  const paintable = info?.paintable !== false && !!shop.groups.size;
  async function customize() {
    if (!car.edited) return switchMode("customize");
    setSaving(true);
    setFailure("");
    const build = await get<SavedBuild & {error?:string}>("/api/garage/"+encodeURIComponent(car.id)+"/draft");
    setSaving(false);
    if (build?.source) resume(build);
    else setFailure(build?.error || "Could not load the saved Garage settings for this car.");
  }
  function switchMode(next: Mode) {
    if (assembled && next !== "assembled") parts.clearMounted();
    if ((inspecting || inspectingMounted) && next === "customize") {
      hardware.solo(false);
      setSeparate(inspecting);
      if (parts.paintHit != null) return pickSurface(parts.paintHit);
      const picked = parts.inspection.picked;
      if (picked != null) {
        const stockId = parts.profile[picked]?.stockId;
        const id = shop.regions.findIndex(r=>!r.fitted && r.piece===stockId);
        if (id >= 0) return pickSurface(id);
      }
    }
    if (next === "assembled") setSeparate(false);
    shop.setPlaying(false);
    setCompare(false);
    setMode(next);
  }
  function pickSurface(id?:PaintPick) {
    const region = typeof id === "number" ? shop.regions[id] : undefined;
    if (typeof id === "number" && region?.hardware && info?.suspension) {
      hardware.solo(false);
      hardware.choose(region.hardware);
      hardware.select(region.axle ?? "both");
      hardware.pick(id);
      show("colour");
      switchMode("suspension");
    } else {
      shop.pick(id);
      if (id != null) {
        setCompare(false);
        setMode("customize");
      }
    }
  }
  function changeLayout(next:"assembled"|"exploded") {
    if (!customizing) return switchMode(next);
    shop.setPlaying(false);
    hardware.solo(false);
    setSeparate(next === "exploded");
  }
  const exportCar = async (action:WriteAction, exportMode?: ExportMode) => {
    setChoosingExport(undefined);
    setSaving(true);
    setFailure("");
    const destination = draft && action === "Save" ? {replace:draft.id, revision:draft.revision} : {saveAs:action === "Save as"};
    const result = await post<Car>("/api/garage/export", {model: car.id, skin: info?.skin, ...kit, paint: shop.layers, ...destination,
      ...(exportMode === "physics" ? {...rateChanges,engine} : {}), stance:hasStance ? stance : undefined, exportMode});
    if (result.id && result.name) {
      const copy = {id: result.id, name: result.name, edited: true};
      installed(copy);
    } else setFailure(result.error || "The export failed.");
    setSaving(false);
  };
  const blocked = saving || pending || !!message || compare || busy;
  function write(action:WriteAction) {
    if (affectsPhysics) setChoosingExport(action);
    else void exportCar(action);
  }
  function update(next: Kit) {
    setCompare(false);
    setFailure("");
    if (info?.tuning) {
      setGears(next !== STOCK && next.final !== kit.final);
      setFront(next.front);
      setRear(next.rear);
      setFinal(next.final);
    }
  }
  return <>
    <div className={styles.scroll}>
      <div className={styles.mode} role="group" aria-label="Garage view">
        <button aria-pressed={!customizing} disabled={saving} onClick={() => switchMode("assembled")}>Showroom</button>
        <button aria-pressed={customizing} disabled={saving} onClick={customize}>Customize</button>
      </div>
      {car.edited && saving && <p role="status">Opening saved build…</p>}
      {car.edited && failure && <div role="alert" className={styles.error}>{failure}</div>}
      <Seg choices={[["assembled", "Assembled"], ["exploded", "Exploded"]]}
        value={inspecting || separated ? "exploded" : "assembled"} disabled={saving} onChoose={changeLayout} className={styles.submode} />
      {separated && <PaintLayout parts={parts}/>}
      {assembled && !!parts.inspection.hidden.size && <button onClick={parts.showAll}>Show all parts</button>}
      {inspecting ? <PartList parts={parts} /> : <>
        <div className="field">
          <div className={styles.heading}>
            <label htmlFor="garage-skin">Paint &amp; livery</label>
            {changed && <button className={styles.reset} disabled={saving || pending}
              title="Restore the selected livery, original wheels and stock tuning"
              onClick={() => { shop.reset(); for (const save of Object.values(saveRates)) save(""); saveStance(""); saveEngine(""); update(STOCK); }}>Reset car</button>}
          </div>
          <select id="garage-skin" disabled={saving || !info || pending} value={shop.changed ? "" : info?.skin ?? ""}
            onChange={e => { setSkin(shop.selectSkin(e.target.value)); update(kit); }}>
            {shop.custom && <option value="">Custom</option>}
            {info?.skins.map(s => <option value={s} key={s}>{s.replaceAll("_", " ")}</option>)}
          </select>
        </div>
        {customizing && info && <Customization shop={shop} info={info}
          active={engineOpen ? "engine" : suspension ? "suspension" : tuning ? "tuning" : "customize"} disabled={saving} open={switchMode}/>}
        {painting && shop.painted && <button className={styles.reset} disabled={saving} onClick={shop.resetPaint}>Reset paint</button>}
        {painting && !paintable ?
          <p className={styles.hint}>{error || message || (info?.paintable === false ?
            "Select the original car to change its paint." : "No paintable surfaces detected on this car.")}</p> : tuning ? <>
          <Options kit={kit} change={update} disabled={saving} />
          {!draft && <p className={styles.hint}>Exports a separate car with the selected skin. The original stays in your garage.</p>}
        </> : null}
        {numbers.error && <div role="alert" className={styles.error}>{numbers.error}</div>}
      </>}
    </div>
    {inspecting ? <p className={styles.hint}>Preview only. Grouping changes stay in this browser. Your build stays intact.</p> : <div className={styles.actions}>
      {!car.edited && failure && <div role="alert" className={styles.error}>{failure}</div>}
      {justInstalled && <div role="status" className={styles.success}>{justInstalled} · {car.name}</div>}
      {changed && (draft ? <div className={styles.saveActions}>
        <button className={styles.primary} disabled={blocked} onClick={() => write("Save")}
          title="Update this car in Assetto Corsa">{saving ? "Saving…" : "Save"}</button>
        <button disabled={blocked} onClick={() => write("Save as")} title="Install a separate copy">Save as</button>
      </div> : <button className={styles.primary} disabled={blocked} onClick={() => write("Export")}>
        {saving ? "Exporting…" : "Export to AC"}</button>)}
      {info && <button className={styles.play} aria-label="Test drive" disabled={blocked || !track}
        title={!track ? "Build a track to test drive" : draft ? "Test drive the last saved version" :
          changed ? "Test drive the original car" : "Test drive"}
        onClick={() => onDrive(track, draft?.id ?? car.id, draft?.skin ?? info.skin, setTrack)}>
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M3 1.5v13L14 8z"/></svg>
        Play
      </button>}
      {(!track || changed) && <p className={styles.hint}>{!track ? "Build a track to test drive." :
        draft ? "Play uses the last saved version." : "Export first to drive your changes."}</p>}
    </div>}
    {choosingExport && <ExportCar car={car} rates={rateChanges} action={choosingExport}
      engine={engine} physicsOnly={(hasRates || !!engine) && !shop.changed && !hasStance && !kitChanged} stance={hasStance} kit={kit} sizes={shop.sizes} compound={shop.compound != null} brakes={!!shop.brakes?.source}
      busy={busy || saving || !!pending || !!message} physicsUnavailable={physicsUnavailable}
      cancel={() => setChoosingExport(undefined)} confirm={mode => exportCar(choosingExport, mode)}/>}
    {view && createPortal(<div className={styles.stage}>
      {info ? <Showroom editing={customizing && !saving && !pending} separated={separated} onPick={pickSurface} isolation={hardware.isolation} info={info} stance={stance} name={car.name} kit={compare ? STOCK : kit} report={report}
                         message={message} parts={parts} inspecting={inspecting} diagram={customizing ? null : diagram}
                         shop={shop} painting={painting} compare={compare} />
        : <div className={styles.message} role="status">{error ?? "Reading car…"}</div>}
      <div className={styles.header}>
        <div><div className={styles.eyebrow}>{inspecting ? "Exploded view" : compare ? "Original" : customizing ? "Customize" : !changed ? "Showroom" : "Custom build"}</div>
          <h1>{car.name}</h1></div>
        {!inspecting && changed && <button disabled={saving} aria-pressed={compare} onClick={() => setCompare(!compare)}>
          {compare ? "Show build" : "Compare stock"}</button>}
      </div>
      <div className={styles.bottom}>Drag to orbit · Scroll to zoom{!customizing && " · Pick a piece to inspect"}
        {customizing && !compare && " · Pick a part to customize"}</div>
    </div>, view)}
    {details && createPortal(<div className={styles.inspector}>
      {suspension && <GarageSuspension tab={tab} show={show} hardware={hardware} shop={shop} car={car.id} donors={donors} kit={kit} rates={compare ? emptyRates : rates}
        changeRates={(part,next) => {
          saveRates[part](JSON.stringify(next));
          setFailure("");
        }} data={suspension} stance={stance} sizes={shop.sizes} regions={shop.regions}
        disabled={saving || !!pending || compare} set={next => {
          saveStance(JSON.stringify(next));
          setFailure("");
        }}/>}
      {engineOpen && <GarageEngine car={car.id} donors={donors} edit={compare ? undefined : engine}
        disabled={saving || !!pending || compare} save={next=>{
          saveEngine(next ? JSON.stringify(next) : "");
          setFailure("");
        }}/>}
      {!painting && !suspension && !engineOpen && <h2>{inspecting || inspectingMounted ? "Parts inspector" : tuning ? "Vehicle analysis" : "Vehicle overview"}</h2>}
      {painting && (paintable ? <PaintEditor separated={separated} shop={shop} donors={donors} disabled={saving || !!pending || compare} /> :
        <p className={styles.hint}>{error || message || "Choose an original car with editable paint."}</p>)}
      {(inspecting || inspectingMounted) && <PartInspector parts={shownParts} materials={info?.materials ?? []} diagram={diagram} />}
      {info?.tuning && <div hidden={!tuning} className={styles.analysis}>
        {numbers.baseline && numbers.figures ? <Readout gears={gears} setGears={setGears}
          baseline={numbers.baseline} figures={compare ? numbers.baseline : numbers.figures} kit={compare ? STOCK : kit} /> :
          <p className={styles.hint}>{numbers.error || error || "Reading vehicle data…"}</p>}
      </div>}
      {assembled && !inspectingMounted && (parts.profile.length
        ? <VehicleOverview parts={shownParts} diagram={diagram} inspect={role => { parts.openGroup(role); switchMode("exploded"); }} />
        : <p className={styles.hint}>{error || message || "Reading vehicle data…"}</p>)}
    </div>, details)}
  </>;
}

function CarPicker({cars, car, other, select, disabled}: {
  cars: Car[]; car: Car; other: string; select: (id: string) => void; disabled: boolean;
}) {
  const lists = {original: cars.filter(c => !c.edited), edited: cars.filter(c => c.edited)};
  const current = car.edited ? "edited" : "original";
  // Two builds can have the same title when only secondary panels differ.
  const versions = new Map<string, string[]>();
  for (const {id, name} of lists.edited) {
    if (!versions.has(name)) versions.set(name, []);
    versions.get(name)!.push(id);
  }
  function label(c: Car) {
    const ids = c.edited && versions.get(c.name);
    if (!ids || ids.length < 2) return c.name;
    return String(ids.indexOf(c.id) + 1).padStart(2, "0")+" · "+c.name;
  }
  const choices = [
    ["original", <>Original <small aria-hidden="true">{lists.original.length}</small></>],
    ["edited", <>Edited <small aria-hidden="true">{lists.edited.length}</small></>],
  ] as const;
  return <div className={styles.car}>
    <Seg choices={choices} value={current} disabled={disabled}
      tabs={{label: "Car source", buttonPrefix: "garage-tab-", panelPrefix: "garage-cars-"}}
      disabledChoice={choices.find(([key]) => !lists[key].length)?.[0]}
      onChoose={key => {
        if (key === current) return;
        const group = lists[key];
        select((group.find(c => c.id === other) ?? group[0]).id);
      }} />
    {choices.map(([key]) => <div key={key} role="tabpanel" hidden={key !== current}
      id={"garage-cars-"+key} aria-labelledby={"garage-tab-"+key}>
      {key === current && <select id="garage-car" aria-label="Garage car" value={car.id} disabled={disabled}
        onChange={e => select(e.target.value)}>
        {lists[key].map(c => <option value={c.id} key={c.id}>{label(c)}</option>)}
      </select>}
    </div>)}
  </div>;
}

function useCarDialog() {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return ref;
}

function ExportCar({car, kit, sizes, compound, brakes, stance, rates, engine, physicsOnly, busy, physicsUnavailable, cancel, confirm, action}: {
  action: WriteAction;
  car: Car; kit: Kit; sizes: Sizes; compound: boolean; brakes:boolean; stance:boolean; rates:Record<string,unknown>; engine?:EngineEdit; physicsOnly:boolean; busy: boolean; physicsUnavailable: boolean;
  cancel: () => void; confirm: (mode: ExportMode) => void;
}) {
  const ref = useCarDialog();
  // Overwriting with factory physics can remove a previous engine swap.
  const [mode, setMode] = useState<ExportMode | undefined>(action === "Save" ? undefined : "visual");
  const edits = Object.values(sizes);
  const changes = [
    edits.some(s => s.width || s.rim || s.diameter) && "wheel dimensions",
    edits.some(s => s.offset) && "track width",
    compound && "tyre compound",
    stance && "suspension geometry",
    !!rates.springs && "spring rates",
    !!rates.dampers && "dampers",
    !!rates.bars && "anti-roll bars",
    !!rates.travel && "bump stops and packers",
    !!rates.heave && "central springs and dampers",
    engine && "engine map and rev limit",
    engine?.clutch && "clutch torque capacity",
    brakes && "brake torque, balance and available heat curves",
    (kit.front !== "stock" || kit.rear !== "stock") && "aerodynamics and mass",
    kit.final !== "stock" && "final drive",
  ].filter(Boolean);
  return <dialog ref={ref} className={styles.dialog} aria-labelledby="export-car-title"
    onCancel={e => { e.preventDefault(); cancel(); }}>
    <h2 id="export-car-title">{action === "Export" ? "Export to Assetto Corsa" : action === "Save" ? "Save changes" : "Save as a new car"}</h2>
    {action === "Save" ? <p>Choose what to update on <strong>{car.name}</strong> in Assetto Corsa.</p> :
      <p>Save a separate copy of <strong>{car.name}</strong>. The original stays unchanged.</p>}
    <label className={styles.exportOption}>
      <input type="radio" name="export-mode" checked={mode === "visual"} onChange={() => setMode("visual")}/>
      <strong>Visuals only</strong>
      <span>{action === "Save" ? "Restore factory physics and remove previous tuning." : "Keep the original handling and physics."}{engine && " Engine changes require physics."}{!!Object.keys(rates).length && " Suspension settings require physics."}{stance && " Stance is visible in the Garage. AC uses stock suspension while driving."}{!!edits.length && " Wheel contact points may differ from the visible tyres."}</span>
    </label>
    <label className={styles.exportOption}>
      <input type="radio" name="export-mode" checked={mode === "physics"} onChange={() => setMode("physics")}/>
      <strong>Visuals and physics <small>Experimental</small></strong>
      <span>Also apply changes to {changes.join(", ")}. Handling may change.</span>
    </label>
    {mode === "physics" && physicsUnavailable && <p role="status">Physics preview unavailable. Wait for the preview or export visuals only.</p>}
    <div className={styles.footer}>
      <button onClick={cancel}>Cancel</button>
      <button className={styles.primary} disabled={busy || !mode || (mode === "physics" ? physicsUnavailable : physicsOnly)}
        onClick={() => mode && confirm(mode)}>{action}</button>
    </div>
  </dialog>;
}

function DeleteCar({car, close}: {car: Car; close: (removed: boolean) => void}) {
  const ref = useCarDialog();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function remove() {
    setBusy(true);
    const result = await post<{deleted: boolean}>("/api/garage/delete", {model: car.id});
    if (result.deleted) close(true);
    else {
      setError(result.error || "Could not delete the exported car.");
      setBusy(false);
    }
  }
  return <dialog ref={ref} className={styles.dialog} aria-labelledby="delete-car-title"
    onCancel={e => { e.preventDefault(); if (!busy) close(false); }}>
    <h2 id="delete-car-title">Delete “{car.name}”?</h2>
    <p>This removes the edited car from Assetto Corsa permanently. Your original car and paint draft stay in the Garage.</p>
    <small>{car.id}</small>
    {error && <p role="alert" className={styles.error}>{error}</p>}
    <div className={styles.footer}>
      <button disabled={busy} onClick={() => close(false)}>Cancel</button>
      <button className={styles.delete} disabled={busy} onClick={() => void remove()}>{busy ? "Deleting…" : "Delete"}</button>
    </div>
  </dialog>;
}

export default function Garage(props: Props) {
  const [cars, setCars] = useState<Car[]>();
  const [draft, setDraft] = useState<SavedBuild & {id:string}>();
  const [deleting, setDeleting] = useState(false);
  const [justInstalled, showInstalled] = useState("");
  const [mode, setMode] = useState<Mode>("assembled");
  const [saving, setSaving] = useState(false);
  const [model, select] = useStored<string>("map2lap.garageCar", "");
  const [other, remember] = useStored<string>("map2lap.garageOtherCar", "");
  useEffect(() => {
    const abort = new AbortController();
    void get<{cars: Car[]}>("/api/cars", abort.signal).then(r => {
      // A server already hosting a drive may still serve the original id/name list.
      if (!abort.signal.aborted) setCars((r?.cars ?? []).map(c => ({
        ...c, edited: c.edited ?? /^m2l_(e30|paint)_[a-f0-9]{10}$/.test(c.id),
      })));
    });
    return () => abort.abort();
  }, []);
  const car = cars?.find(c => c.id === model) ?? cars?.find(c => c.id === other) ??
    cars?.find(c => !c.edited) ?? cars?.[0];
  if (!car || !cars) return <>
    <div role="status">{cars ? "No cars found. Check the Assetto Corsa folder in Settings." : "Reading cars…"}</div>
    {props.details && createPortal(<div className={styles.inspector}>
      <h2>Vehicle overview</h2>
      <p className={styles.hint}>{cars ? "No car available." : "Reading vehicle data…"}</p>
    </div>, props.details)}
  </>;
  const source = draft ? {id:draft.source, name:car.name, edited:false} : car;
  const installed = (copy: Car) => {
    if (draft) {
      clearContinuation(draft.id);
      setDraft(undefined);
    } else remember(car.id);
    select(copy.id);
    showInstalled(copy.id === draft?.id ? "Saved" : "Installed");
    setMode("assembled");
    setCars(current => current && [...current.filter(c => c.id !== copy.id),copy].sort((a,b) => a.name.localeCompare(b.name)));
  };
  return <div className={styles.panel}>
    <CarPicker cars={cars} car={car} other={other} disabled={saving} select={id => {
      showInstalled("");
      setDraft(undefined);
      if (cars.find(c => c.id === id)?.edited !== car.edited) remember(car.id);
      select(id);
    }} />
    {car.edited && !draft && <button className={styles.delete} disabled={saving || props.busy} onClick={() => setDeleting(true)}>Delete</button>}
    {deleting && <DeleteCar car={car} close={removed => {
      setDeleting(false);
      if (!removed) return;
      clearContinuation(car.id);
      const remaining = cars.filter(c => c.id !== car.id);
      const next = remaining.find(c => c.edited) ?? remaining.find(c => c.id === other) ?? remaining[0];
      setCars(remaining);
      select(next?.id ?? "");
      if (!next?.edited) remember("");
      showInstalled("");
      setMode("assembled");
    }} />}
    <Workshop key={draft ? draftPrefix(car.id) : car.id} {...props} car={source}
              donors={cars.filter(c => !c.edited && c.id !== source.id)}
              draft={draft} resume={build => {
                setDraft({...build,id:car.id});
                showInstalled("");
                setMode("customize");
              }}
              installed={installed} justInstalled={justInstalled} mode={mode} setMode={next => {
                if (next === "assembled") setDraft(undefined);
                setMode(next);
              }} saving={saving} setSaving={setSaving} />
  </div>;
}
