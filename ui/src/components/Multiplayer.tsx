import {lazy, Suspense, useEffect, useRef, useState} from "react";
import {createPortal} from "react-dom";
import {get, post} from "../api";
import {fmtBytes} from "../format";
import shell from "../App.module.css";
import type {Track as InstalledTrack} from "../types";
import {isOn, type LiveRace, type RaceResult} from "./liveRace";
import {LiveRacePanel, RaceGridPanel, RaceResultsPanel, RaceTrackPanel, type RaceFacts, type GridPlace} from "./RacePanels";
import {feedOffline, type Feed} from "./feedState";
import type {Qualified} from "./QualifyingDialog";
import {Seg} from "./Seg";
import {SessionCard} from "./SessionCard";
import {multiplayerNotice, useMultiplayerNotice} from "./multiplayerNotices";
import {SelfHosted, type Member} from "./SelfHosted";
import {LobbyMembers} from "./LobbyMembers";
import {BRIEF_TOAST_MS, toasts, useToasts} from "./toastStore";
import {lobbyActivity, lobbyCount, lobbySession, type LobbySession} from "./lobbySession";
import styles from "./Multiplayer.module.css";

// (the dice need three.js: loaded with the dialog, so the tab itself stays light)
const QualifyingDialog = lazy(() => import("./QualifyingDialog").then(m => ({default: m.QualifyingDialog})));

interface Seat {name: string; roll: number; car?: string}
interface Track extends RaceFacts {track_version: number | null; installed: boolean}
interface Frozen extends RaceFacts {race_id: string; slot: number; car: string; starting_grid?: GridPlace[]}
interface Ticket extends Frozen {installed: boolean; start_at_ms: number; car_installed: boolean; name: string}
/** The latest frozen race, for every viewer, until the next one freezes. */
interface Current extends RaceFacts {
  race_id: string; phase: "loading" | "waiting" | "racing" | "finished" | "failed"; start_at_ms: number | null; countdown_ms?: number;
  /** The classification once the race server reported it; null before. */
  results?: RaceResult[] | null;
}
interface SessionLobby {
  members: Member[]; slots: number;
  id: string; title: string; car: string; kind: string; session?: LobbySession; you: "host" | "member"; starts: number; can_drive: boolean; build_error?: string | null;
}
interface Grid extends Track {
  round_id: string; server_time_ms: number; grid_size: number; driver: string;
  /** The next grid's registration: open while a race runs (it closes a registration time after that race ended),
   * closing at `scheduled_ms`, closed from then until the grid freezes, paused without a schedule. */
  registration: "open" | "closing" | "closed" | "paused"; scheduled_ms: number | null; registration_ms?: number;
  cars: string[]; installed_cars: string[]; entries: Seat[]; entry: Seat | null; join: Ticket | null;
  car_names?: Record<string,string>;
  /** The next grid as it stands, the AI included. */
  starting_grid?: GridPlace[];
  preparing: Frozen | null;
  current: Current | null;
  launch_pending: boolean;
  removed: boolean;
  install_progress: {state: string; id: string | null; done: number; total: number; error: string | null};
}

/** The driver's current starting place, including the AI on this grid. Pure. */
function startingPlace(rows?: GridPlace[], driver?: Seat | null) {
  return rows?.find(row => row.kind === "player" && row.name === driver?.name)?.position;
}

