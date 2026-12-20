import {useEffect, useRef, useState, type ReactNode} from "react";
import {createPortal} from "react-dom";
import {get} from "../api";
import {fmtSize} from "../format";
import type {RadioDrive} from "../hooks/usePlay";
import {useStored} from "../hooks/useStored";
import {DEFAULT_LANES, DEFAULT_LENGTH, ELEVATION_PROFILES, KIND_LABELS, LAYOUTS, LENGTH_LABELS, lanesLabel, legacyLanes, lengthPercent, settingLabel} from "../musicSettings";
import type {BestLap, BuildStatus, ElevationProfile, MusicLayout as Layout, SongChoice, SongDrive} from "../types";
import {CarSelect, usePlayCar} from "./CarSelect";
import {OptionSwitch} from "./OptionSwitch";
import {MusicIcon} from "./icons";
import styles from "./MusicPane.module.css";

interface LayoutInfo {setting: string; design?: string; profile?: ElevationProfile; curviness?: number; world?: string | null; length_m?: number; lanes?: number | null; mixed_lanes?: boolean; generate_ai_line?: boolean;
                      built?: number; kn5_bytes?: number; best_lap?: BestLap}
type Variants = Partial<Record<string, Partial<Record<Layout, LayoutInfo & {name: string}>>>>;
interface Song {variants?: Variants; planet?: string; id: string; title: string; duration?: number; bpm?: number; track?: string; circuit?: string; route_info?: LayoutInfo; circuit_info?: LayoutInfo}
const designs = ["Alien", "Alpine", "City", "Desert", "Ice", "Jungle", "Lava", "Ocean", "Space"];
const layouts = LAYOUTS.map(([key]) => key);
const fewest = 2, most = 6;
const maxLength = 500;

/** Mark the layout default below the slider and let the driver restore it. */
function DefaultScale({name, min, max, value, disabled, reset}: {
  name: "length" | "lanes" | "curviness"; min: number; max: number; value: number; disabled: boolean; reset: () => void;
}) {
  const unit = name === "lanes" ? "" : "%";
  const label = `Reset ${name} to default`;
  return <div className={styles.scale}>
    <span aria-hidden="true">{name === "curviness" ? "Smooth" : value !== min && min + unit}</span>
    <div className={styles.ticks}>
      <button type="button" className={styles.defaultMark} style={{left: `${100 * (value - min) / (max - min)}%`}}
              disabled={disabled} onClick={reset} title={`${label} (${value}${unit})`} aria-label={label}>Default</button>
    </div>
    <span aria-hidden="true">{name === "curviness" ? "Technical" : max + unit}</span>
  </div>;
}

/** Layouts in the catalogue, including tracks saved before variants existed. Pure. */
function installedLayouts(song?: Song) {
  return layouts.filter(kind => song?.variants ? song.variants.space?.[kind]?.name : song?.[kind === "route" ? "track" : kind]);
}

function Choices({label, options, value, disabled, change, hint}: {
  label: string; options: ReadonlyArray<readonly [string, string]>; value: string;
  disabled: boolean; change: (value: string) => void;
  /** What the chosen option means. */
  hint?: string;
}) {
  return <fieldset className={styles.choices} disabled={disabled}>
    <legend>{label}</legend>
    <div className={styles.segments}>
      {options.map(([key, text]) => <label key={key} className={styles.segment}>
        <input type="radio" name={label} value={key} checked={value === key} onChange={() => change(key)} />
        <span>{text}</span>
      </label>)}
    </div>
    {hint && <p className={styles.hint}>{hint}</p>}
  </fieldset>;
}

