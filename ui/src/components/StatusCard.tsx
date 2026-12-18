import {useId, useLayoutEffect, useRef, type ReactNode} from "react";
import {buildOptionRows, fmtBytes, fmtDate, fmtLap, fmtSize, fmtTime} from "../format";
import {MAX_KM, type Selection} from "../hooks/useNewTrack";
import type {BestLap, BuildOptions, BuildStatus, KunosTrack, Mode, MusicKind, MusicTrack, Progress as BuildProgress, SongChoice, Tab, Track, TrackGroup} from "../types";
import {ELEVATION_PROFILES, KIND_LABELS, LENGTH_LABELS, lanesLabel, legacyLanes, musicTiming, settingLabel} from "../musicSettings";
import {CodeField} from "./CodeField";
import {TickIcon} from "./icons";
import styles from "./StatusCard.module.css";

const ROAD_PHASES = {route: "Calculating route", download: "Downloading map data",
                                        tiles: "Building road tiles",
                                        scenery: "Terrain, trees & buildings", distant: "Distant terrain",
                                        kn5: "Writing track file", ai_line: "Generating AI line …", clean: "Cleaning up"};
const SONG_PHASES = {song_road: "Laying out road", song_scenery: "Scenery & pit lane", song_files: "Writing track file",
                     ai_line: ROAD_PHASES.ai_line, install: "Installing in Assetto Corsa"};
const PHASES: Record<string, string> = {...ROAD_PHASES, ...SONG_PHASES};
const SONG_STEPS = Object.keys(SONG_PHASES);
const ROUTE_STEPS = Object.keys(ROAD_PHASES);
const AREA_STEPS = ROUTE_STEPS.filter(phase => phase !== "route" && phase !== "ai_line");

const BADGES = {run: styles.run, ok: styles.ok, bad: styles.bad, warn: styles.warn, "": ""};

interface Shown {
  badge: [string, "run" | "ok" | "bad" | "warn" | ""];
  time?: string;
  body: ReactNode;
}

/** The download step's " · 3.2 MB downloaded" (" · from the cache" while nothing came over the net), else "". */
function fetched(p: BuildProgress) {
  if (p.downloaded === undefined || !p.done) return "";
  if (!p.downloaded) return " · from the cache";
  return ` · ${Math.max(.1, p.downloaded / 1e6).toFixed(p.downloaded < 1e7 ? 1 : 0)} MB downloaded`;
}

function Progress({status}: {status: BuildStatus}) {
  const p = status.progress;
  const part = p?.total ? p.done / p.total : null;
  const note = p?.total ? `${p.done} / ${p.total} ${p.phase === "tiles" || p.phase === "download" ? "tiles" : "parts"}${fetched(p)}`
    : " ";
  return (
    <>
      <div className={styles.phase} data-testid="build-phase">
        {p ? PHASES[p.phase] ?? p.phase : "Starting build"}
        {p?.steps && <span>step {p.step} of {p.steps}</span>}
      </div>
      <div className={`${styles.bar}${part === null ? ` ${styles.indet}` : ""}`}><i style={{width: `${part === null ? 30 : (100 * part).toFixed(1)}%`}} /></div>
      <p data-testid="build-progress-note" className="small muted">{note}</p>
    </>
  );
}