function remaining(ms: number) {
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/** Interpolate the theme's success, warning and error colors at a fraction from green to red. Pure. */
function countdownColor(redFraction: number) {
  const fraction = Math.max(0, Math.min(1, redFraction));
  const [from, to, mix] = fraction <= 0.5
    ? ["--ok", "--warn", fraction * 200] as const
    : ["--warn", "--error", (fraction - 0.5) * 200] as const;
  return `color-mix(in srgb, var(${from}), var(${to}) ${mix}%)`;
}

// Use the original race desk defaults when an older service sends only the deadlines.
const DEFAULT_REGISTRATION_MS = 5 * 60_000;
const DEFAULT_GRID_MS = 2 * 60_000;

/** The clock line of the current race's card: what it waits for, or where it stands. The green light is counted on
 * the page's clock, so the card turns to "Racing" at green, not at the next read of the grid. Pure. */
function raceClock(race: Current, now: number): [label: string, value: string, color?: string] {
  if ((race.phase === "waiting" || race.phase === "racing") && race.start_at_ms)
    return now < race.start_at_ms ? ["Green in", remaining(race.start_at_ms - now),
      countdownColor((race.start_at_ms - now) / (race.countdown_ms || DEFAULT_GRID_MS))] : ["Status", "Racing"];
  return ["Status", {loading: "Loading grid", waiting: "On the grid", racing: "Racing", finished: "Finished",
    failed: "Cancelled"}[race.phase]];
}

/** The next grid's registration line and whether players may roll or leave now: open, closing with the time left
 * (closed once the page's clock passes it, before the site's next answer), closed, paused. Pure. */
function registrationClock(grid: Grid, now: number): {label: string; value: string; signUp: boolean; color?: string} {
  const closes = grid.scheduled_ms;
  if (grid.registration === "closing" && closes && closes > now)
    return {label: "Registration closes in", value: remaining(closes - now), signUp: true,
      color: countdownColor(1 - (closes - now) / (grid.registration_ms || DEFAULT_REGISTRATION_MS))};
  const state = grid.registration === "closing" ? "closed" : grid.registration;
  const open = state === "open";
  return {label: "Registration", value: {open: "Open", closed: "Closed", paused: "Paused"}[state],
    signUp: open, color: open ? "var(--ok)" : undefined};
}

/** Whether a race is still to come or on the road (its track is the one on the map). Pure. */
const running = (race: Current | null | undefined) => !!race && race.phase !== "finished" && race.phase !== "failed";

export interface MapCourse {name: string; title?: string; timeMinutes?: number | null; version?: number | null; raceId?: string; conditions?: RaceFacts["conditions"]}

function course(race: RaceFacts & {race_id?: string; round_id?: string}): MapCourse {
  return {name: race.track, title: race.track_info?.title, version: race.track_version, raceId: race.race_id ?? race.round_id, conditions: race.conditions, timeMinutes: race.timeMinutes};
}
export interface RaceMapCourses {scheduled: MapCourse; finished?: MapCourse}

export type MultiplayerKind = "official" | "hosted";
export const MULTIPLAYER_KINDS: readonly (readonly [MultiplayerKind, string])[] = [["official", "Map2Lap"], ["hosted", "Lobbies"]];

type Props = {
  acOk: boolean; settings: () => void; details: HTMLElement | null; onTrack: (courses: RaceMapCourses) => void; localTrack?: InstalledTrack;
  previewInstall?: MapCourse; dismissPreviewInstall: () => void;
  live: LiveRace | null; visible: boolean; sessionHost: HTMLElement | null;
};

/** The Multiplayer tab: the official races on our server, or lobbies players host on their own PC (the lobby list
 * then takes the middle area, `middle`, where the map is). */
export function Multiplayer({kind, onKind, middle, ...props}: Props & {
  kind: MultiplayerKind; onKind: (kind: MultiplayerKind) => void; middle: HTMLElement | null;
}) {
  const official = props.visible && kind === "official";
  return <section className={styles.controls} hidden={!props.visible} aria-label="Multiplayer">
    {props.visible && <Seg choices={MULTIPLAYER_KINDS} value={kind} onChoose={onKind} />}
    <OfficialRaces {...props} visible={official} />
    {props.visible && !official && <SelfHosted acOk={props.acOk} settings={props.settings} details={props.details} middle={middle} />}
  </section>;
}

/** One official grid subscription owns the global card and the Official tab's race panels. */
function OfficialRaces({acOk, settings, details, onTrack, localTrack, live, visible, sessionHost, previewInstall, dismissPreviewInstall}: Props) {
  const [grid, setGrid] = useState<Grid | null>(null);
  const [car, setCar] = useState("");
  const [lobbies, setLobbies] = useState<SessionLobby[]>([]);
  const lastLobbies = useRef<SessionLobby[] | null>(null);
  const driven = useRef(new Map<string, number>());
  const [hostError, setHostError] = useState("");
  const [offline, setOffline] = useState("");
  const [working, setWorking] = useState(false);
  const [launched, setLaunched] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [clock, setClock] = useState(() => Date.now());
  const [offset, setOffset] = useState(0);
  const [qualifying, setQualifying] = useState<{round: Grid; car: string} | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    let feed: Feed | undefined;
    const started = performance.now();
    async function read() {
      const next = await get<(Grid | {grid: null}) & {feed?: Feed; error?: string; lobbies?: SessionLobby[]; host_error?: string}>("/api/multiplayer", controller.signal);
      if (controller.signal.aborted) return;
      if (next && !next.error) {
        failures = 0;
        feed = next.feed;
        setHostError(next.host_error || "");
        if (next.lobbies) {
          const previous = lastLobbies.current;
          lastLobbies.current = next.lobbies;
          setLobbies(next.lobbies);
          for (const lobby of next.lobbies) {
            const before = previous?.find(l => l.id === lobby.id);
            const changes = before ? lobbyActivity(before.members, lobby.members) : [];
            if (changes.length) {
              const id = "lobby-activity-" + lobby.id;
              toasts.post({id, tone: "info", title: changes.join(" · "), message: `${lobby.title} · ${lobbyCount(lobby)}`,
                duration: BRIEF_TOAST_MS, onDismiss: () => toasts.remove(id)});
            }
            // A newly hosted race can start between two polls. Its host initiated that start.
            // A restored race or a late guest waits for the next start as before.
            const waitForStart = lobbySession(lobby) === "race" && (!previous || lobby.you === "member");
            const last = driven.current.get(lobby.id) ?? (waitForStart ? lobby.starts : -1);
            driven.current.set(lobby.id, last);
            if (lobby.can_drive && lobby.starts > last) {
              driven.current.set(lobby.id, lobby.starts);
              void post(`/api/lobby/${lobby.id}/drive`, {}).then(answer => {
                if (answer.error) multiplayerNotice("lobby-drive", "Could not start Assetto Corsa", answer.error);
              });
            }
          }
        }
      } else failures++;
      const unavailable = feedOffline(feed, failures, (performance.now() - started) / 1000);
      setOffline(unavailable ? feed?.error || "Race service unavailable. Reconnecting…" : "");
      if (next && !next.error && "cars" in next && Array.isArray(next.cars)) {
        setOffset(next.server_time_ms - Date.now());
        setGrid(next);
        if (!next.launch_pending) setLaunched("");
      }
      timer = setTimeout(() => void read(), 1000);
    }
    void read();
    const tick = setInterval(() => setClock(Date.now()), 500);
    return () => {controller.abort(); clearTimeout(timer); clearInterval(tick);};
  }, [refresh]);

  const mapRace = grid?.join ?? grid?.preparing ?? (running(grid?.current) ? grid?.current : grid);
  const mapInstalled = grid?.join?.installed ?? grid?.installed;
  const finished = grid?.current?.phase === "finished" ? grid.current : null;
  // Polls allocate fresh objects each second. Notify the map only when its course or setup changes.
  const courses = mapRace && JSON.stringify({scheduled: course(mapRace), finished: finished ? course(finished) : undefined});
  // A spectator can install the current course while registration already checks the next one.
  const installedId = grid?.install_progress?.state === "done" ? grid.install_progress.id : null;
  useEffect(() => {
    if (visible && courses) onTrack(JSON.parse(courses));
  }, [visible, courses, mapInstalled, installedId, onTrack]);

  const action = async (kind: "join" | "leave" | "install" | "car", body: object) => {
    setWorking(true);
    try {
      const answer = await post<Grid>(`/api/multiplayer/${kind}`, body);
      const titles = {join: "Could not join the race", leave: "Could not leave the queue", install: "Track installation failed", car: "Could not change car"};
      if (answer.error) multiplayerNotice("race-action", titles[kind], answer.error);
      else if (answer.cars) setGrid(answer as Grid);
      else if (kind === "join") setLaunched(grid?.join?.race_id ?? "");
      setRefresh(v => v + 1);
    } finally { setWorking(false); }
  };
  /** The one roll of this round, for the dialog: the site's roll and the starting place it gives now. */
  const qualify = async (round: Grid, car: string): Promise<Qualified> => {
    const answer = await post<Grid & {warning?: string}>("/api/multiplayer/roll",
      {round_id: round.round_id, track: round.track, track_version: round.track_version, car});
    setRefresh(v => v + 1);
    const entry = answer.entry;
    if (answer.error || !entry) return {error: answer.error || "The race service sent no roll. Refresh the grid."};
    if (answer.warning) multiplayerNotice("session-switch", "Multiplayer session changed", answer.warning, "warning");
    if (answer.cars) setGrid(answer as Grid);
    const place = startingPlace(answer.starting_grid, entry) ?? null;
    return {roll: entry.roll, place};
  };
  const now = clock + offset;
  const ticket = grid?.join && grid.join.start_at_ms > now ? grid.join : null;
  const track = ticket ?? grid;
  const selected = grid?.entry?.car || (grid?.installed_cars.includes(car) ? car : grid?.installed_cars[0]) || "";
  const progress = grid?.install_progress;
  const installing = progress?.state === "downloading";
  const installError = progress?.id === track?.track.replace(/^m2l_/, "") && progress?.state === "error" ? progress.error : "";
  const blocked = working || !!offline || installing;
  const previewProgress = previewInstall && progress?.id === previewInstall.name.replace(/^m2l_/, "") ? progress : undefined;
  const download = previewProgress?.state === "downloading" ? previewProgress : undefined;
  const fraction = download?.total ? download.done / download.total : null;
  useToasts(visible && previewInstall ? [{
    id: "race-preview-install", tone: "info", title: "Install track for 3D view",
    message: download ? (fraction === 1 ? "Installing the downloaded track…" : `Downloading ${previewInstall.title || previewInstall.name}…`) :
      installing ? "Another track is being installed…" :
      `Install ${previewInstall.title || previewInstall.name}${previewInstall.version != null ? ` (v${previewInstall.version})` : ""} to see it in 3D.`,
    progress: download ? {value: fraction, label: "Race track download"} : undefined,
    detail: download && (fraction === null ? fmtBytes(download.done) :
      `${Math.floor(fraction * 100)}% · ${fmtBytes(download.done)} of ${fmtBytes(download.total)}`),
    action: !acOk ? {label: "Set Assetto Corsa folder", run: settings} : blocked ? undefined : {
      label: "Install", run: () => void action("install", {track: previewInstall.name,
        track_version: previewInstall.version ?? null, view_race_id: previewInstall.raceId})},
    onDismiss: dismissPreviewInstall,
  }] : []);
  const current = grid?.current;
  const [clockLabel, clockValue, clockColor] = current ? raceClock(current, now) : ["", ""];
  const signUp = grid ? registrationClock(grid, now) : null;

  useMultiplayerNotice("lobby-build", "Lobby track build failed", lobbies.find(lobby => lobby.build_error)?.build_error);
  useMultiplayerNotice("lobby-host", "Hosting failed", hostError);
  useMultiplayerNotice("race-offline", "Map2Lap races", offline);
  useMultiplayerNotice("race-install", "Track installation failed", (previewProgress?.state === "error" && previewProgress.error) || installError);
  const frozen = ticket ?? grid?.preparing;
  const queued = !!grid?.entry;
  const untilClose = grid?.registration === "closing" && signUp?.signUp ? signUp.value : undefined;
  const place = frozen?.slot ?? startingPlace(grid?.starting_grid, grid?.entry);
  const closed = grid?.registration === "closed" || (grid?.registration === "closing" && !untilClose);
  const ready = !!frozen || (queued && closed);
  const title = lobbies.length ? (lobbies[0].you === "host" ? "Hosting" : "In lobby") + " · " + lobbies[0].title
    : ticket ? "Join open" : ready ? "Preparing grid" : queued ? "Queued" : "Multiplayer";
  const summary = place ? `${title} · P${place}` : title;
  const carName = (id: string) => grid?.car_names?.[id] ?? id;
  const queueStatus = grid?.preparing || (queued && closed && !ticket) ? "Waiting for the join ticket."
    : queued && untilClose ? <>Registration closes in <span style={{color: signUp?.color}}>{untilClose}</span></>
    : queued && grid?.registration === "paused" ? "Registration paused." : null;
  const cardClock = lobbies.length ? lobbyCount(lobbies[0]) : ticket ? "Green in " + remaining(ticket.start_at_ms - now)
    : queued ? untilClose : undefined;
  const cardClockColor = lobbies.length ? undefined : ticket
    ? countdownColor((ticket.start_at_ms - now) / (current?.countdown_ms || DEFAULT_GRID_MS)) : signUp?.color;
  const participation = grid && track && <>
    <div className={shell.actions}>
      {!acOk ? <button onClick={settings}>Set Assetto Corsa folder</button>
        : !track.installed && !grid.preparing ? <button className={shell.primary} disabled={blocked} onClick={() =>
          void action("install", {track: track.track, track_version: track.track_version, race_id: ticket?.race_id})}>
          {installing ? `Installing ${progress?.total ? Math.floor(100 * progress.done / progress.total) + "%" : "…"}` : "Install race track"}</button>
        : ticket ? <button className={shell.playAct} disabled={working || installing || !ticket.car_installed || grid.launch_pending || launched === ticket.race_id}
          onClick={() => void action("join", {race_id: ticket.race_id})}>
          {grid.launch_pending || launched === ticket.race_id ? "Assetto Corsa launched" : working ? "Starting…" : ticket.car_installed ? "Join in Assetto Corsa" : "Install the assigned car"}</button>
        : ready ? <button className={shell.playAct} disabled>Join in Assetto Corsa</button>
        : queued ? <button disabled={working || !!offline || !signUp?.signUp} onClick={() => void action("leave", {round_id: grid.round_id})}>Leave queue</button>
        : <button className={shell.primary} disabled={grid.removed || blocked || !selected || !signUp?.signUp || grid.entries.length >= grid.grid_size}
          onClick={() => setQualifying({round: grid, car: selected})}>
            {grid.removed ? "Out this round" : !signUp?.signUp ? `Registration ${grid.registration === "paused" ? "paused" : "closed"}`
              : grid.entries.length >= grid.grid_size ? "Grid full" : "Qualifying"}</button>}
    </div>
    {frozen ? <p>Assigned car · <strong>{carName(frozen.car)}</strong></p>
      : <label className={styles.label}>Car<select value={selected} disabled={blocked || (queued && !signUp?.signUp)}
          onChange={event => {
            if (queued) void action("car", {car: event.target.value, round_id: grid.round_id});
            else setCar(event.target.value);
          }}>
        {!selected && <option value="">No eligible car installed</option>}
        {grid.cars.map(model => <option key={model} value={model} disabled={!grid.installed_cars.includes(model)}>
          {carName(model)}{grid.installed_cars.includes(model) ? "" : " · not installed"}</option>)}</select></label>}
    {queueStatus && <p>{queueStatus}</p>}
  </>;
  return <>
    {visible && (!grid ? <p>{offline ? "Check your internet connection." : "Reading the next race…"}</p> : <>
      {details && current && createPortal(<>
        <RaceTrackPanel race={current} local={localTrack} stage={running(current) ? "Current race" : "Last race"}
          clockLabel={clockLabel} clock={clockValue} clockColor={clockColor} />
        {current.results?.length ? <RaceResultsPanel results={current.results} />
          : isOn(live) && <LiveRacePanel race={live} />}</>, details)}
      <RaceTrackPanel race={grid} local={localTrack} stage="Next race" clockLabel={signUp!.label} clock={signUp!.value} clockColor={signUp!.color} />
      <RaceGridPanel rows={grid.starting_grid ?? []} />
      <div className={styles.entry}>{participation}</div>
    </>)}
    {sessionHost && createPortal(<SessionCard title={summary} ready={ready} clock={cardClock} clockColor={cardClockColor}>
      {lobbies.map(lobby => <div key={lobby.id}>
        <p><strong>{lobby.you === "host" ? "Hosting" : "Joined"}</strong> · {lobby.title} · {lobby.car}</p>
        {lobbies.length > 1 && <p>{lobbyCount(lobby)}</p>}
        <LobbyMembers members={lobby.members} />
      </div>)}
      {!grid || !track ? <p>{offline || "Reading the next race…"}</p> : <>
        <p><strong>Next race</strong> · {frozen?.track_info?.title ?? track.track_info?.title ?? track.track}</p>
        {place != null && <p>Starting place <strong>{place}</strong>{grid.entry && <> · Roll {grid.entry.roll}</>}</p>}
        {participation}
      </>}
    </SessionCard>, sessionHost)}
    {qualifying && sessionHost && createPortal(<Suspense fallback={null}>
      <QualifyingDialog car={carName(qualifying.car)} onRoll={() => qualify(qualifying.round, qualifying.car)}
        onClose={() => setQualifying(null)} /></Suspense>, sessionHost)}
  </>;
}