interface Props {
  view: HTMLElement | null;
  /** The details column, and what stands in it for the choice; ownJob: the build shown by status is of this choice. */
  detailsHost: HTMLElement | null;
  details: (choice: SongChoice | undefined, ownJob: boolean) => ReactNode;
  status: BuildStatus;
  busy: boolean;
  acOk: boolean;
  starting: boolean;
  build: (request: {song_id: string; kind: Layout; design: string; profile?: ElevationProfile; curviness?: number; setting: string; lanes: number; mixed_lanes: boolean; generate_ai_line: boolean}) => Promise<string | null>;
  stop: () => Promise<void>;
  play: (name: string, song: SongDrive) => void;
  driveRadio: (live: RadioDrive, car?: string) => void;
  /** Deletes an installed track once the driver confirms; whether it is gone. */
  remove: (name: string, title: string) => Promise<boolean>;
  playback: string;
  setPlayback: (value: string) => void;
  balance: number;
  setBalance: (value: string) => void;
  openSettings: () => void;
}

/** The installed stage's outline against the starfield. */
function Stage({song, installed, length, setting, kind, design}: {
  kind: Layout; song?: Song; installed?: string; length?: number; setting?: string; design: string;
}) {
  const [missingMap, setMissingMap] = useState(false);
  const caption = [KIND_LABELS[kind], designs.find(label => label.toLowerCase() === design),
    length && fmtSize({area_m: null, length_m: length}), settingLabel(kind, setting), missingMap && "Layout unavailable"]
    .filter(Boolean).join(" · ");
  return <section className={styles.stage} aria-label="Music track layout">
    <div className={styles.art}>
      {installed && song && !missingMap
        ? <img src={`/api/music/map?song_id=${encodeURIComponent(song.id)}&kind=${kind}&track=${encodeURIComponent(installed)}`} alt={`${song.title} track layout`} onError={() => setMissingMap(true)} />
        : <div className={styles.record} aria-hidden="true"><MusicIcon /></div>}
    </div>
    <div className={styles.caption}>
      {song && <h2>{song.title}</h2>}
      <p>{installed ? caption
        : song ? "Generate this track to see its layout." : "Choose a song to generate a track."}</p>
    </div>
  </section>;
}

const tabs = ["Single", "Mixtape", "Radio"] as const;
const tabStatus = {Single: "", Mixtape: "Coming soon", Radio: "Experimental · WIP"};
const stations = [
  {id: "sunshine", title: "Sunshine Live", country: "Germany"},
  {id: "ilove", title: "I Love Radio", country: "Germany"},
  {id: "dance", title: "I Love 2 Dance", country: "Germany"},
  {id: "hardstyle", title: "I Love Hardstyle", country: "Germany"},
  {id: "bass", title: "I Love Bass", country: "Germany"},
  {id: "hiphop", title: "I Love Hip Hop", country: "Germany"},
  {id: "rock", title: "Rock Antenne", country: "Germany"},
  {id: "oe3", title: "Ö3", country: "Austria"},
  {id: "fm4", title: "FM4", country: "Austria"},
  {id: "nts", title: "NTS 1", country: "UK"},
  {id: "nts2", title: "NTS 2", country: "UK"},
  {id: "paradise", title: "Radio Paradise", country: "USA"},
  {id: "groovesalad", title: "SomaFM Groove Salad", country: "USA"},
  {id: "australia", title: "Massive Dance Radio", country: "Australia"},
  {id: "nowyswiat", title: "Radio Nowy Świat", country: "Poland"},
  {id: "fip", title: "FIP", country: "France"},
  {id: "fiprock", title: "FIP Rock", country: "France"},
  {id: "3fm", title: "NPO 3FM", country: "Netherlands"},
];

function disconnectRadio(audio: HTMLAudioElement | null) {
  if (!audio?.hasAttribute("src")) return;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
}