function Stat({label, value}: {label: string; value: string | number}) {
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

const big = (title: ReactNode, note: ReactNode) => (
  <><div className={styles.big}>{title}</div><p className="small muted">{note}</p></>
);

function OptionsSummary({options, width, area = false}: {options: Partial<BuildOptions>; width?: number; area?: boolean}) {
  return <dl className={styles.stats}>
    {width != null && <Stat label="Corridor" value={`±${Math.round(width)} m`} />}
    {buildOptionRows(options, area).map(([label, value]) => <Stat key={label} label={label} value={value} />)}
  </dl>;
}

function BuildSteps({phases, status, generateAiLine}: {phases: string[]; status?: BuildStatus; generateAiLine?: boolean}) {
  const current = phases.indexOf(status?.progress?.phase ?? "");
  const active = status?.state;
  return <ol className={styles.steps} aria-label="Build steps">
    {phases.map((phase, i) => {
      const skipped = phase === "ai_line" && generateAiLine === false;
      const failedLine = phase === "ai_line" && active === "done" && status?.result?.ai_line === false;
      const state = skipped ? "Skipped" : failedLine ? "Failed" : active === "done" || i < current ? "Complete" : i !== current ? "Waiting"
        : active === "stopped" ? "Stopped" : active === "error" ? "Failed" : active === "stopping" ? "Stopping" : "Running";
      const label = PHASES[phase]?.replace(" …", "") ?? phase;
      return <li key={phase} data-state={state} title={state} aria-label={`${label}, ${state}`} aria-current={state === "Running" ? "step" : undefined}>
        <span className={styles.marker} aria-hidden="true">{(state === "Complete" || skipped) && <TickIcon />}</span>
        {label}{skipped && <span>Skipped</span>}
      </li>;
    })}
  </ol>;
}

function BestLapSummary({best, label}: {best?: BestLap; label: string}) {
  return <div className={styles.best}>
    <div><span>{label}</span><strong>{best ? fmtLap(best.time_ms) : "—"}</strong></div>
    {best && <p>{best.car}</p>}
  </div>;
}

function TrackTimes({stage, circuit, best}: {stage?: boolean; circuit: boolean; best?: BestLap}) {
  if (stage) return <BestLapSummary best={best} label="Best gate-to-gate time" />;
  return (circuit || best) && <BestLapSummary best={best} label="Best lap" />;
}

/** A song track's layout and size, and its song where the analysis is known. */
function SongStats({song: m}: {song: Omit<SongChoice, "title" | "state" | "lanes" | "mixed_lanes"> & {lanes?: number | null; mixed_lanes?: boolean}}) {
  const setting = settingLabel(m.kind, m.setting);
  return <dl className={styles.stats}>
    <Stat label="Type" value={KIND_LABELS[m.kind]} />
    {m.kind === "route" && <Stat label="Elevation" value={ELEVATION_PROFILES[m.profile ?? "mountain"].label} />}
    {m.length_m != null && <Stat label="Length" value={fmtSize({area_m: null, length_m: m.length_m})} />}
    {setting && <Stat label={LENGTH_LABELS[m.kind]} value={setting} />}
    {m.kind !== "highway" && <Stat label="Curviness" value={`${m.curviness ?? 100}%`} />}
    <Stat label="Lanes" value={lanesLabel(m.lanes ?? legacyLanes(m.kind), !!m.mixed_lanes)} />
    {m.duration != null && <Stat label="Song" value={fmtTime(m.duration)} />}
    {m.bpm != null && <Stat label="Tempo" value={`${Math.round(m.bpm)} BPM`} />}
    {m.kn5_bytes != null && <Stat label="Track file" value={fmtBytes(m.kn5_bytes)} />}
  </dl>;
}

const CHOICE_BADGES: Record<SongChoice["state"], Shown["badge"]> = {
  new: ["Not built", ""], built: ["Song", "ok"], changed: ["Changed", "warn"],
};

/** A picked track's lines. */
function PickedTrack({track: t, version, repair}: {track: Track; version: string; repair?: boolean}) {
  const was = t.version ? `Map2Lap ${t.version}` : "an earlier Map2Lap";
  const built = repair ? (t.edited ? "Its Editor files no longer fit it: delete it and build it again to repair it."
      : "Its Editor files no longer fit it: rebuild it to repair it.")
    : t.edited ? `Built with ${was}, then edited.` : t.outdated ? `Built with ${was}, now ${version}.`
    : t.current_copy ? `Built with ${was}; “${t.current_copy}” is the current build.` : `Built with ${was}, up to date.`;
  return (
    <>
      <h2 className={styles.title}>{t.title}</h2>
      <dl className={styles.stats}>
        <Stat label={t.area ? "Dimensions" : "Length"} value={fmtSize(t)} />
        {t.edited && !t.area && t.width != null && <Stat label="Corridor" value={`±${Math.round(t.width)} m`} />}
        <Stat label="Tiles" value={t.tiles} />
        {!!t.kn5_bytes && <Stat label="Track file" value={fmtBytes(t.kn5_bytes)} />}
      </dl>
      <p className="small muted">{built}</p>
      <TrackTimes stage={t.ab_timing} circuit={t.kind === "circuit"} best={t.best_lap} />
    </>
  );
}

/** A picked official track: its description, version and install state. installing: share downloaded (null while
    unknown) when it is being installed; failed: why the last install of it failed. */
function OfficialTrack({track: t, installing, failed}: {track: Track; installing?: number | null; failed?: string | null}) {
  const o = t.official!;
  const installed = o.installed_version != null;
  const versions = !installed ? `Version ${o.version}.` : o.update ? `Version ${o.installed_version} installed; version ${o.version} is out.`
    : `Version ${o.installed_version}, installed in Assetto Corsa.`;
  return (
    <>
      <h2 className={styles.title}>{t.title}</h2>
      {o.description && <p className={styles.description}>{o.description}</p>}
      <dl className={styles.stats}>
        {(t.area_m || t.length_m > 0) && <Stat label={t.area_m ? "Dimensions" : "Length"} value={fmtSize(t)} />}
        {t.tiles != null && <Stat label="Tiles" value={t.tiles} />}
        {installed && !!t.kn5_bytes && <Stat label="Track file" value={fmtBytes(t.kn5_bytes)} />}
        {(!installed || o.update) && !!o.download_bytes && <Stat label="Download" value={fmtBytes(o.download_bytes)} />}
      </dl>
      <p className="small muted">{versions}</p>
      {installing !== undefined && <>
        <div className={`${styles.bar}${installing === null ? ` ${styles.indet}` : ""}`}><i style={{width: `${installing === null ? 30 : (100 * installing).toFixed(1)}%`}} /></div>
        <p className="small muted">{installing === null ? "Starting download …" : `Downloading … ${Math.floor(100 * installing)} %`}</p>
      </>}
      {failed && <p className={styles.err}>{failed}</p>}
      {installed && <TrackTimes stage={t.ab_timing} circuit={t.kind === "circuit"} best={t.best_lap} />}
    </>
  );
}

/** What the card shows: a build's progress or result, the picked track, or what is selected. Pure. */
function shownOf(a: {status: BuildStatus; showResult: boolean; tab: Tab; mode: Mode; group: TrackGroup; picked: Track | undefined; kunos?: KunosTrack; song?: MusicTrack; choice?: SongChoice;
                     title: string; installed: Track | undefined; selection: Selection | null; width: number;
                     options: BuildOptions; hasTracks: boolean; version: string; repair?: boolean;
                     officialInstalling?: number | null; officialFailed?: string | null;
                     playButton: (name: string, kind?: Mode | MusicKind, abTiming?: boolean) => ReactNode}): Shown {
  const {status: s, picked: t, selection: sel} = a;
  const circuit = a.mode === "circuit";
  const pinMode = circuit ? "Circuit" : "Route";
  if (s.state === "running" || s.state === "stopping") {
    return {badge: [s.state === "stopping" ? "Stopping" : "Building", "run"], time: fmtTime(s.elapsed), body: <>
      {s.plan?.title && <h2 className={styles.title}>{s.plan.title}</h2>}
      <Progress status={s} />
    </>};
  }
  if (a.showResult && s.state === "done" && s.result) {
    const r = s.result;
    const abTiming = a.installed?.ab_timing ?? r.ab_timing;
    return {badge: ["Done", "ok"], time: fmtTime(r.seconds), body: (
      <>
        <h2 className={styles.title}>{a.installed?.title ?? r.title ?? r.name}</h2>
        {a.choice ? <SongStats song={{...a.choice, length_m: r.length_m, kn5_bytes: r.kn5_bytes}} /> : <dl className={styles.stats}>
          <Stat label={r.area_m ? "Dimensions" : "Length"} value={fmtSize(r)} />
          {!s.plan && a.installed?.width != null && <Stat label="Corridor" value={`±${Math.round(a.installed.width)} m`} />}
          {!s.plan?.music_song_id && <Stat label="Tiles" value={r.tiles} />}
          <Stat label="Track file" value={fmtBytes(r.kn5_bytes)} />
        </dl>}
        <TrackTimes stage={abTiming} circuit={r.kind === "circuit" || r.kind === "highway"} best={a.installed?.best_lap ?? a.choice?.best_lap} />
        <div className={styles.foot}><p className="small muted">Installed in Assetto Corsa.</p>{a.playButton(r.name, r.kind, abTiming)}</div>
      </>)};
  }
  if (a.showResult && s.state === "error") {
    return {badge: ["Error", "bad"], time: fmtTime(s.elapsed), body: (
      <><p className={styles.err}>{s.error || "The build failed"}</p>{(s.plan || a.tab !== "music") && <p data-testid="build-error-hint" className="small muted">See the Build log.</p>}</>)};
  }
  if (a.showResult && s.state === "stopped") {
    return {badge: ["Stopped", "bad"], time: fmtTime(s.elapsed),
            body: big("Build stopped", "Nothing half-built was left in Assetto Corsa.")};
  }
  if (a.tab === "music") {
    const m = a.choice;
    return {badge: m ? CHOICE_BADGES[m.state] : ["Ready", ""], time: m?.built ? fmtDate(m.built) : undefined, body: m ? <>
      <h2 className={styles.title}>{m.title}</h2>
      <SongStats song={m} />
      {m.state === "built" && <TrackTimes stage={m.kind === "route"} circuit={musicTiming(m.kind) === "circuit"} best={m.best_lap} />}
    </> : big("Choose a song", "Import one or pick it from the list.")};
  }
  if (a.tab === "mine" && a.group === "kunos") {
    const k = a.kunos;
    return {badge: ["Kunos", ""], body: k ? <>
      <h2 className={styles.title}>{k.title}</h2>
      <dl className={styles.stats}>
        <Stat label="Type" value={k.kind === "route" ? "Route" : "Circuit"} />
        {k.length_m != null && <Stat label="Length" value={fmtSize({area_m: null, length_m: k.length_m})} />}
        {k.region && k.region !== "Unknown region" && <Stat label="Location" value={k.region} />}
        {k.pitboxes != null && <Stat label="Pit boxes" value={k.pitboxes} />}
      </dl>
    </> : big("No layout selected", "")};
  }
  if (a.tab === "mine" && a.group === "songs") {
    const m = a.song;
    return {badge: ["Song", m ? "ok" : ""], time: m && fmtDate(m.built), body: m ? <>
      <h2 className={styles.title}>{m.title}</h2>
      <SongStats song={m} />
      <TrackTimes stage={m.kind === "route"} circuit={musicTiming(m.kind) === "circuit"} best={m.best_lap} />
    </> : big("No song track selected", "")};
  }
  if (t?.official) {
    const o = t.official;
    const badge: Shown["badge"] = o.installed_version == null ? ["Not installed", ""] : o.update ? ["Update available", "warn"] : ["Map2Lap", "ok"];
    return {badge, time: o.published ?? "", body: <OfficialTrack track={t} installing={a.officialInstalling} failed={a.officialFailed} />};
  }
  if (t) {
    const badge: Shown["badge"] = !t.kn5_bytes ? ["No track file", "bad"] : a.repair ? ["Needs rebuild", "warn"] : t.edited ? ["Edited", "ok"]
      : t.outdated ? ["Old version", "warn"] : [t.area ? "Area" : t.kind === "circuit" ? "Circuit" : "Route", "ok"];
    return {badge, time: fmtDate(t.saved ?? t.built), body: <PickedTrack track={t} version={a.version} repair={a.repair} />};
  }
  if (a.tab === "mine") {
    return {badge: ["Ready", ""], body: a.hasTracks ? big("Pick a track", "Choose one from the list.")
      : a.group === "official" ? big("No Map2Lap tracks yet", "")
      : big("No tracks yet", "Tracks you build show up here.")};
  }
  if (sel?.kind === "route") {
    const tooLong = sel.km > MAX_KM;
    return {badge: tooLong ? ["Too long", "bad"] : [pinMode, sel.openCircuit ? "" : "ok"], body: (
      <>
        {a.title && <h2 className={styles.title}>{a.title}</h2>}
        <dl className={styles.stats}>
          <Stat label="Length" value={`${sel.km.toFixed(2)} km`} />
          <Stat label="Corridor" value={`±${a.width} m`} />
        </dl>
        {tooLong && <p className="small muted">At most {MAX_KM} km per track</p>}
        {!sel.ok && <OptionsSummary options={a.options} />}
      </>)};
  }
  if (sel?.kind === "area") {
    return {badge: ["Area", "ok"], body: (
      <>
        {a.title && <h2 className={styles.title}>{a.title}</h2>}
        <dl className={styles.stats}>
          <Stat label="Dimensions" value={`${(sel.w / 1000).toFixed(2)} × ${(sel.h / 1000).toFixed(2)} km`} />
          <Stat label="Area" value={`${(sel.w * sel.h / 1e6).toFixed(1)} km²`} />
          <Stat label="Tiles" value={sel.tiles} />
        </dl>
        {!sel.ok && <OptionsSummary options={a.options} area />}
      </>)};
  }
  if (sel?.kind === "msg") {
    return {badge: sel.bad ? ["Error", "bad"] : [pinMode, ""], body: <p className={sel.bad ? styles.err : "muted"}>{sel.text}</p>};
  }
  const ready = a.mode === "area" ? big("Draw an area", "Press and drag on the map.")
    : circuit ? big("Set a circuit", "Click the map for the start, then add pins in driving order.")
    : big("Set a route", "Click the map for the start, then the finish.");
  return {badge: ["Ready", ""], body: ready};
}

/** Play, in the card. */
export function PlayButton({title, disabled, starting, onClick}: {title: string; disabled: boolean; starting: boolean;
                                                                  onClick: () => void}) {
  return (
    <button data-testid="play-track" className={styles.play} title={title} disabled={disabled} onClick={onClick}>
      {starting ? "Starting …" : "▶ Play"}
    </button>
  );
}

/** The picked track's shareable code. */
export function CardCode({code}: {code: string}) {
  const id = useId();
  return (
    <div id="card-code" className={styles.code}>
      <label htmlFor={id}>Track code</label><CodeField id={id} code={code} />
    </div>
  );
}

/** Track details and build status. footer: the picked track's code under it. */
export function StatusCard(props: Parameters<typeof shownOf>[0] & {footer: ReactNode}) {
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const inner = content.current!;
    const card = inner.parentElement!;
    // Measure the content at its own height so a second pin can expand the card while the log follows its edge.
    const observer = new ResizeObserver(([entry]) => {
      card.style.height = `${entry.borderBoxSize[0].blockSize}px`;
    });
    observer.observe(inner, {box: "border-box"});
    return () => observer.disconnect();
  }, []);
  const {badge, time, body} = shownOf(props);
  const {status, picked, selection, installed, choice} = props;
  const music = props.tab === "music";
  const building = status.state === "running" || status.state === "stopping";
  const job = building || (props.showResult && status.state !== "idle");
  const preview = music ? choice && choice.state !== "built" : picked ? !picked.edited && !picked.official : props.tab === "new" && selection?.ok;
  const showPlan = job ? building || status.plan || status.progress || status.result : preview;
  const area = job && status.plan ? !status.plan.phases.includes("route") : job ? status.progress?.steps === AREA_STEPS.length || !!status.result?.area_m || !!installed?.area
    : picked ? !!picked.area : props.mode === "area";
  const options = job ? status.plan?.options ?? installed : props.options;
  const songJob = job ? !!status.plan?.music_song_id : music;
  const generateAiLine = music && !job ? choice?.generate_ai_line : options?.generate_ai_line;
  const phases = (job && status.plan?.phases) || (songJob ? SONG_STEPS : area ? AREA_STEPS : ROUTE_STEPS);
  const corridor = job ? status.plan?.width : picked && !area ? props.width : undefined;
  return (
    <div className={styles.card} data-job={job || undefined} data-testid="status-card">
      <div className={styles.content} ref={content}>
        <div className={styles.top}>
          <span className={`${styles.badge} ${BADGES[badge[1]]}`}>{badge[0]}</span>
          <span className={styles.time}>{time}</span>
        </div>
        <div className={styles.body}>
          {body}
          {showPlan && <div className={styles.plan}>
            {(job || music || props.tab === "new") && <>
              <h3>Build steps</h3>
              <BuildSteps phases={phases} status={job ? status : undefined} generateAiLine={generateAiLine} />
            </>}
            {options && !songJob && <><h3>Build options</h3><OptionsSummary options={options} width={corridor} area={area} /></>}
          </div>}
        </div>
        {props.footer}
      </div>
    </div>
  );
}
