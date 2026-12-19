import {useEffect, useMemo, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {get, post} from "../api";
import {garageView, type Appearance} from "../editor/scene/garage";
import {useStored} from "../hooks/useStored";
import type {CompoundChoice} from "../editor/scene/garagePaint";
import type {Sizes} from "../editor/scene/garageSize";
import {PaintEditor, PaintList, useGaragePaint} from "./GaragePaint";
import {PartInspector, PartList, VehicleOverview, useGarageParts} from "./GarageParts";
import {Seg} from "./Seg";
import type {Track} from "../types";
import styles from "./Garage.module.css";

type Car = {id: string; name: string; edited: boolean};
type Mode = "assembled" | "exploded" | "customize" | "tuning";
type ExportMode = "visual" | "physics";
type Kit = {front: string; rear: string; final: string};
type Figures = {mass: number; frontPercent: number; downforce: number; drag: number; reference: number;
  final: number; rpm: number; speeds: number[]; acSpeeds: number[]};
type Props = {view: HTMLElement | null; details: HTMLElement | null; tracks: Track[]; busy: boolean; onDrive: (track: Track, model: string, skin: string) => void};
const STOCK = {front: "stock", rear: "stock", final: "stock"};
const sections = [
  ["front", "Front splitter", ["Stock", "Club", "Race"]],
  ["rear", "Rear wing", ["Stock", "Sport", "GT"]],
  ["final", "Final drive", ["Stock", "Short", "Long"]],
] as const;

function Showroom({info, name, kit, report, message, parts, inspecting, diagram, shop, painting, compare}: {
  shop: ReturnType<typeof useGaragePaint>; painting: boolean; compare: boolean;
  info: Appearance; name: string; kit: Kit; report: (text: string) => void; message: string;
  parts: ReturnType<typeof useGarageParts>; inspecting: boolean; diagram: React.RefObject<HTMLCanvasElement | null> | null;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const geometry = info.geometry;
  const scene = useRef<ReturnType<typeof garageView> | null>(null);
  const {report: profile, pick, inspection} = parts;
  const {car, report: zones, caps, sizes, coats, pick: pickZone, focus, keepView, treading, sidewalls, previewIds} = shop;
  const rims = shop.preview?.rims ?? shop.rims;
  const treads = shop.preview?.treads ?? shop.treads;
  const brakeSource = shop.brakePreview ?? shop.brakes?.source ?? "";
  const brakesOpen = painting && shop.braking && !compare;
  const hideRims = brakesOpen && shop.hideRims;
  useEffect(() => {
    const current = garageView(canvas.current!, geometry, report, profile, pick, zones);
    scene.current = current;
    return () => { current.dispose(); scene.current = null; };
  }, [geometry, report, profile, pick, zones]);
  useEffect(() => {
    scene.current?.resizeWheels(compare ? {} : sizes);
  }, [geometry, sizes, compare]);
  useEffect(() => { scene.current?.paint(info); }, [info]);
  useEffect(() => { scene.current?.select(kit.front, kit.rear); }, [info, kit.front, kit.rear]);
  useEffect(() => {
    scene.current?.inspect(inspecting ? inspection : null, diagram?.current ?? null, !!diagram);
  }, [geometry, inspecting, inspection, diagram]);
  useEffect(() => {
    scene.current?.respray(compare ? {} : coats, painting && !compare && !brakesOpen ? pickZone : null, previewIds, compare, hideRims, shop.brakes);
  }, [geometry, coats, compare, painting, pickZone, previewIds, brakesOpen, hideRims, shop.brakes]);
  useEffect(() => { scene.current?.fitBrakes(brakeSource); }, [geometry, brakeSource]);
  const spinning = painting && !compare && shop.wheelZone && !shop.sizing && shop.wheel !== "other" ? shop.wheel : null;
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

function useFigures(model: string, skin: string, kit: Kit, sizes: Sizes, compound?: CompoundChoice): {baseline?: Figures; figures?: Figures; error?: string; pending?: boolean} {
  const [data, set] = useState<{key: string; baseline?: Figures; figures?: Figures; error?: string}>();
  const diameter = sizes.R?.diameter ?? 0;
  const key = JSON.stringify({model, skin, ...kit, diameter, compound});
  useEffect(() => {
    if (!skin) return;
    let alive = true;
    const run = (parts: Kit, change = 0, tyre?: CompoundChoice) => post<Figures>("/api/garage/preview", {model, skin, ...parts,
      paint: change || tyre != null ? {compound:tyre, sizes:change ? {R:{diameter:change, rim:0, width:0, offset:0}} : undefined} : undefined});
    const base = run(STOCK);
    void Promise.all([base, compound == null && !diameter && sections.every(([k]) => kit[k] === "stock") ? base : run(kit, diameter, compound)]).then(([stock, result]) => {
      if (alive) set(stock.speeds && result.speeds
        ? {key, baseline: stock as Figures, figures: result as Figures}
        : {key, error: stock.error || result.error || "Physics unavailable"});
    });
    return () => { alive = false; };
  }, [key, kit, model, skin, diameter, compound]);
  return data?.key === key ? data : {baseline: data?.baseline, figures: data?.figures, pending: true};
}

function Workshop({view, details, tracks, busy, onDrive, car, donors, installed, justInstalled, mode, setMode, saving, setSaving}: Props & {
  car: Car; donors: Car[]; installed: (copy: Car) => void; justInstalled: boolean; saving: boolean; setSaving: (value: boolean) => void;
  mode: Mode; setMode: (view: Mode) => void;
}) {
  const inspecting = mode === "exploded";
  const customizing = (mode === "customize" || mode === "tuning") && !car.edited;
  const assembled = !inspecting && !customizing;
  const [skin, setSkin] = useStored<string>("map2lap.garageSkin."+car.id, "");
  const {info, error, pending} = useAppearance(car.id, skin);
  const tuning = mode === "tuning" && info?.tuning;
  const painting = customizing && !tuning;
  // Keep the original kit's stored choices when opening an existing draft.
  const key = car.id === "bmw_m3_e30" ? "map2lap.e30." : "map2lap.garageKit."+car.id+".";
  const [front, setFront] = useStored<string>(key+"front", "stock", ["stock", "club", "race"]);
  const [rear, setRear] = useStored<string>(key+"rear", "stock", ["stock", "sport", "gt"]);
  const [final, setFinal] = useStored<string>(key+"final", "stock", ["stock", "short", "long"]);
  const kit = useMemo(() => info?.tuning ? {front, rear, final} : STOCK, [info?.tuning, front, rear, final]);
  const [gears, setGears] = useState(false);
  const [compare, setCompare] = useState(false);
  const [failure, setFailure] = useState("");
  const [choosingExport, setChoosingExport] = useState(false);
  const [message, report] = useState("Preparing showroom…");
  const [trackName, setTrack] = useStored<string>("map2lap.garageTrack", "");
  const available = tracks.filter(t => t.kn5_bytes);
  const track = available.find(t => t.name === trackName) ?? available[0];
  const parts = useGarageParts(car.id, info?.geometry ?? "", car.edited);
  const diagram = useRef<HTMLCanvasElement>(null);
  const shop = useGaragePaint(car.id, info, parts.assignments, () => {
    setCompare(false);
    setFailure("");
  });
  const numbers = useFigures(car.id, info?.tuning ? info.skin : "", kit, shop.sizes, shop.compound);
  const kitChanged = sections.some(([key]) => kit[key] !== "stock");
  const changed = shop.changed || kitChanged;
  const shownParts = changed && !compare ? {...parts, modelLabel:"Custom build"} : parts;
  const affectsPhysics = kitChanged || !!shop.brakes?.source || shop.compound != null || !!shop.layers?.sizes;
  const physicsUnavailable = !!info?.tuning && (numbers.pending || !numbers.figures);
  const paintable = info?.paintable !== false && !!shop.groups.size;
  const switchMode = (next: Mode) => { shop.setPlaying(false); setCompare(false); setMode(next); };
  const exportCar = async (exportMode?: ExportMode) => {
    setChoosingExport(false);
    setSaving(true);
    setFailure("");
    const result = await post<Car>("/api/garage/export", {model: car.id, skin: info?.skin, ...kit, paint: shop.layers, exportMode});
    if (result.id && result.name) {
      const copy = {id: result.id, name: result.name, edited: true};
      installed(copy);
    } else setFailure(result.error || "The export failed.");
    setSaving(false);
  };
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
        <button aria-pressed={!customizing} onClick={() => switchMode("assembled")}>Showroom</button>
        <button aria-pressed={customizing} disabled={saving || car.edited} title={car.edited ? "Customize the original car" : undefined}
                onClick={() => switchMode("customize")}>Customize</button>
      </div>
      {!customizing && <Seg choices={[["assembled", "Assembled"], ["exploded", "Exploded"]]}
        value={inspecting ? "exploded" : "assembled"} disabled={saving} onChoose={switchMode} className={styles.submode} />}
      {customizing && info?.tuning && <Seg choices={[["customize", "Appearance"], ["tuning", "Tuning"]]}
        value={mode} disabled={saving} onChoose={switchMode} className={styles.submode} />}
      {inspecting ? <PartList parts={parts} /> : <>
        <div className="field">
          <div className={styles.heading}>
            <label htmlFor="garage-skin">Paint &amp; livery</label>
            {changed && <button className={styles.reset} disabled={saving || pending}
              title="Restore the selected livery, original wheels and stock tuning"
              onClick={() => { shop.reset(); update(STOCK); }}>Reset car</button>}
          </div>
          <select id="garage-skin" disabled={saving || !info || pending} value={shop.changed ? "" : info?.skin ?? ""}
            onChange={e => { setSkin(shop.selectSkin(e.target.value)); update(kit); }}>
            {shop.custom && <option value="">Custom</option>}
            {info?.skins.map(s => <option value={s} key={s}>{s.replaceAll("_", " ")}</option>)}
          </select>
        </div>
        {painting ? paintable ? <PaintList shop={shop} disabled={saving} /> :
          <p className={styles.hint}>{error || message || (info?.paintable === false ?
            "Select the original car to change its paint." : "No paintable surfaces detected on this car.")}</p> : tuning ? <>
          <Options kit={kit} change={update} disabled={saving} />
          <p className={styles.hint}>Exports a separate car with the selected skin. The original stays in your garage.</p>
        </> : null}
        {numbers.error && <div role="alert" className={styles.error}>{numbers.error}</div>}
      </>}
    </div>
    {inspecting ? <p className={styles.hint}>Preview only. Grouping changes stay in this browser. Your build stays intact.</p> : <div className={styles.actions}>
      {failure && <div role="alert" className={styles.error}>{failure}</div>}
      {justInstalled && <div role="status" className={styles.success}>Installed · {car.name}</div>}
      {changed ? <button className={styles.primary}
        disabled={saving || pending || !!message || compare || busy}
        onClick={() => affectsPhysics ? setChoosingExport(true) : void exportCar()}>
        {saving ? "Exporting…" : "Export to AC"}</button> :
        assembled && info && <>
          <select aria-label="Test track" value={track?.name ?? ""} onChange={e => setTrack(e.target.value)}>
            {!track && <option value="">Build a track to test drive</option>}
            {available.map(t => <option value={t.name} key={t.name}>{t.title}</option>)}
          </select>
          <button className={styles.primary} disabled={busy || pending || !!message || !track || compare}
            onClick={() => onDrive(track, car.id, info.skin)}>Test drive</button>
        </>}
    </div>}
    {choosingExport && <ExportCar car={car} kit={kit} sizes={shop.sizes} compound={shop.compound != null} brakes={!!shop.brakes?.source}
      busy={busy || saving || !!pending || !!message} physicsUnavailable={physicsUnavailable}
      cancel={() => setChoosingExport(false)} confirm={exportCar}/>}
    {view && createPortal(<div className={styles.stage}>
      {info ? <Showroom info={info} name={car.name} kit={compare ? STOCK : kit} report={report}
                         message={message} parts={parts} inspecting={inspecting} diagram={customizing ? null : diagram}
                         shop={shop} painting={painting} compare={compare} />
        : <div className={styles.message} role="status">{error ?? "Reading car…"}</div>}
      <div className={styles.header}>
        <div><div className={styles.eyebrow}>{inspecting ? "Exploded view" : compare ? "Original" : customizing ? "Customize" : !changed ? "Showroom" : "Custom build"}</div>
          <h1>{car.name}</h1></div>
        {!inspecting && changed && <button disabled={saving} aria-pressed={compare} onClick={() => setCompare(!compare)}>
          {compare ? "Show build" : "Compare stock"}</button>}
      </div>
      <div className={styles.bottom}>Drag to orbit · Scroll to zoom{inspecting && " · Pick a piece to inspect"}
        {painting && (shop.wheelZone ? " · Right-drag to pan" : " · Pick a surface")}</div>
    </div>, view)}
    {details && createPortal(<div className={styles.inspector}>
      {!painting && <h2>{inspecting ? "Parts inspector" : tuning ? "Vehicle analysis" : "Vehicle overview"}</h2>}
      {painting && (paintable ? <PaintEditor shop={shop} donors={donors} disabled={saving || !!pending || compare} /> :
        <p className={styles.hint}>{error || message || "Choose an original car with editable paint."}</p>)}
      {inspecting && <PartInspector parts={shownParts} materials={info?.materials ?? []} diagram={diagram} />}
      {info?.tuning && <div hidden={!tuning} className={styles.analysis}>
        {numbers.baseline && numbers.figures ? <Readout gears={gears} setGears={setGears}
          baseline={numbers.baseline} figures={compare ? numbers.baseline : numbers.figures} kit={compare ? STOCK : kit} /> :
          <p className={styles.hint}>{numbers.error || error || "Reading vehicle data…"}</p>}
      </div>}
      {assembled && (parts.profile.length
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

function ExportCar({car, kit, sizes, compound, brakes, busy, physicsUnavailable, cancel, confirm}: {
  car: Car; kit: Kit; sizes: Sizes; compound: boolean; brakes:boolean; busy: boolean; physicsUnavailable: boolean;
  cancel: () => void; confirm: (mode: ExportMode) => void;
}) {
  const ref = useCarDialog();
  const [mode, setMode] = useState<ExportMode>("visual");
  const edits = Object.values(sizes);
  const changes = [
    edits.some(s => s.width || s.rim || s.diameter) && "wheel dimensions",
    edits.some(s => s.offset) && "track width",
    compound && "tyre compound",
    brakes && "brake torque, balance and available heat curves",
    (kit.front !== "stock" || kit.rear !== "stock") && "aerodynamics and mass",
    kit.final !== "stock" && "final drive",
  ].filter(Boolean);
  return <dialog ref={ref} className={styles.dialog} aria-labelledby="export-car-title"
    onCancel={e => { e.preventDefault(); cancel(); }}>
    <h2 id="export-car-title">Export to Assetto Corsa</h2>
    <p>Save a separate copy of <strong>{car.name}</strong>. The original stays unchanged.</p>
    <label className={styles.exportOption}>
      <input type="radio" name="export-mode" checked={mode === "visual"} onChange={() => setMode("visual")}/>
      <strong>Visuals only</strong>
      <span>Keep the original handling and physics.{!!edits.length && " Wheel contact points may differ from the visible tyres."}</span>
    </label>
    <label className={styles.exportOption}>
      <input type="radio" name="export-mode" checked={mode === "physics"} onChange={() => setMode("physics")}/>
      <strong>Visuals and physics <small>Experimental</small></strong>
      <span>Also apply changes to {changes.join(", ")}. Handling may change.</span>
    </label>
    {mode === "physics" && physicsUnavailable && <p role="status">Physics preview unavailable. Wait for the preview or export visuals only.</p>}
    <div className={styles.footer}>
      <button onClick={cancel}>Cancel</button>
      <button className={styles.primary} disabled={busy || (mode === "physics" && physicsUnavailable)}
        onClick={() => confirm(mode)}>Export</button>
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
  const [deleting, setDeleting] = useState(false);
  const [justInstalled, showInstalled] = useState(false);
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
  const installed = (copy: Car) => {
    remember(car.id);
    select(copy.id);
    showInstalled(true);
    setMode("assembled");
    setCars(current => current && !current.some(c => c.id === copy.id)
      ? [...current, copy].sort((a, b) => a.name.localeCompare(b.name)) : current);
  };
  return <div className={styles.panel}>
    <CarPicker cars={cars} car={car} other={other} disabled={saving} select={id => {
      showInstalled(false);
      if (cars.find(c => c.id === id)?.edited !== car.edited) remember(car.id);
      select(id);
    }} />
    {car.edited && <button className={styles.delete} disabled={saving || props.busy} onClick={() => setDeleting(true)}>Delete</button>}
    {deleting && <DeleteCar car={car} close={removed => {
      setDeleting(false);
      if (!removed) return;
      const remaining = cars.filter(c => c.id !== car.id);
      const next = remaining.find(c => c.edited) ?? remaining.find(c => c.id === other) ?? remaining[0];
      setCars(remaining);
      select(next?.id ?? "");
      if (!next?.edited) remember("");
      showInstalled(false);
      setMode("assembled");
    }} />}
    <Workshop key={car.id} {...props} car={car} donors={cars.filter(c => !c.edited && c.id !== car.id)}
              installed={installed} justInstalled={justInstalled} mode={mode} setMode={setMode} saving={saving} setSaving={setSaving} />
  </div>;
}