function RadioPane({view, driveRadio, disabled, acOk, openSettings, balance, setBalance}: {
  view: HTMLElement | null; driveRadio: Props["driveRadio"]; disabled: boolean; acOk: boolean;
  openSettings: () => void; balance: number; setBalance: Props["setBalance"];
}) {
  const [selected, select] = useStored<string>("map2lap.radioStation", "sunshine", stations.map(item => item.id));
  const station = stations.find(item => item.id === selected) ?? stations[0];
  const choice = usePlayCar();
  const preview = useRef<HTMLAudioElement>(null);
  const [listening, setListening] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    const audio = preview.current;
    return () => disconnectRadio(audio);
  }, []);
  const stop = () => {
    disconnectRadio(preview.current);
    setListening(false);
    setUnavailable(false);
  };
  const listen = () => {
    const audio = preview.current;
    if (!audio) return;
    setUnavailable(false);
    setListening(true);
    audio.src = `/api/music/radio/${station.id}`;
    void audio.play().catch(error => {
      if (error.name !== "AbortError" && audio === preview.current && audio.hasAttribute("src")) {
        stop();
        setUnavailable(true);
      }
    });
  };
  return <>
    <div className="field">
      <label className="label-row" htmlFor="radio-station">Station</label>
      <div className={styles.station}>
        <select id="radio-station" value={station.id} onChange={event => { stop(); select(event.target.value); }}>
          {stations.map(item => <option value={item.id} key={item.id}>{item.title} · {item.country}</option>)}
        </select>
        <button type="button" onClick={listening ? stop : listen}>
          <span aria-hidden="true">{listening ? "■" : "▶"}</span> {listening ? "Stop" : "Play"}
        </button>
      </div>
      <audio ref={preview} preload="none" onEnded={stop} onError={() => { stop(); setUnavailable(true); }} />
      {unavailable && <p className={styles.note} role="alert">Preview unavailable. Try another station.</p>}
    </div>
    <div className={styles.lengthControl}>
      <label className="label-row" htmlFor="radio-balance">Audio balance</label>
      <input id="radio-balance" type="range" min={0} max={100} value={balance} onChange={event => setBalance(event.target.value)} />
      <div className={styles.scale}><span>Game audio</span><span>Radio</span></div>
    </div>
    <div className="field">
      <label className="field">
        <span className="label-row">Car</span>
        <CarSelect {...choice} />
      </label>
      {choice.loadError && <p className={styles.note} role="alert">Cars could not be loaded. Try again in Play.</p>}
    </div>
    <div className={styles.actions}>
      <button className={`${styles.primary} ${styles.setup}`} type="button" disabled={disabled}
              onClick={() => { stop(); if (acOk) driveRadio({station: station.id}, choice.cars ? choice.car : undefined); else openSettings(); }}>Drive radio</button>
    </div>
    {view && createPortal(<section className={styles.stage} aria-label="Radio preview">
      <div className={styles.art} aria-hidden="true">
        <svg className={styles.airwaves} viewBox="0 0 360 160" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round">
          {Array.from({length: 51}, (_, i) => {
            const h = 2 + (1 - Math.abs(i-25)/26) * (18 + 52 * Math.abs(Math.sin(i*1.72) * Math.cos(i*.47)));
            return <path key={i} d={`M${5+i*7},${80-h}v${2*h}`} />;
          })}
        </svg>
      </div>
      <div className={styles.caption}>
        <h2>{station.title}</h2><p>{station.country}</p>
      </div>
    </section>, view)}
  </>;
}

