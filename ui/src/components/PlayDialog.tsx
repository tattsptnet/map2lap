import {CarSelect, usePlayCar} from "./CarSelect";
import {OptionSwitch} from "./OptionSwitch";
import {Seg} from "./Seg";
import {useEffect, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {get} from "../api";
import {MAX_WIND_KMH, effectiveSeason, type WeatherOptions} from "../editor/scene/weather";
import type {GripEdits, PlaySession, SessionMode, TestTrack} from "../hooks/usePlay";
import {useStored} from "../hooks/useStored";
import {DEFAULT_LANES} from "../musicSettings";
import type {SongDrive, TimedMode} from "../types";
import styles from "./PlayDialog.module.css";

type GripValues = {start: number; variation: number};
type GripOptions = {presets: (GripValues & {name: string})[]; current: GripValues; last: string | null};
const LAP_OPTIONS = [2, 4, 8, 16, 32, 64, 128];
const TABS = [["session", "Session"], ["air", "Air and road"], ["traffic", "Traffic"]] as const;
const MODES: Record<SessionMode, string> = {practice: "Practice", hotlap: "Hotlap", race: "Race"};

/** Describe the lane split for the installed song layout. Pure. */
function oncomingHint(song: SongDrive) {
  const lanes = song.lanes ?? DEFAULT_LANES[song.kind];
  return song.mixed_lanes || (song.kind === "route" && lanes === 2)
    ? "Keep right. Any extra lane goes your way."
    : `${Math.ceil(lanes / 2)} in your direction · ${Math.floor(lanes / 2)} oncoming on the left`;
}

/** Configure one drive while the Editor may be saving its track. */
export function PlayDialog({name, layout, song, radio, timedMode, initialCar, initialClock, initialWeather, saving, saveFailed, onStart, onCancel, testTracks, onTrack}: {
  testTracks?:TestTrack[]; onTrack?:(track:TestTrack)=>void;
  name: string; layout?: string; song?: SongDrive; radio: boolean; timedMode?: TimedMode; initialCar?: string; initialClock?: number; initialWeather: WeatherOptions; saving: boolean; saveFailed: boolean;
  onStart: (session: PlaySession) => Promise<{ok?: boolean; error?: string; lane?: "manual" | "failed"; token?: string}>; onCancel: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const choice = usePlayCar(initialCar);
  const {cars, car, loadError} = choice;
  const [stockSessions, setStockSessions] = useState<SessionMode[]>(["practice"]);
  const [sessionMode, setSessionMode] = useState<SessionMode>("practice");
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("session");
  const [laps, setLaps] = useState(LAP_OPTIONS[0]);
  const [maxOpponents, setMaxOpponents] = useState<number | null>(null);
  const [gripOptions, setGripOptions] = useState<GripOptions | null>(null);
  const [grip, setGrip] = useState<string | GripEdits>("Optimum");
  const [gridError, setGridError] = useState(false);
  const [ai, setAi] = useState({opponents: 5, strength: 95, aggression: 50, car: ""});
  const [minutes, setMinutes] = useState<number | null>(initialClock === undefined ? null : Math.round(initialClock * 60));
  const [weather, setWeather] = useState<WeatherOptions>({...initialWeather});

  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  useEffect(() => {
    if (saving) return;
    let alive = true;
    const query = new URLSearchParams({name});
    if (layout !== undefined) query.set("layout", layout);
    void get<{max_opponents: number; grip: GripOptions; sessions?: SessionMode[]}>(`/api/play/options?${query}`).then(result => {
      if (!alive) return;
      setGripOptions(result?.grip ?? null);
      if (layout !== undefined) setStockSessions(result?.sessions ?? ["practice"]);
      const limit = result?.max_opponents;
      setGridError(typeof limit !== "number");
      setMaxOpponents(limit ?? null);
      setAi(value => ({...value, opponents: Math.min(value.opponents, limit ?? 0)}));
    });
    return () => { alive = false; };
  }, [name, layout, saving]);

  const update = <K extends keyof WeatherOptions>(key: K, value: WeatherOptions[K]) =>
    setWeather(old => ({...old, [key]: value}));
  const mode = timedMode ? sessionMode : "practice";
  const race = mode === "race";
  const music = !!song || radio;
  const canTraffic = !!song && mode === "practice";
  const [musicDamage, setMusicDamage] = useStored("map2lap.musicNoDamage", "off", ["off", "on"] as const);
  const [musicFuel, setMusicFuel] = useStored("map2lap.musicNoFuel", "off", ["off", "on"] as const);
  const [musicTraffic, setMusicTraffic] = useStored("map2lap.musicTraffic", "on", ["off", "on"] as const);
  const [musicOncoming, setMusicOncoming] = useStored("map2lap.musicOncoming", "off", ["off", "on"] as const);
  const [musicDensity, setMusicDensity] = useStored<string>("map2lap.musicDensity", "light", ["light", "normal", "dense"]);
  const [musicSpeed, setMusicSpeed] = useStored<string>("map2lap.musicSpeed", "default", ["default", "medium", "fast", "autobahn"]);
  const traffic = canTraffic && musicTraffic === "on";
  const waitingForGrid = race && maxOpponents === null && !gridError;
  const preset = typeof grip === "string" ? grip : grip.preset;
  const gripValues = {...(gripOptions?.presets.find(p => p.name === preset) ?? gripOptions?.current),
    ...(typeof grip === "object" ? grip : {})};
  const editGrip = (field: keyof GripValues, value: number) =>
    setGrip(previous => ({...(typeof previous === "string" ? {preset: previous || undefined} : previous), [field]: value}));
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState("");
  const [answer, setAnswer] = useState<{error?: string; lane?: "manual" | "failed"; token?: string}>({});
  useEffect(() => {
    if (!busy || !race || !ai.opponents || layout !== undefined) return;
    let active = true;
    const timer = setInterval(async () => {
      const progress = await get<{phase?: string}>(`/api/editor/${encodeURIComponent(name)}/ai-line/progress`);
      if (active && progress?.phase) setPhase(progress.phase);
    }, 250);
    return () => { active = false; clearInterval(timer); };
  }, [busy, name, race, ai.opponents, layout]);
  const start = async (overrides: Partial<NonNullable<PlaySession["ai"]>> = {}) => {
    if (busy || saving || saveFailed || !cars || waitingForGrid) return;
    setBusy(true);
    const grid = {...ai, ...overrides};
    setPhase(race && grid.opponents && layout === undefined ? "Checking AI line inputs …" : "Starting …");
    const result = await onStart({car, ...(minutes === null ? {} : {clock: minutes / 60}), weather, session: mode,
      ...(music && {music_no_damage: musicDamage === "on", music_no_fuel: musicFuel === "on",
        music_traffic: traffic, music_oncoming: traffic && musicOncoming === "on", music_density: musicDensity, music_speed: musicSpeed}),
      ...(grip ? {grip} : {}), ...(race ? {laps: timedMode === "route" ? 1 : laps, ai: grid} : {})});
    setBusy(false);
    setAnswer(result.ok ? {} : {...result, error: result.error ?? "Could not start the session."});
  };
  const dismiss = () => { if (!busy) onCancel(); };
  const dry = weather.kind === "dry";
  const time = minutes === null ? "Last session time" : `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

  return createPortal(
    <dialog ref={dialog} className={styles.dialog} aria-label="Play"
            onCancel={e => { e.preventDefault(); dismiss(); }}>
      <form onSubmit={e => { e.preventDefault(); if (!answer.lane) void start(); }}>
        <header className={styles.header}>
          <span className={styles.eyebrow}>Assetto Corsa · {MODES[mode]}</span>
          <button type="button" className={styles.close} aria-label="Close Play" disabled={busy} onClick={dismiss}>×</button>
        </header>
        <fieldset className={styles.settings} disabled={busy || !!answer.lane}>
        <Seg choices={TABS} value={tab} onChoose={setTab} disabledChoice={canTraffic ? undefined : "traffic"} className={styles.tabs}
          tabs={{label: "Play settings", buttonPrefix: "play-tab-", panelPrefix: "play-panel-"}} />
        <div className={styles.body} role="tabpanel" id="play-panel-session" aria-labelledby="play-tab-session" hidden={tab !== "session"}>
          <section className={styles.section} aria-label="Drive">
            <h3>Drive</h3>
            {testTracks && <label className={styles.field}>Test track
              <select aria-label="Test track" value={name} onChange={e => {
                setMaxOpponents(null);
                setGridError(false);
                setAnswer({});
                onTrack?.(testTracks[e.target.selectedIndex]);
              }}>
                {testTracks.map(t => <option key={t.name} value={t.name}>{t.title}</option>)}
              </select>
            </label>}
            {timedMode && <label className={styles.field}>Session
              <select aria-label="Session" value={mode} disabled={layout !== undefined && stockSessions.length === 1} onChange={e => setSessionMode(e.target.value as SessionMode)}>
                {(layout === undefined ? Object.keys(MODES) as SessionMode[] : stockSessions).map(value => <option key={value} value={value}>{MODES[value]}</option>)}
              </select>
            </label>}
            {race && timedMode === "circuit" && <label className={styles.field}>Laps
              <select aria-label="Laps" value={laps} onChange={e => setLaps(Number(e.target.value))}>
                {LAP_OPTIONS.map(count => <option key={count} value={count}>{count}</option>)}
              </select>
            </label>}
            <label className={styles.field}>Car
              <CarSelect {...choice} />
            </label>
            {loadError && <p className={styles.error}>Cars could not be loaded. Close and try again.</p>}
            <label className={styles.field}>Time of day <span className={styles.value}>{time}</span>
              <input aria-label="Time of day" type="range" min={0} max={1439} value={minutes ?? 600}
                     onChange={e => setMinutes(Number(e.target.value))} />
            </label>
          </section>
          <section className={styles.section} aria-label="Conditions">
            <h3>Conditions</h3>
            <div className={styles.pair}>
              <label className={styles.field}>Weather
                <select aria-label="Weather" value={weather.kind} onChange={e => update("kind", e.target.value as WeatherOptions["kind"])}>
                  <option value="dry">Dry</option><option value="rain">Rain</option><option value="snow">Snow</option>
                </select>
              </label>
              <label className={styles.field}>{dry ? "Cloud cover" : "Intensity"}
                <select aria-label={dry ? "Cloud cover" : "Intensity"} value={weather.intensity}
                        onChange={e => update("intensity", e.target.value as WeatherOptions["intensity"])}>
                  <option value="light">{dry ? "Clear" : "Light"}</option>
                  <option value="medium">{dry ? "Partly cloudy" : "Moderate"}</option>
                  <option value="heavy">{dry ? "Overcast" : "Heavy"}</option>
                </select>
              </label>
            </div>
            <label className={styles.field}>Season
              <select aria-label="Season" value={effectiveSeason(weather)} disabled={weather.kind === "snow"}
                      onChange={e => update("season", e.target.value as WeatherOptions["season"])}>
                <option value="spring">Spring</option><option value="summer">Summer</option>
                <option value="autumn">Autumn</option><option value="winter">Winter</option>
              </select>
            </label>
            {weather.kind === "snow" && <label className={styles.check}><input type="checkbox" checked={weather.windscreenSnow}
              onChange={e => update("windscreenSnow", e.target.checked)} />Snow on windscreen</label>}
            <label className={styles.check}><input type="checkbox" checked={weather.fog}
              onChange={e => update("fog", e.target.checked)} />Additional fog</label>
          </section>
          {music && <section className={`${styles.section} ${styles.full}`} aria-label="Assists">
            <h3>Assists</h3>
            <div className={styles.toggle}>
              Disable damage
              <OptionSwitch label="Disable damage" checked={musicDamage === "on"}
                onToggle={() => setMusicDamage(musicDamage === "on" ? "off" : "on")} />
            </div>
            <div className={styles.toggle}>
              Disable fuel consumption
              <OptionSwitch label="Disable fuel consumption" checked={musicFuel === "on"}
                onToggle={() => setMusicFuel(musicFuel === "on" ? "off" : "on")} />
            </div>
          </section>}
          {race && <section className={`${styles.section} ${styles.full}`} aria-label="AI opponents">
            <h3>AI opponents</h3>
            <div className={styles.pair}>
              <label className={styles.field}>Opponents
                <select aria-label="Opponents" value={ai.opponents} disabled={!maxOpponents}
                  onChange={e => setAi({...ai, opponents: Number(e.target.value)})}>
                  {Array.from({length: (maxOpponents ?? 0) + 1}, (_, n) =>
                    <option key={n} value={n}>{n === 0 ? "0 · Solo" : n}</option>)}
                </select>
              </label>
              <label className={styles.field}>Opponent car
                <select aria-label="Opponent car" value={ai.car} disabled={!ai.opponents} onChange={e => setAi({...ai, car: e.target.value})}>
                  <option value="">Same as mine</option>
                  {cars?.cars.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
              <label className={styles.field}>Strength <span className={styles.value}>{ai.strength}%</span>
                <input aria-label="Strength" type="range" min={70} max={100} value={ai.strength} disabled={!ai.opponents}
                  onChange={e => setAi({...ai, strength: Number(e.target.value)})} />
              </label>
              <label className={styles.field}>Aggression <span className={styles.value}>{ai.aggression}%</span>
                <input aria-label="Aggression" type="range" min={0} max={100} value={ai.aggression} disabled={!ai.opponents}
                  onChange={e => setAi({...ai, aggression: Number(e.target.value)})} />
              </label>
            </div>
            {gridError && <p className={styles.note}>Could not check the starting grid.</p>}
            {maxOpponents === 0 && <p className={styles.note}>AI opponents need a starting grid and an AI line.</p>}
          </section>}
        </div>
        <div className={styles.body} role="tabpanel" id="play-panel-air" aria-labelledby="play-tab-air" hidden={tab !== "air"}>
          <section className={`${styles.section} ${styles.wide}`}>
            <div className={styles.pair}>
              <label className={styles.field}>Air temperature <span className={styles.value}>{weather.airTemperature} °C</span>
                <input aria-label="Air temperature" type="range" min={-30} max={50} value={weather.airTemperature}
                       onChange={e => update("airTemperature", Number(e.target.value))} />
              </label>
              <label className={styles.field}>Road temperature <span className={styles.value}>{weather.roadTemperature} °C</span>
                <input aria-label="Road temperature" type="range" min={-30} max={80} value={weather.roadTemperature}
                       onChange={e => update("roadTemperature", Number(e.target.value))} />
              </label>
              <label className={styles.field}>Wind direction <span className={styles.value}>{weather.windDirection < 0 ? "Random" : `${weather.windDirection}°`}</span>
                <input aria-label="Wind direction" type="range" min={-1} max={360} value={weather.windDirection}
                       onChange={e => update("windDirection", Number(e.target.value))} />
              </label>
              <label className={styles.field}>Wind speed <span className={styles.value}>{weather.windSpeed < 0 ? "Random" : `${weather.windSpeed} km/h`}</span>
                <input aria-label="Wind speed" type="range" min={-1} max={MAX_WIND_KMH} value={weather.windSpeed}
                       onChange={e => update("windSpeed", Number(e.target.value))} />
              </label>
              <label className={`${styles.field} ${styles.gripPreset}`}>Track grip
                <select aria-label="Track grip" value={typeof grip === "string" ? grip : "Custom"} onChange={e => setGrip(e.target.value)} disabled={!gripOptions}>
                  {gripOptions?.last && <option value="">Last session · {gripOptions.last}</option>}
                  {typeof grip === "object" && <option value="Custom">Custom</option>}
                  {gripOptions?.presets.map(preset => <option key={preset.name} value={preset.name}>
                    {`${preset.name} · ${preset.start}% ${preset.variation ? `base, ${preset.variation}% variation` : "fixed"}`}
                  </option>)}
                </select>
              </label>
              {(["start", "variation"] as const).map(field => {
                const label = field === "start" ? "Starting grip" : "Grip variation";
                const value = gripValues[field];
                return <label key={field} className={styles.field}>{label}
                  <span className={styles.value}>{value === undefined ? "—" : `${value}%`}</span>
                  <input aria-label={label} type="range" min={0} max={100} value={value ?? 0} disabled={!gripOptions}
                    onChange={e => editGrip(field, Number(e.target.value))} />
                </label>;
              })}
            </div>
          </section>
        </div>
        <div className={styles.body} role="tabpanel" id="play-panel-traffic" aria-labelledby="play-tab-traffic" hidden={tab !== "traffic"}>
          {canTraffic && <section className={`${styles.section} ${styles.wide}`} aria-label="Traffic settings">
            <div className={styles.toggle}>
              Traffic
              <OptionSwitch label="Traffic" checked={traffic} onToggle={() => setMusicTraffic(traffic ? "off" : "on")} />
            </div>
            {traffic && <>
              <div className={styles.toggle}>
                <span>Oncoming traffic<small className={styles.note} id="music-oncoming-hint">{oncomingHint(song)}</small></span>
                <OptionSwitch label="Oncoming traffic" description="music-oncoming-hint" checked={musicOncoming === "on"}
                  onToggle={() => setMusicOncoming(musicOncoming === "on" ? "off" : "on")} />
              </div>
              <div className={styles.pair}>
                <label className={styles.field}>Density
                  <select value={musicDensity} onChange={event => setMusicDensity(event.target.value)}>
                    <option value="light">Light</option>
                    <option value="normal">Normal</option>
                    <option value="dense">Dense</option>
                  </select>
                </label>
                <label className={styles.field}>Speed
                  <select value={musicSpeed} onChange={event => setMusicSpeed(event.target.value)}>
                    <option value="default">Default</option>
                    <option value="medium">Medium</option>
                    <option value="fast">Fast</option>
                    <option value="autobahn">Autobahn</option>
                  </select>
                </label>
              </div>
            </>}
          </section>}
        </div>
        </fieldset>
        <footer className={styles.footer}>
          <span role="status">{busy ? phase : answer.error ?? (saveFailed ? "Track could not be saved. Close to see why." : saving ? "Saving track before driving …" : "The choices apply to this drive.")}</span>
          <button type="button" disabled={busy} onClick={dismiss}>Cancel</button>
          {answer.lane === "manual" ? <>
            <button type="button" disabled={busy} onClick={() => void start({recalculate: true})}>Recalculate</button>
            <button type="button" disabled={busy} onClick={() => void start({useInstalled: answer.token})}>Use installed line</button>
          </> : answer.lane === "failed" ?
            <button type="button" disabled={busy} onClick={() => void start({opponents: 0})}>Start without opponents</button> :
            <button type="submit" className={styles.start} disabled={busy || !cars || saving || saveFailed || waitingForGrid}>
              {saving ? "Saving …" : "Start driving"}
            </button>}
        </footer>
      </form>
    </dialog>, document.body);
}
