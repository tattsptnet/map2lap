import {useEffect, useMemo, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {get, post} from "../api";
import {garageView, type Appearance} from "../editor/scene/garage";
import {useStored} from "../hooks/useStored";
import {PartInspector, PartList, VehicleOverview, useGarageParts} from "./GarageParts";
import type {Track} from "../types";
import styles from "./Garage.module.css";

type Car = {id: string; name: string};
type Kit = {front: string; rear: string; final: string};
type Figures = {mass: number; frontPercent: number; downforce: number; drag: number; reference: number;
  final: number; rpm: number; speeds: number[]; acSpeeds: number[]};
type Props = {view: HTMLElement | null; details: HTMLElement | null; tracks: Track[]; busy: boolean; onDrive: (track: Track, model: string, skin: string) => void};
const STOCK = {front: "stock", rear: "stock", final: "stock"};
const E30 = "bmw_m3_e30";
const sections = [
  ["front", "Front splitter", ["Stock", "Club", "Race"]],
  ["rear", "Rear wing", ["Stock", "Sport", "GT"]],
  ["final", "Final drive", ["Stock", "Short", "Long"]],
] as const;

function Showroom({info, name, kit, report, message, parts, inspecting, diagram}: {
  info: Appearance; name: string; kit: Kit; report: (text: string) => void; message: string;
  parts: ReturnType<typeof useGarageParts>; inspecting: boolean; diagram: React.RefObject<HTMLCanvasElement | null>;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const geometry = info.geometry;
  const scene = useRef<ReturnType<typeof garageView> | null>(null);
  const {report: profile, pick, inspection} = parts;
  useEffect(() => {
    const current = garageView(canvas.current!, geometry, report, profile, pick);
    scene.current = current;
    return () => { current.dispose(); scene.current = null; };
  }, [geometry, report, profile, pick]);
  useEffect(() => { scene.current?.paint(info); }, [info]);
  useEffect(() => { scene.current?.select(kit.front, kit.rear); }, [info, kit.front, kit.rear]);
  useEffect(() => {
    scene.current?.inspect(inspecting ? inspection : null, diagram.current);
  }, [geometry, inspecting, inspection, diagram]);
  return <>
    <canvas className={styles.canvas} ref={canvas} aria-label={name+" 3D preview"} data-testid="garage-view" />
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

function useFigures(model: string, skin: string, kit: Kit): {baseline?: Figures; figures?: Figures; error?: string; pending?: boolean} {
  const [data, set] = useState<{key: string; baseline?: Figures; figures?: Figures; error?: string}>();
  const key = JSON.stringify({model, skin, ...kit});
  useEffect(() => {
    if (model !== E30 || !skin) return;
    let alive = true;
    const run = (parts: Kit) => post<Figures>("/api/garage/preview", {model, skin, ...parts});
    const base = run(STOCK);
    void Promise.all([base, sections.every(([k]) => kit[k] === "stock") ? base : run(kit)]).then(([stock, result]) => {
      if (alive) set(stock.speeds && result.speeds
        ? {key, baseline: stock as Figures, figures: result as Figures}
        : {key, error: stock.error || result.error || "Physics unavailable"});
    });
    return () => { alive = false; };
  }, [key, kit, model, skin]);
  return data?.key === key ? data : {baseline: data?.baseline, figures: data?.figures, pending: true};
}

function Workshop({view, details, tracks, busy, onDrive, cars, car, select, installed, inspecting, inspect}: Props & {
  cars: Car[]; car: Car; select: (model: string) => void; installed: (copy: Car) => void;
  inspecting: boolean; inspect: (active: boolean) => void;
}) {
  const [skin, setSkin] = useStored<string>("map2lap.garageSkin."+car.id, "");
  const [front, setFront] = useStored<string>("map2lap.e30.front", "stock", ["stock", "club", "race"]);
  const [rear, setRear] = useStored<string>("map2lap.e30.rear", "stock", ["stock", "sport", "gt"]);
  const [final, setFinal] = useStored<string>("map2lap.e30.final", "stock", ["stock", "short", "long"]);
  const kit = useMemo(() => car.id === E30 ? {front, rear, final} : STOCK, [car.id, front, rear, final]);
  const [gears, setGears] = useState(false);
  const [compare, setCompare] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<Car | null>(null);
  const [failure, setFailure] = useState("");
  const [message, report] = useState("Preparing showroom…");
  const [trackName, setTrack] = useStored<string>("map2lap.garageTrack", "");
  const available = tracks.filter(t => t.kn5_bytes);
  const track = available.find(t => t.name === trackName) ?? available[0];
  const {info, error, pending} = useAppearance(car.id, skin);
  const parts = useGarageParts(car.id, info?.geometry ?? "");
  const diagram = useRef<HTMLCanvasElement>(null);
  const numbers = useFigures(car.id, info?.skin ?? "", kit);
  const changed = sections.some(([key]) => kit[key] !== "stock");
  const exportCar = async () => {
    setSaving(true);
    setFailure("");
    const result = await post<Car>("/api/garage/export", {model: car.id, skin: info?.skin, ...kit});
    if (result.id && result.name) {
      const copy = {id: result.id, name: result.name};
      setSaved(copy);
      installed(copy);
    } else setFailure(result.error || "The export failed.");
    setSaving(false);
  };
  function update(next: Kit) {
    setSaved(null);
    setCompare(false);
    setFailure("");
    if (car.id === E30) {
      setGears(next !== STOCK && next.final !== kit.final);
      setFront(next.front);
      setRear(next.rear);
      setFinal(next.final);
    }
  }
  return <div className={styles.panel}>
    <div className={styles.scroll}>
      <div className={styles.heading}>
        <h2>Garage</h2>
        {!inspecting && changed && <button className={styles.reset} disabled={saving} onClick={() => update(STOCK)}>Reset build</button>}
      </div>
      <label className="field">Car
        <select aria-label="Garage car" value={car.id} disabled={saving} onChange={e => select(e.target.value)}>
          {cars.map(c => <option value={c.id} key={c.id}>{c.name}</option>)}
        </select>
      </label>
      <div className={styles.mode} role="group" aria-label="Garage view">
        <button aria-pressed={!inspecting} onClick={() => inspect(false)}>{car.id === E30 ? "Workshop" : "Showroom"}</button>
        <button aria-pressed={inspecting} disabled={saving} onClick={() => inspect(true)}>Parts</button>
      </div>
      {inspecting ? <PartList parts={parts} /> : <>
        <label className="field">Paint &amp; livery
          <select disabled={saving || !info || pending} value={info?.skin ?? ""} onChange={e => { setSkin(e.target.value); update(kit); }}>
            {info?.skins.map(s => <option value={s} key={s}>{s.replaceAll("_", " ")}</option>)}
          </select>
        </label>
        {car.id === E30 ? <>
          <Options kit={kit} change={update} disabled={saving} />
          <p className={styles.hint}>Exports a separate car with the selected skin. The original stays in your garage.</p>
        </> : <p className={styles.hint}>Inspect this car in Parts. Choose the original BMW M3 E30 to fit parts and export a build.</p>}
        {numbers.error && <div role="alert" className={styles.error}>{numbers.error}</div>}
      </>}
    </div>
    {inspecting ? <p className={styles.hint}>Preview only. Grouping changes stay in this browser. Your build stays intact.</p> : <div className={styles.actions}>
      {failure && <div role="alert" className={styles.error}>{failure}</div>}
      {saved && <div role="status" className={styles.success}>Installed · {saved.name}</div>}
      {info?.tuning && !saved ? <button className={styles.primary}
        disabled={saving || pending || !!message || compare || numbers.pending || !numbers.figures || busy} onClick={() => void exportCar()}>
        {saving ? "Exporting…" : "Export to AC"}</button> :
        info && <>
          <select aria-label="Test track" value={track?.name ?? ""} onChange={e => setTrack(e.target.value)}>
            {!track && <option value="">Build a track to test drive</option>}
            {available.map(t => <option value={t.name} key={t.name}>{t.title}</option>)}
          </select>
          <button className={styles.primary} disabled={busy || pending || !!message || !track || compare}
            onClick={() => onDrive(track, saved?.id ?? car.id, info.skin)}>Test drive</button>
        </>}
    </div>}
    {view && createPortal(<div className={styles.stage}>
      {info ? <Showroom info={info} name={car.name} kit={compare || inspecting ? STOCK : kit} report={report}
                         message={message} parts={parts} inspecting={inspecting} diagram={diagram} />
        : <div className={styles.message} role="status">{error ?? "Reading car…"}</div>}
      <div className={styles.header}>
        <div><div className={styles.eyebrow}>Garage &nbsp; / &nbsp; {inspecting ? "Parts" : compare || !changed ? "Showroom" : "Custom build"}</div>
          <h1>{car.name}</h1></div>
        {!inspecting && changed && <button disabled={saving} aria-pressed={compare} onClick={() => setCompare(!compare)}>
          {compare ? "Show build" : "Compare stock"}</button>}
      </div>
      <div className={styles.bottom}>Drag to orbit · Scroll to zoom{inspecting && " · Pick a piece to inspect"}</div>
    </div>, view)}
    {details && createPortal(<div className={styles.inspector}>
      <h2>{inspecting ? "Parts inspector" : car.id === E30 ? "Vehicle analysis" : "Vehicle overview"}</h2>
      {inspecting && <PartInspector parts={parts} materials={info?.materials ?? []} diagram={diagram} />}
      {car.id === E30 ? <div hidden={inspecting} className={styles.analysis}>
        {numbers.baseline && numbers.figures ? <Readout gears={gears} setGears={setGears}
          baseline={numbers.baseline} figures={compare ? numbers.baseline : numbers.figures} kit={compare ? STOCK : kit} /> :
          <p className={styles.hint}>{numbers.error || error || "Reading vehicle data…"}</p>}
      </div> : !inspecting && (parts.profile.length
        ? <VehicleOverview parts={parts} diagram={diagram} inspect={role => { parts.openGroup(role); inspect(true); }} />
        : <p className={styles.hint}>{error || message || "Reading vehicle data…"}</p>)}
    </div>, details)}
  </div>;
}

export default function Garage(props: Props) {
  const [cars, setCars] = useState<Car[]>();
  const [inspecting, inspect] = useState(false);
  const [model, select] = useStored<string>("map2lap.garageCar", E30);
  useEffect(() => {
    const abort = new AbortController();
    void get<{cars: Car[]}>("/api/cars", abort.signal).then(r => {
      if (!abort.signal.aborted) setCars(r?.cars ?? []);
    });
    return () => abort.abort();
  }, []);
  const car = cars?.find(c => c.id === model) ?? cars?.find(c => c.id === E30) ?? cars?.[0];
  if (!car || !cars) return <>
    <div role="status">{cars ? "No cars found. Check the Assetto Corsa folder in Settings." : "Reading cars…"}</div>
    {props.details && createPortal(<div className={styles.inspector}>
      <h2>Vehicle overview</h2>
      <p className={styles.hint}>{cars ? "No car available." : "Reading vehicle data…"}</p>
    </div>, props.details)}
  </>;
  function installed(copy: Car) {
    setCars(current => current && !current.some(c => c.id === copy.id)
      ? [...current, copy].sort((a, b) => a.name.localeCompare(b.name)) : current);
  }
  return <Workshop key={car.id} {...props} cars={cars} car={car} select={select} installed={installed}
                   inspecting={inspecting} inspect={inspect} />;
}