/** Choose or import a song and generate, inspect or drive its installed stage. */
export function MusicPane({view, detailsHost, details, status, busy, acOk, starting, build, stop, play, driveRadio, remove, playback, setPlayback, balance, setBalance, openSettings}: Props) {
  const [tab, setTab] = useState<typeof tabs[number]>("Single");
  const [songs, setSongs] = useState<Song[]>([]);
  const [choice, setChoice] = useStored<string>("map2lap.musicSong", "");
  const [choiceKind, setKind] = useStored<Layout>("map2lap.musicLayout", "route", layouts);
  // Changes to the shown track that are not built yet. Choosing another track drops them.
  const [draft, setDraft] = useState<{design?: string; profile?: ElevationProfile; curviness?: number; setting?: string; lanes?: number; mixed?: boolean; aiLine?: boolean}>({});
  const [catalogue, setCatalogue] = useState<"loading" | "ready" | "failed">("loading");
  const [reload, setReload] = useState(0);
  const [pending, setPending] = useState<"import" | "build" | null>(null);
  const [error, setError] = useState("");
  const [refused, setRefused] = useState("");      // (the choice the server would not build: its reason is in status)
  const input = useRef<HTMLInputElement>(null);
  const jobSong = status.plan?.music_song_id;
  const song = songs.find(item => item.id === (busy && jobSong ? jobSong : choice)) ?? songs[0];
  const completed = status.state === "done" && jobSong ? status.result : null;
  const kind = busy && jobSong ? status.plan?.music_kind ?? "route" : choiceKind;
  const result = jobSong === song?.id && completed?.kind === kind ? completed : null;
  const variant = song?.variants?.space?.[kind];
  const legacy = !song?.variants;
  const info = variant ?? (legacy ? song?.[`${kind}_info`] : undefined);
  const installed = result?.name ?? variant?.name ?? (legacy ? song?.[kind === "route" ? "track" : kind] : undefined);
  const hasTrack = !!installed || installedLayouts(song).length > 0;
  const installedSetting = lengthPercent(kind, result ? status.plan?.music_setting ?? info?.setting : info?.setting);
  const defaultDesign = kind === "circuit" ? song?.planet ?? "desert" : "space";
  // Older builds stored "auto" alongside the world actually installed.
  const savedDesign = info?.world ?? (info?.design === "auto" ? undefined : info?.design);
  const jobDesign = status.plan?.music_design;
  const plannedDesign = jobDesign && jobDesign !== "auto" ? jobDesign : defaultDesign;
  const installedDesign = result ? plannedDesign : savedDesign ?? defaultDesign;
  const design = busy && jobSong ? plannedDesign : draft.design ?? installedDesign;
  const plannedProfile = status.plan?.music_profile ?? "mountain";
  const installedProfile = result ? plannedProfile : info?.profile ?? "mountain";
  const profile = kind !== "route" ? undefined : busy && jobSong ? plannedProfile : draft.profile ?? installedProfile;
  const plannedCurviness = status.plan?.music_curviness ?? 100;
  const installedCurviness = result ? plannedCurviness : info?.curviness ?? 100;
  const curviness = busy && jobSong ? plannedCurviness : draft.curviness ?? installedCurviness;
  const lengthLabel = LENGTH_LABELS[kind];
  const defaultLength = DEFAULT_LENGTH[kind];
  const setting = busy && jobSong && status.plan?.music_setting ? status.plan.music_setting
    : draft.setting ?? installedSetting ?? String(defaultLength);
  const usual = DEFAULT_LANES[kind];
  const installedLanes = (result ? status.plan?.music_lanes : info?.lanes) ?? (installed ? legacyLanes(kind) : usual);
  const lanes = busy && jobSong ? status.plan?.music_lanes ?? usual : draft.lanes ?? installedLanes;
  const installedMixed = (result ? status.plan?.music_mixed_lanes : info?.mixed_lanes) ?? false;
  const mixed = busy && jobSong ? !!status.plan?.music_mixed_lanes : draft.mixed ?? installedMixed;
  const jobAiLine = status.plan?.options?.generate_ai_line ?? true;
  const installedAiLine = result ? jobAiLine : info?.generate_ai_line ?? true;
  const aiLine = busy && jobSong ? jobAiLine : draft.aiLine ?? installedAiLine;
  const changed = !!installed && ((!!installedSetting && installedSetting !== setting)
    || curviness !== installedCurviness
    || (profile !== undefined && profile !== installedProfile)
    || installedDesign !== design || installedLanes !== lanes || installedMixed !== mixed || installedAiLine !== aiLine);
  const installedLength = result?.length_m ?? info?.length_m;
  const estimate = setting !== installedSetting && installedSetting && installedLength
    ? installedLength * Number(setting) / Number(installedSetting) : undefined;

  useEffect(() => {
    const controller = new AbortController();
    void get<{songs?: Song[]}>("/api/music/songs", controller.signal).then(data => {
      if (controller.signal.aborted) return;
      if (Array.isArray(data?.songs)) {
        setSongs(data.songs);
        setCatalogue("ready");
      } else setCatalogue("failed");
    });
    return () => controller.abort();
  }, [reload, completed?.name]);

  useEffect(() => {
    const refresh = () => setReload(value => value + 1);      // Best times may have been saved while AC had focus.
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);

  const chooseSong = (id: string) => {
    const saved = installedLayouts(songs.find(item => item.id === id));
    if (saved.length === 1) setKind(saved[0]);
    setChoice(id);
    setDraft({});
    setError("");
  };

  const upload = async (file: File) => {
    setPending("import");
    setError("");
    try {
      const response = await fetch(`/api/music/upload?name=${encodeURIComponent(file.name)}`, {
        method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: file,
      });
      const data: {song?: Song; error?: string} = await response.json();
      const added = data.song;
      if (!response.ok || !added) throw new Error(data.error || "Could not import this song.");
      setSongs(old => old.some(item => item.id === added.id) ? old : [...old, added]);
      chooseSong(added.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setPending(null);
    }
  };

  const settings = {kind, design, profile, curviness, setting, lanes, mixed_lanes: mixed, generate_ai_line: aiLine};
  const choiceKey = JSON.stringify([song?.id, settings]);
  const generate = async () => {
    if (!song) return;
    setError("");
    setPending("build");
    try {
      const failure = await build({song_id: song.id, ...settings});
      setRefused(failure ? choiceKey : "");
    } finally { setPending(null); }
  };

  const removeTrack = async (name: string, title: string) => {
    if (!await remove(name, title)) return;
    setDraft({});
    setReload(value => value + 1);
  };

  const balanceLabel = playback === "off" ? "Game only" : balance === 50 ? "Center" : `${Math.abs(balance - 50) * 2}% toward ${balance < 50 ? "game" : "music"}`;
  const locked = busy || !!pending || catalogue === "loading";
  const ownBuild = !!jobSong && jobSong === song?.id && kind === (status.plan?.music_kind ?? "route");
  const playable = !!installed && !changed;
  const plan = status.plan;
  const refusal = status.state === "error" && !plan && refused === choiceKey;
  const ownJob = refusal || !!jobSong && jobSong === song?.id && plan?.music_kind === kind
    && plannedCurviness === curviness
    && (profile === undefined || plannedProfile === profile)
    && plannedDesign === design && plan.music_setting === setting && (plan.music_lanes ?? usual) === lanes && !!plan.music_mixed_lanes === mixed && jobAiLine === aiLine;
  // The built track's own facts say nothing about a track with other settings.
  const facts = changed ? {} : {built: info?.built, length_m: installedLength, kn5_bytes: info?.kn5_bytes, best_lap: info?.best_lap};
  const picked: SongChoice | undefined = song && {title: song.title, duration: song.duration, bpm: song.bpm, ...settings,
    state: !installed ? "new" : changed ? "changed" : "built", ...facts};

  const tabBar = <div role="tablist" aria-label="Music mode" className={styles.segments}>
    {tabs.map((name, i) => <button key={name} type="button" role="tab" id={`music-tab-${name}`} aria-controls="music-panel"
      aria-label={name} aria-description={tabStatus[name] || undefined}
      className={styles.mode} aria-selected={tab === name} tabIndex={tab === name ? 0 : -1} onClick={() => setTab(name)}
      onKeyDown={event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        const next = tabs[(i + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        setTab(next);
        document.getElementById(`music-tab-${next}`)?.focus();
      }}>
      {name}
      {tabStatus[name] && <small>{tabStatus[name]}</small>}
    </button>)}
  </div>;
  const panel = {role: "tabpanel", id: "music-panel", "aria-labelledby": `music-tab-${tab}`, className: styles.panel};
  if (tab !== "Single") return <section className={styles.controls} aria-label="Music tracks">
    {tabBar}
    <div {...panel}>{tab === "Radio" && <RadioPane view={view} driveRadio={driveRadio} disabled={busy || starting || !!pending}
      acOk={acOk} openSettings={openSettings} balance={balance} setBalance={setBalance} />}</div>
  </section>;
  return <>
    <section className={styles.controls} aria-label="Music tracks">
      {tabBar}
      <div {...panel}>
      <div className="field">
        <div className={styles.songRow}>
          <label className="label-row" htmlFor="music-song">Song</label>
          <button type="button" className={styles.importSong} disabled={locked} onClick={() => input.current?.click()}
                  title="Import MP3, OGG, WAV or FLAC">{pending === "import" ? "Importing …" : "Import song…"}</button>
        </div>
        <select id="music-song" value={song?.id ?? ""} disabled={locked || !songs.length}
                onChange={event => chooseSong(event.target.value)}>
          {!songs.length && <option value="">{catalogue === "loading" ? "Loading songs …" : "No songs available"}</option>}
          {songs.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
        {error && <p className={styles.note} role="alert">{error}</p>}
        <input ref={input} hidden type="file" aria-label="Import song" accept=".mp3,.ogg,.wav,.flac" onChange={event => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void upload(file);
        }} />
      </div>
      <div className="field">
        <label className="label-row" htmlFor="music-layout">Layout</label>
        <select id="music-layout" value={kind} disabled={locked} aria-describedby="music-layout-hint"
                onChange={event => { setKind(event.target.value as Layout); setDraft({}); setError(""); }}>
          {LAYOUTS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <p id="music-layout-hint" className={styles.hint}>{LAYOUTS.find(([key]) => key === kind)?.[2]}</p>
      </div>
      {profile && <div className="field">
        <label className="label-row" htmlFor="music-profile">Elevation profile</label>
        <select id="music-profile" value={profile} disabled={locked || !song} aria-describedby="music-profile-hint"
                onChange={event => setDraft({...draft, profile: event.target.value as ElevationProfile})}>
          {Object.entries(ELEVATION_PROFILES).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
        </select>
        <p id="music-profile-hint" className={styles.hint}>{ELEVATION_PROFILES[profile].hint}</p>
      </div>}
      <div className="field">
        <label className="label-row" htmlFor="music-design">Design</label>
        <select id="music-design" value={design} disabled={locked || !song}
                onChange={event => setDraft({...draft, design: event.target.value})}>
          {designs.map(label => <option key={label} value={label.toLowerCase()}>{label}</option>)}
        </select>
      </div>
      <section className={styles.buildOptions} aria-labelledby="music-build-options">
        <h2 id="music-build-options" className={styles.heading}>Build options</h2>
        <div className={styles.lengthControl}>
          <div className={styles.songRow}>
            <label className="label-row" htmlFor="music-length">{lengthLabel}</label>
            <span className={styles.readout}>{estimate && <small>≈ {fmtSize({area_m: null, length_m: estimate})} · </small>}{setting}%</span>
          </div>
          <input id="music-length" type="range" min={100} max={maxLength} step={1} value={setting}
                 aria-valuetext={setting + "%"} disabled={locked} onChange={event => setDraft({...draft, setting: event.target.value})} />
          <DefaultScale name="length" min={100} max={maxLength} value={defaultLength} disabled={locked}
                        reset={() => setDraft({...draft, setting: String(defaultLength)})} />
        </div>
        <div className={styles.lengthControl}>
          <div className={styles.songRow}>
            <label className="label-row" htmlFor="music-curviness">Curviness</label>
            <span className={styles.readout}>{curviness}%</span>
          </div>
          <input id="music-curviness" type="range" min={50} max={150} step={1} value={curviness}
                 aria-valuetext={curviness + "%"} aria-description="Lower for smoother bends, higher for more turns."
                 disabled={locked || !song} onChange={event => setDraft({...draft, curviness: Number(event.target.value)})} />
          <DefaultScale name="curviness" min={50} max={150} value={100} disabled={locked || !song}
                        reset={() => setDraft({...draft, curviness: 100})} />
        </div>
        <div className={styles.lengthControl}>
          <div className={styles.songRow}>
            <label className="label-row" htmlFor="music-lanes">Lanes</label>
            <span className={styles.readout}>{lanesLabel(lanes, mixed)}</span>
          </div>
          <input id="music-lanes" type="range" min={fewest} max={most} step={1} value={lanes}
                 aria-valuetext={`${lanes} lanes`} disabled={locked || !song}
                 onChange={event => setDraft({...draft, lanes: Number(event.target.value)})} />
          <DefaultScale name="lanes" min={fewest} max={most} value={usual} disabled={locked || !song}
                        reset={() => setDraft({...draft, lanes: usual})} />
        </div>
        <div className={styles.toggle}>
          <span>Mixed lanes<small id="music-lanes-hint">The number of lanes changes along the track.</small></span>
          <OptionSwitch label="Mixed lanes" description="music-lanes-hint" checked={mixed} disabled={locked || !song}
                        onToggle={() => setDraft({...draft, mixed: !mixed})} />
        </div>
        <div className={styles.toggle}>
          <span>AI line<small id="music-ai-line-hint">Generate a racing line for AI opponents.</small></span>
          <OptionSwitch label="AI line" description="music-ai-line-hint" checked={aiLine} disabled={locked || !song}
                        onToggle={() => setDraft({...draft, aiLine: !aiLine})} />
        </div>
      </section>
      <Choices label="Playback" options={[["off", "Off"], ["loop", "Loop song"], ["shuffle", "Shuffle"]]}
               value={playback} disabled={false} change={setPlayback}
               hint={playback === "off" ? "Game audio only. Your balance is saved."
                 : songs.length < 2 ? "Add another song to shuffle." : "Shuffle starts with this song, then picks another from your library."} />
      <div className={styles.lengthControl}>
        <div className={styles.songRow}>
          <label className="label-row" htmlFor="music-balance">Audio balance</label>
          <span className={styles.readout}>{balanceLabel}</span>
        </div>
        <input id="music-balance" type="range" min={0} max={100} disabled={playback === "off"}
               value={playback === "off" ? 0 : balance} aria-valuetext={balanceLabel}
               onChange={event => setBalance(event.target.value)} />
        <div className={styles.scale} aria-hidden="true"><span>Game audio</span><span>Music</span></div>
      </div>
      {catalogue === "failed" && <button className="add-stop" type="button" onClick={() => setReload(value => value + 1)}>Retry loading songs</button>}
      {hasTrack && !playable && <p className={styles.hint}>Regenerating replaces this song’s previous track after a successful build.</p>}
      <div className={styles.actions}>
        {!acOk && <button type="button" className={styles.setup} onClick={openSettings}>Choose Assetto Corsa folder</button>}
        {busy && ownBuild ? <button type="button" disabled={status.state === "stopping"} onClick={() => void stop()}>Stop build</button>
          : <button type="button" className={playable ? undefined : styles.primary} disabled={!song || locked || !acOk}
                    title={busy && !ownBuild ? "Another track is building." : undefined}
                    onClick={() => void generate()}>{hasTrack ? "Regenerate track" : "Generate track"}</button>}
        <button type="button" className={playable ? styles.primary : undefined} disabled={!playable || !acOk || locked || starting}
                onClick={() => { if (playable) play(installed, {kind, lanes, mixed_lanes: mixed, world: installedDesign}); }}>{starting ? "Starting …" : "Play"}</button>
        {installed && song && <button type="button" className={styles.delete} disabled={locked || starting}
                onClick={() => void removeTrack(installed, `${song.title} · ${KIND_LABELS[kind]}`)}>Delete track</button>}
      </div>
      </div>
    </section>
    {view && createPortal(<Stage kind={kind} key={`${song?.id}:${installed ?? ""}`} song={song} installed={installed}
                                design={installedDesign} length={installedLength} setting={installedSetting} />, view)}
    {detailsHost && createPortal(details(picked, ownJob), detailsHost)}
  </>;
}
