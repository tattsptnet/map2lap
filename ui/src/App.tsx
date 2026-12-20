import {lazy, Suspense, useCallback, useLayoutEffect, useRef, useState, type ReactNode} from "react";
import {post} from "./api";
import styles from "./App.module.css";
import {BuildPanel} from "./components/BuildPanel";
import {BuildLog} from "./components/BuildLog";
import {useDeleteSongTrack} from "./components/DeleteSongTrack";
import {EditorPanel} from "./components/EditorPanel";
import {ErrorBoundary} from "./components/ErrorBoundary";
import {InstallationToast} from "./components/InstallationToast";
import {ToastHost} from "./components/Toasts";
import {useToasts} from "./components/toastStore";
import {TrackLoading} from "./editor/TrackLoading";
import {loadingToast} from "./editor/editorToasts";
import type {Say} from "./editor/scene/view";
import {installationNotice, type InstallationTarget} from "./components/installationNotice";
import {activeInstallation, settingsAttention} from "./components/settingsAttention";
import {FeedbackDialog} from "./components/FeedbackDialog";
import {useFeedback} from "./hooks/useFeedback";
import {BugIcon, EditorIcon, GarageIcon, GearIcon, MultiplayerIcon, MusicIcon, MyTracksIcon, NewTrackIcon} from "./components/icons";
import {MyTracksPane, TRACK_SOURCES, trackMode, typeLabels, type TrackFilter} from "./components/MyTracksPane";
import {MULTIPLAYER_KINDS, Multiplayer, type MultiplayerKind, type MapCourse, type RaceMapCourses} from "./components/Multiplayer";
import {isOn, type FollowTarget, type RaceCamera} from "./components/liveRace";
import {useLiveRace} from "./hooks/useLiveRace";
import {fmtBytes} from "./format";
import {MusicPane} from "./components/MusicPane";
import {NewTrackPane} from "./components/NewTrackPane";
import {SettingsDialog} from "./components/SettingsDialog";
import {CardCode, PlayButton, StatusCard} from "./components/StatusCard";
import {LayoutMap} from "./components/LayoutMap";
import {TrackMap} from "./components/TrackMap";
import {ThemeSwitch} from "./components/ThemeSwitch";
import {useBuild} from "./hooks/useBuild";
import {useControls} from "./hooks/useControls";
import {useCspStatus} from "./hooks/useCspStatus";
import {useNewTrack, type MapMove} from "./hooks/useNewTrack";
import {useOfficial} from "./hooks/useOfficial";
import {usePlay} from "./hooks/usePlay";
import {useRelease} from "./hooks/useRelease";
import {useSettings} from "./hooks/useSettings";
import {useStored} from "./hooks/useStored";
import {fetchTrackEditorState, useTrackEditorState, kunosKey, useKunosTracks, useMusicTracks, useTracks} from "./hooks/useTracks";
import {useKunosImport} from "./hooks/useKunosImport";
import {KIND_LABELS, musicTiming, settingLabel} from "./musicSettings";
import type {BuildOptions, EditorLoadStatus, Mode, MusicKind, SongChoice, SongDrive, Tab, TimedMode, Track, TrackGroup} from "./types";

const Garage = lazy(() => import("./components/Garage"));
const RaceScene = lazy(() => import("./components/RaceScene"));
/** The installed KN5 matching a race course, including its published version when specified. Pure. */
function installedCourse(tracks: Track[], course: MapCourse | undefined) {
  return course && tracks.find(t => t.name === course.name && t.kn5_bytes && (course.version == null || t.official?.version === course.version));
}

const EditorScene = lazy(() => import("./editor/EditorScene"));

const TABS: readonly Tab[] = ["new", "mine", "edit", "multiplayer", "music", "garage"];
const GROUPS = TRACK_SOURCES.map(([source]) => source);

const NO_AC = "Assetto Corsa not found: choose its folder under Settings";
const timedMode = (kind?: Mode | MusicKind, abTiming?: boolean): TimedMode | undefined =>
  kind === "circuit" ? "circuit" : abTiming ? "route" : undefined;
const HINTS: Record<Mode | Exclude<Tab, "new">, string> = {
  route: "Click to set start, finish and waypoints · drag to move · right-click to remove",
  area: "Press and drag to draw the area · drag a corner to resize · \"Clear\" removes it",
  circuit: "Click to set pins in driving order · drag to move · right-click to remove",
  mine: "Pick one of your tracks to see it on the map",
  edit: "",
  multiplayer: "",
  music: "",
  garage: "",
};

const balanceSteps = Array.from({length: 101}, (_, i) => String(i));
const SONG_START_HOUR = 21;
/** The neon designs glow at night. The Alpine pass is a summer day. */
const songStartHour = (world?: string | null) => world === "alpine" ? 13 : SONG_START_HOUR;

export function App() {
  const [tab, setTab] = useStored<Tab>("map2lap.tab", "new", TABS);
  const panelBody = useRef<HTMLDivElement>(null);
  const previousTab = useRef(tab);
  useLayoutEffect(() => {
    if (tab === previousTab.current) return;
    previousTab.current = tab;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const fade = panelBody.current?.animate([{opacity: 0.55}, {opacity: 1}], {duration: 140, easing: "ease-out"});
    return () => fade?.cancel();
  }, [tab]);
  const [editorSeen, setEditorSeen] = useState(tab === "edit");
  const [trackFilter, setTrackFilter] = useState<TrackFilter>("all");
  const [trackSearch, setTrackSearch] = useState("");
  const [group, setGroup] = useStored<TrackGroup>("map2lap.myTracks", "built", GROUPS);
  const [editTrack, setEditTrack] = useStored<string>("map2lap.editTrack", "");
  const [editSource, setEditSource] = useStored<TrackGroup>("map2lap.editSource",
    editTrack.startsWith("map2lap_music_") ? "songs" : "built", GROUPS);
  const [editStatus, setEditStatus] = useState<EditorLoadStatus>({text: ""});
  const reportEditLoad = useCallback<Say>((text, progress, about) => setEditStatus({text, progress, ...about}), []);
  const [loadDismissed, setLoadDismissed] = useState<EditorLoadStatus | null>(null);   // (a failure ×'d: away until another one)
  const loadToast = loadingToast(editStatus);
  useToasts(tab !== "edit" || !loadToast || loadDismissed === editStatus ? [] : [{...loadToast, onDismiss: () => setLoadDismissed(editStatus)}]);
  const [fileHost, setFileHost] = useState<HTMLDivElement | null>(null);       // (where in the sidebar the 3D view's Save and Play are drawn)
  const [savedHost, setSavedHost] = useState<HTMLSpanElement | null>(null);   // (the save state beside loading progress)
  const [toolsHost, setToolsHost] = useState<HTMLDivElement | null>(null);     // (... and its tools)
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTarget, setSettingsTarget] = useState<InstallationTarget | null>(null);
  const [acknowledgedCspVersion, setAcknowledgedCspVersion] = useStored<string>("map2lap.acknowledgedCspVersion", "");
  const [pickedName, setPickedName] = useState<string | null>(null);
  const [showResult, setShowResult] = useState(tab !== "mine");
  const [checkingRebuild, setCheckingRebuild] = useState(false);
  const [move, setMove] = useState<MapMove | null>(null);
  const buildLog = useRef<HTMLPreElement>(null);
  const [rebuildOptions, setRebuildOptions] = useState<Record<string, Partial<BuildOptions & {width: number}>>>({});

  const {tracks, car, reload} = useTracks();
  const [mapRace, setMapRace] = useState<RaceMapCourses>({scheduled: {name: ""}});
  const [raceMode, setRaceMode] = useState<"auto" | "2d" | "3d">("auto");
  const [raceCamera, setRaceCamera] = useState<RaceCamera>("follow");
  const [cameraChoice, setCameraChoice] = useState<{target: FollowTarget; raceId?: string | null}>({target: "leader"});
  const [sessionHost, setSessionHost] = useState<HTMLElement | null>(null);
  const [raceDetails, setRaceDetails] = useState<HTMLElement | null>(null);
  const [lobbyList, setLobbyList] = useState<HTMLElement | null>(null);
  const [multiplayerKind, setMultiplayerKind] = useStored<MultiplayerKind>("map2lap.multiplayer", "official",
    MULTIPLAYER_KINDS.map(([k]) => k));
  const raceTrack = tracks.find(t => t.name === mapRace.scheduled.name);
  const [garageView, setGarageView] = useState<HTMLDivElement | null>(null);
  const [garageDetails, setGarageDetails] = useState<HTMLElement | null>(null);
  const [musicView, setMusicView] = useState<HTMLDivElement | null>(null);
  const [musicDetails, setMusicDetails] = useState<HTMLElement | null>(null);
  const mapSpace = useRef<HTMLDivElement>(null);
  const watchingRace = tab === "multiplayer" && multiplayerKind === "official" && !settingsOpen && !feedbackOpen;
  const {live, trail} = useLiveRace(watchingRace, mapSpace);
  const officialMap = tab === "multiplayer" && multiplayerKind === "official";
  const liveRace = isOn(live) ? live : null;
  const follow = typeof cameraChoice.target !== "number" ? cameraChoice.target
    : cameraChoice.raceId !== liveRace?.race_id ? "leader"
    : liveRace?.cars.some(car => car.slot === cameraChoice.target) ? cameraChoice.target : "free";
  const viewedTrack = liveRace?.track ? tracks.find(t => t.name === liveRace.track) : raceTrack;
  const liveCourse = liveRace ? [mapRace.scheduled, mapRace.finished].find(course =>
    course && course.raceId === liveRace.race_id && course.name === liveRace.track) : undefined;
  const raceCourse = liveRace?.track ? {name: liveRace.track, title: liveCourse?.title || viewedTrack?.title, raceId: liveRace.race_id ?? undefined,
    version: liveRace.track_version ?? liveCourse?.version} : mapRace.scheduled;
  const scheduledTrack = installedCourse(tracks, raceCourse);
  const sceneTrack = scheduledTrack ?? (!liveRace ? installedCourse(tracks, mapRace.finished) : undefined);
  const sceneCourse = liveRace ? liveCourse : scheduledTrack ? mapRace.scheduled : mapRace.finished;
  const show3D = officialMap && raceMode !== "2d" && !!sceneTrack;
  const showRaceTrack = useCallback((courses: RaceMapCourses) => { setMapRace(courses); void reload(); }, [reload]);
  const own = tracks.filter(t => !t.official);
  const official = useOfficial(tab === "mine" && group === "official", () => void reload());
  const settings = useSettings();
  const patch = useCspStatus(settings.settings?.ac_ok ? settings.settings.ac_path : null);
  const installation = activeInstallation(installationNotice(settings.settings?.ac_ok, patch.info, patch.error), acknowledgedCspVersion);
  const version = settings.settings?.version ?? "";
  const release = useRelease(settings.settings?.version);
  const attention = settingsAttention(installation, release.newer);
  const build = useBuild(() => setShowResult(true), () => void reload());
  const [musicPlayback, setMusicPlayback] = useStored<string>("map2lap.musicPlayback", "loop", ["off", "loop", "shuffle"]);
  const [musicBalance, setMusicBalance] = useStored<string>("map2lap.musicBalance", "50", balanceSteps);
  const {starting, choose, dialog: playDialog} = usePlay({
    music_balance: Number(musicBalance), music_shuffle: musicPlayback === "shuffle", music_off: musicPlayback === "off"});
  const {controls, save: saveControls} = useControls();

  const chooseTab = (t: Tab) => {
    setTab(t);
    if (t !== "multiplayer") setRaceMode("auto");
    if (t === "mine") setShowResult(false);
    if (t === "edit") setEditorSeen(true);
    if (t !== "new") void reload();
  };
  const track = useNewTrack(() => setShowResult(false), () => setTab("new"), setMove);
  const closeSettings = useCallback(() => { setSettingsOpen(false); setSettingsTarget(null); }, []);
  const openInstallation = (target: InstallationTarget) => { setSettingsTarget(target); setSettingsOpen(true); };

  const acOk = settings.settings?.ac_ok ?? true;       // (an AC folder to install into: without it nothing can be built)

  const mine = tab === "mine", {busy, status} = build;
  const kunos = mine && group === "kunos";
  const groupTracks = group === "built" ? own : group === "official" ? official.tracks : [];
  const query = trackSearch.trim().toLowerCase();
  const kunosTracks = useKunosTracks(kunos || (tab === "edit" && editSource === "kunos"), query, trackFilter);
  const layout = kunos ? kunosTracks.picked : undefined;
  const songs = mine && group === "songs";
  const songTracks = useMusicTracks(songs || (tab === "edit" && editSource === "songs"), query, trackFilter);
  const song = songs ? songTracks.picked : undefined;
  const shownTracks = groupTracks.filter(t => (trackFilter === "all" || trackMode(t) === trackFilter)
    && (t.title.toLowerCase().includes(query) || t.name.toLowerCase().includes(query)));
  const picked = mine ? shownTracks.find(t => t.name === pickedName) ?? shownTracks[0] : undefined;
  const pickedEditor = useTrackEditorState(picked);
  const pick = picked?.name ?? null;
  const showBuildOptions = tab === "new" || (!!picked && !picked.edited && !picked.official);
  const pickedOfficial = picked?.official;
  const installingPicked = official.installing && official.installing.id === pickedOfficial?.id ? official.installing : null;
  const options: BuildOptions = mine ? {infer_sidewalks: picked?.infer_sidewalks ?? true, terrain_cell_m: picked?.terrain_cell_m ?? 2, parked_cars: picked?.parked_cars ?? true,
    tree_spacing_m: picked?.tree_spacing_m ?? 0, ground_quality: picked?.ground_quality ?? "sd", auto_stitch: picked?.auto_stitch ?? false,
    generate_ai_line: picked?.generate_ai_line ?? true, ...(picked ? rebuildOptions[picked.name] : {})} : track.options;
  const setOptions = (value: Partial<BuildOptions>) => {
    if (mine && picked) setRebuildOptions(old => ({...old, [picked.name]: {...old[picked.name], ...value}}));
    else track.setOptions(value);
  };
  const width = mine ? (picked && rebuildOptions[picked.name]?.width) ?? picked?.width ?? 100 : track.width;
  const setWidth = (value: number) => {
    if (mine && picked) setRebuildOptions(old => ({...old, [picked.name]: {...old[picked.name], width: value}}));
    else track.setWidth(value);
  };
  const editing = editSource === "built" ? own.find(t => t.name === editTrack && t.kn5_bytes) : undefined;
  const viewing = editSource === "songs" ? songTracks.tracks.find(t => t.name === editTrack) : undefined;
  const editorFiles = editSource === "songs" ? songTracks.tracks.map(t => ({
    name: t.name, title: [t.title, KIND_LABELS[t.kind], t.preset_label, settingLabel(t.kind, t.setting)].filter(Boolean).join(" · "), built: t.built,
  })) : editSource === "kunos" ? kunosTracks.tracks.map(t => ({
    name: `${t.name}~${t.layout}`, title: t.title, built: null,
  })) : tracks.filter(t => t.kn5_bytes && !!t.official === (editSource === "official"));
  const editorTrack = editorFiles.find(t => t.name === editTrack);
  const shownEditTrack = editorTrack?.name ?? "";
  const result = ["done", "error", "stopped"].includes(status.state) && showResult;
  const installed = tracks.find(t => t.name === status.result?.name);
  const outdated = tracks.some(t => t.outdated);
  const playTitle = (kind?: Mode | MusicKind) => !acOk ? NO_AC : kind === "circuit" ? "Drive this Circuit in Assetto Corsa"
    : kind === "highway" ? "Drive this Highway in Assetto Corsa"
    : car ? `Practice with ${car}, the car you drove last` : "Practice with the car you drove last";

  const pickTrack = (t: Track) => {
    setPickedName(t.name);
    setShowResult(false);
    if (!t.area && !(t.line ?? t.points).length) return;     // (an official track not installed: no line yet)
    if (!t.area && t.kind === "circuit") {
      const coords = t.line ?? t.points;
      if (coords.length) setMove({kind: "fitCircuit", coords, padding: 40, maxZoom: 16});
      return;
    }
    const bounds = t.area ? [[t.area[0], t.area[1]], [t.area[2], t.area[3]]] as [number, number][] : t.line ?? t.points;
    setMove({kind: "fit", bounds, padding: 40, maxZoom: 16});
  };

  const start = async (url: string, body: unknown) => {
    const refused = await build.start(url, body);
    if (refused && /Settings/.test(refused)) setSettingsOpen(true);
    if (!refused) buildLog.current?.focus({preventScroll: true});
    return refused;
  };

  const openEditor = (name: string) => {
    setEditSource("built");
    setEditTrack(name);
    chooseTab("edit");
  };

  const rebuild = async (target: Track) => {
    setCheckingRebuild(true);
    try {
      const state = await fetchTrackEditorState(target.name);
      if (!state) {
        alert("Could not check the track's Editor changes. Try rebuilding again.");
        return;
      }
      const n = state.draft;
      const warning = `“${target.title}” has ${n} unsaved ${n === 1 ? "change" : "changes"} in the Editor.\n\nRebuilding discards these changes and their Undo history. Rebuild this track?`;
      if (!n || confirm(warning)) await start("/api/rebuild", {name: target.name, ...options, ...(target.area ? {} : {width})});
    } finally {
      setCheckingRebuild(false);
    }
  };

  const onGo = () => {
    if (busy) void build.stop();
    else if (picked?.edited) openEditor(picked.name);
    else if (mine) {
      if (picked) void rebuild(picked);
    }
    else void start("/api/build", track.buildBody());
  };

  /** A Kunos layout imported: the list again, then the new track open under Built. */
  const kunosImport = useKunosImport(async name => { await reload(); openEditor(name); });

  /** Saved in the Editor: the list again (a title or a copy new), and a copy shown once it is in it. */
  const onSaved = useCallback(async (name: string) => {
    await reload();
    setEditTrack(name);
  }, [reload, setEditTrack]);

  /** One of our tracks deleted, once asked: the one picked in My tracks or open in the Editor. */
  const deleteTrack = async (gone: {name: string; title: string; official?: Track["official"]}) => {
    if (!confirm(`Delete “${gone.title}”?\n\nIt is removed from Assetto Corsa. This cannot be undone.`)) return;
    const r = await post("/api/delete", {name: gone.name});
    if (r.error) alert(r.error);
    else {
      if (pickedName === gone.name && !("official" in gone && gone.official)) setPickedName(null);
      void reload();
      void official.reload();
    }
  };

  const songDelete = useDeleteSongTrack();
  const deleteMusicTrack = async (name: string, title: string) => {
    const gone = await songDelete.ask(name, title);
    if (gone) build.refresh();      // (the server drops the build result that names it)
    return gone;
  };

  const goDisabled = status.state === "stopping" || (!busy && (checkingRebuild || !acOk || !(mine ? picked : track.selection?.ok)));
  const goText = busy ? (status.state === "stopping" ? "Stopping …" : "Stop build") : !mine ? "Build track"
    : picked?.edited ? "Edit" : checkingRebuild ? "Checking …" : "Rebuild";
  const goTitle = busy ? undefined : !acOk ? NO_AC : !mine ? undefined : picked?.edited ? "Open it in the Editor" : "Build it again with this version and replace it";

  const startPlay = (name: string, kind?: Mode | MusicKind, abTiming?: boolean) => {
    choose(name, timedMode(kind, abTiming));
  };
  const playSong = (name: string, song: SongDrive) => choose({name, song}, musicTiming(song.kind), songStartHour(song.world));
  const playButton = (name: string, kind?: Mode | MusicKind, abTiming?: boolean) => (
    <PlayButton title={playTitle(kind)} disabled={!acOk || starting} starting={starting} onClick={() => {
      const plan = status.plan;
      if (plan?.music_song_id && plan.music_kind && status.result?.name === name) {
        playSong(name, {kind: plan.music_kind, lanes: plan.music_lanes, mixed_lanes: plan.music_mixed_lanes, world: plan.music_design});
      } else startPlay(name, kind, abTiming);
    }} />
  );

  /** The details card. showDone: a finished build in it is the shown track's. choice: what Music tracks has chosen. */
  const statusCard = (showDone = showResult, choice?: SongChoice) => (
    <StatusCard status={status} showResult={showDone} tab={tab} mode={track.mode} group={group} picked={picked} kunos={layout} song={song} choice={choice} repair={pickedEditor?.repair}
                installed={installed} title={track.title.trim()} selection={track.selection} width={width}
                options={options} hasTracks={groupTracks.length > 0} version={version}
                officialInstalling={installingPicked ? installingPicked.part : undefined}
                officialFailed={official.failed && official.failed.id === pickedOfficial?.id ? official.failed.error : null}
                playButton={playButton} footer={!busy && !result && picked && !picked.edited && !picked.official && (
                  <CardCode code={picked.code ?? ""} />
                )} />
  );

  const workspaceButton = (t: Tab, name: string, testId: string, icon: ReactNode, detail?: string) => (
    <button type="button" data-testid={testId} className={styles.destination}
            aria-label={name} aria-description={detail} title={detail ? `${name} · ${detail}` : name}
            aria-current={tab === t ? "page" : undefined} onClick={() => chooseTab(t)}>
      {icon}
    </button>
  );

  const feedback = useFeedback();
  const unread = feedback.reports.some(feedback.unread);
  const openFeedback = () => { setFeedbackOpen(true); void feedback.reload(true); };
  const hint = !kunos && !songs && HINTS[tab === "new" ? track.mode : tab];

  return (
    <>
      <nav data-testid="workspace-nav" className={styles.rail} aria-label="Workspaces" inert={settingsOpen}>
        <div data-testid="nav-logo" className={styles.mark} aria-hidden="true" />
        <div className={styles.workspaces} data-active={tab}>
          {workspaceButton("new", "New track", "nav-new-track", <NewTrackIcon />)}
          {workspaceButton("mine", "My tracks", "nav-my-tracks", <>
            <MyTracksIcon />
            {tracks.length > 0 && <span aria-hidden="true" className={`${styles.count}${outdated ? ` ${styles.warn}` : ""}`}>{tracks.length}</span>}
          </>, `${tracks.length} ${tracks.length === 1 ? "track" : "tracks"}${outdated ? " · Some tracks were built with an older version" : ""}`)}
          {workspaceButton("edit", "Editor", "nav-editor", <EditorIcon />)}
          {workspaceButton("multiplayer", "Multiplayer", "nav-multiplayer", <>
            <MultiplayerIcon />
            <span aria-hidden="true" className={styles.count}>Beta</span>
          </>, "Beta")}
          {workspaceButton("music", "Music tracks", "nav-music", <MusicIcon />, "Generate a track from a song")}
          {workspaceButton("garage", "Garage", "nav-garage", <GarageIcon />)}
          <span className={styles.indicator} data-testid="nav-indicator" aria-hidden="true" />
        </div>
        <button type="button" data-testid="report-bug" className={`${styles.destination} ${styles.reportBug}`}
                title="Report a bug" aria-label={unread ? "Report a bug · Unread updates" : "Report a bug"}
                aria-haspopup="dialog" onClick={openFeedback}>
          <BugIcon />
          {unread && <span aria-hidden="true" className={styles.attention}>!</span>}
        </button>
        <ThemeSwitch className={styles.destination} />
        <button type="button" data-testid="nav-settings" className={`${styles.destination} ${styles.gear}`}
                aria-label="Settings" aria-haspopup="dialog" aria-expanded={settingsOpen}
                title={attention ?? "Settings"} onClick={() => setSettingsOpen(true)}>
          <GearIcon />
          {attention && <span className={styles.attention} aria-hidden="true">!</span>}
        </button>
      </nav>
      <aside className={styles.sidebar} inert={settingsOpen}>
        <div className={styles.head}>
          <div className={styles.brand}>
            <b>Map2Lap</b>
            {version && <span data-testid="app-version">v{version}</span>}
          </div>
          {release.newer && (
            <button className={styles.update} title={`Map2Lap ${release.newer} is out (you have ${version}): open Settings`}
                    onClick={() => setSettingsOpen(true)}>v{release.newer} available</button>
          )}
        </div>

        <div ref={panelBody} className={styles.panelBody} data-testid="workspace-panel">
          <EditorPanel tracks={editorFiles} source={editSource} onSource={source => {
            if (source !== editSource) { setEditSource(source); setEditTrack(""); }
          }} choice={shownEditTrack} status={editStatus} hidden={tab !== "edit"} fileRef={setFileHost} savedRef={setSavedHost} toolsRef={setToolsHost} onChoose={setEditTrack}
            importing={kunosImport.importing} onImport={() => void kunosImport.run(shownEditTrack, editorTrack?.title ?? shownEditTrack)} />

          <Multiplayer visible={tab === "multiplayer"} sessionHost={sessionHost} acOk={acOk} settings={() => openInstallation("ac")}
            previewInstall={officialMap && raceMode === "3d" && !sceneTrack ? raceCourse : undefined}
            dismissPreviewInstall={() => setRaceMode("auto")} details={raceDetails} onTrack={showRaceTrack} localTrack={raceTrack} live={live}
            kind={multiplayerKind} onKind={kind => { setMultiplayerKind(kind); setRaceMode("auto"); }} middle={lobbyList} />
          {tab === "garage" && <ErrorBoundary message="Garage could not start">
            <Suspense fallback={<div>Loading garage…</div>}>
              <Garage key={settings.settings?.ac_path} view={garageView} details={garageDetails} tracks={tracks} busy={busy || starting}
                onDrive={(t, initialCar, skin, remember) => choose({name: t.name, initialCar, skin, garage: {
                  remember, tracks: tracks.filter(track=>track.kn5_bytes).map(({name,title,kind,ab_timing}) =>
                    ({name,title,timedMode:timedMode(kind,ab_timing)})),
                }}, timedMode(t.kind, t.ab_timing))} />
            </Suspense>
          </ErrorBoundary>}
          {tab === "music" && <MusicPane view={musicView} detailsHost={musicDetails} details={(choice, ownJob) => <>
            {statusCard(ownJob, choice)}
            <BuildLog box={buildLog} text={busy || status.plan?.music_song_id ? build.log : ""} started={status.started} />
          </>} status={status} busy={busy} acOk={acOk} starting={starting}
            build={request => start("/api/music/build", request)} stop={build.stop}
            playback={musicPlayback} setPlayback={setMusicPlayback}
            balance={Number(musicBalance)} setBalance={setMusicBalance}
            driveRadio={(live, initialCar) => choose({name: "m2l_live", live, initialCar}, undefined, SONG_START_HOUR)}
            remove={deleteMusicTrack} play={playSong} openSettings={() => openInstallation("ac")} />}
          <div id="work" className="view" hidden={tab !== "new" && !mine}>
            <div className={`${styles.panes}${mine ? ` ${styles.mine}` : ""}`}>
              <NewTrackPane track={track} off={tab !== "new"} busy={busy} onMove={setMove} />
              {mine && <MyTracksPane tracks={shownTracks} group={group} pick={pick} search={trackSearch} filter={trackFilter} note={official.note}
                kunos={kunosTracks} songs={{...songTracks, select: t => { songTracks.select(t); setShowResult(false); }}}
                onFilter={value => { setTrackFilter(value); setShowResult(false); }}
                onSearch={value => { setTrackSearch(value); setShowResult(false); }}
                onGroup={value => { setGroup(value); if (!(trackFilter in typeLabels(value))) setTrackFilter("all"); setShowResult(false); }} onPick={pickTrack} />}
            </div>

            {showBuildOptions && <BuildPanel options={options} onOptions={setOptions}
                        corridor={(mine ? picked && !picked.area : track.mode !== "area") ? {width, onWidth: setWidth} : undefined}
                        disabled={busy} />}

            <div id="actions" className={`${styles.actions}${mine ? ` ${styles.mine}` : ""}`}>
              {mine && group === "built" && !picked?.edited && (
                <button title={acOk ? "Keep this track and build a new one next to it" : NO_AC}
                        disabled={busy || checkingRebuild || !picked || !acOk}
                        onClick={() => {      // (the new one is a build: it will stand under Built)
                          if (picked) void start("/api/rebuild", {name: picked.name, copy: true, ...options,
                            ...(picked.area ? {} : {width})}).then(refused => { if (!refused) setGroup("built"); });
                        }}>Build as copy</button>
              )}
              {(!mine || group === "built" || busy) && <button data-testid="build-action" id="go" className={busy ? styles.danger : styles.primary} title={goTitle} disabled={goDisabled} onClick={onGo}>{goText}</button>}
              {mine && group === "built" && !picked?.edited && (
                <button type="button" data-testid="my-tracks-edit" title="Open this track in the Editor"
                        disabled={busy || !acOk || !picked?.kn5_bytes} onClick={() => picked && openEditor(picked.name)}>Edit</button>
              )}
              {kunos && <button type="button" className={styles.playAct} title={playTitle(layout?.kind)}
                disabled={busy || starting || !acOk || !layout} onClick={() => { if (layout) choose(layout, layout.kind); }}>
                {starting ? "Starting …" : "▶ Play"}</button>}
              {songs && <button type="button" className={styles.playAct} title={playTitle(song?.kind)}
                disabled={busy || starting || !acOk || !song} onClick={() => { if (song) playSong(song.name, song); }}>
                {starting ? "Starting …" : "▶ Play"}</button>}
              {songs && song && !busy && <button type="button" className={styles.delete} disabled={starting}
                onClick={() => void deleteMusicTrack(song.name, `${song.title} · ${KIND_LABELS[song.kind]} · ${song.preset_label}`)
                  .then(gone => { if (gone) songTracks.reload(); })}>Delete track</button>}
              {mine && group === "built" && (
                <button className={styles.playAct} title={playTitle(picked?.kind)} onClick={() => { if (picked) void startPlay(picked.name, picked.kind, picked.ab_timing); }}
                        disabled={busy || !picked?.kn5_bytes || starting || !acOk}>{starting ? "Starting …" : "▶ Play"}</button>
              )}
              {mine && group === "official" && pickedOfficial && (!picked?.kn5_bytes || pickedOfficial.update) && (
                <button type="button" className={styles.primary} disabled={!!official.installing || busy || !acOk}
                        title={acOk ? "Install this Map2Lap track in Assetto Corsa" : NO_AC}
                        onClick={() => void official.install(pickedOfficial.id)}>
                  {installingPicked ? "Installing …" : picked?.kn5_bytes ? `Update to v${pickedOfficial.version}`
                    : `Install${pickedOfficial.download_bytes ? ` (${fmtBytes(pickedOfficial.download_bytes)})` : ""}`}
                </button>
              )}
              {mine && group === "official" && !!picked?.kn5_bytes && (
                <button className={styles.playAct} title={playTitle(picked.kind)} onClick={() => void startPlay(picked.name, picked.kind, picked.ab_timing)}
                        disabled={busy || starting || !acOk || !!installingPicked}>{starting ? "Starting …" : "▶ Play"}</button>
              )}
              {picked && !busy && !result && (!picked.official || !!picked.kn5_bytes) && <button type="button" className={styles.delete} disabled={checkingRebuild || !!installingPicked}
                onClick={() => void deleteTrack(picked)}>Delete track</button>}
            </div>

          </div>
        </div>
      </aside>

      <main className={`${styles.main} ${tab !== "edit" ? styles.withDetails : ""}`} inert={settingsOpen}>
        <div ref={setSessionHost} className={styles.sessionHost} />
        <div ref={mapSpace} className={styles.mapSpace}>
          {tab === "music" && <div ref={setMusicView} />}
          {tab === "garage" && <div ref={setGarageView} />}
          <div hidden={show3D || kunos || songs || tab === "music" || tab === "garage"}>
            <TrackMap tab={tab} track={track} picked={tab === "multiplayer" ? viewedTrack : picked} move={move}
                      cars={show3D ? undefined : liveRace?.cars} trail={trail} />
          </div>
          {layout && <LayoutMap key={kunosKey(layout)} title={layout.title}
            src={`/api/kunos/${[layout.name, layout.layout].filter(Boolean).map(encodeURIComponent).join("/")}/map.png`} />}
          {song && <LayoutMap key={song.name} title={song.title}
            src={`/api/music/map?song_id=${encodeURIComponent(song.song_id)}&kind=${song.kind}&preset=${song.preset}&track=${encodeURIComponent(song.name)}`} />}
          {show3D && <ErrorBoundary key={sceneTrack.name} message="The 3D race view could not start">
            <Suspense fallback={<TrackLoading title={sceneTrack.title || sceneTrack.name} />}>
              <RaceScene key={sceneTrack.official?.version ?? sceneTrack.built} name={sceneTrack.name} title={sceneTrack.title || sceneTrack.name} live={liveRace} course={sceneCourse}
                         visible={watchingRace} controls={controls} trail={trail} follow={follow} camera={raceCamera} />
            </Suspense>
          </ErrorBoundary>}
          {officialMap && <div role="toolbar" aria-label="Race view" className={styles.raceViewBar}>
            <button type="button" aria-pressed={!show3D} onClick={() => setRaceMode("2d")}>2D map</button>
            <button type="button" aria-pressed={show3D} disabled={!sceneTrack && !raceCourse.name} onClick={() => setRaceMode("3d")}
                    title={sceneTrack ? "View the installed track and live cars" : "Install the matching race track to view it in 3D"}>3D view</button>
            {show3D && <label>Follow
              <select value={follow} onChange={event => {
                const value = event.target.value;
                setCameraChoice({target: value === "free" || value === "leader" ? value : Number(value), raceId: liveRace?.race_id});
              }}>
                <option value="leader">Race leader</option>
                <option value="free">Free camera</option>
                {liveRace?.cars.map(car => <option value={car.slot} key={car.slot}>{car.place} · {car.name}</option>)}
              </select>
            </label>}
            {show3D && <label>Camera
              <select value={raceCamera} disabled={follow === "free"} onChange={event => setRaceCamera(event.target.value as RaceCamera)}>
                <option value="follow">Follow</option>
                <option value="ego">Ego</option>
              </select>
            </label>}
          </div>}
          {hint && <div data-testid="map-hint" className={styles.hint}>{hint}</div>}
          {tab === "multiplayer" && multiplayerKind === "hosted" &&   // (over the map, which stays mounted for the other tabs)
            <div ref={setLobbyList} className={styles.lobbies} aria-label="Open lobbies" role="region" />}
        </div>
        {tab === "multiplayer" && <aside ref={setRaceDetails} className={styles.details} aria-label="Race details" />}
        {tab === "garage" && <aside ref={setGarageDetails} data-garage="" className={styles.details} aria-label="Garage inspector" />}
        {tab === "music" && <aside ref={setMusicDetails} data-testid="track-details" data-music="" className={styles.details} aria-label="Track details" />}
        {(tab === "new" || mine) && <aside data-testid="track-details" className={styles.details} aria-label="Track details">
          {statusCard()}
          {showBuildOptions && <BuildLog box={buildLog} text={build.log} started={status.started} />}
        </aside>}
        {editorSeen && (
          <ErrorBoundary message="The 3D view could not start">
            <Suspense fallback={tab === "edit" && editorTrack ? <TrackLoading title={editorTrack.title} workspace /> : null}>
              <EditorScene key={editSource} source={editSource} song={viewing} routeTrack={!!editing && editing.kind !== "area"} kunos={!!editing?.kunos} name={shownEditTrack} title={editorTrack?.title ?? ""} timedMode={timedMode(editing?.kind, editing?.ab_timing)}
                           taken={tracks.filter(t => t !== editing).map(t => t.title)}
                           built={editorTrack?.built ?? null} buildOptions={editing} visible={tab === "edit"} controls={controls} fileHost={fileHost} savedHost={savedHost} toolsHost={toolsHost}
                           onStatus={reportEditLoad} onSaved={onSaved} onDelete={() => { if (editing) void deleteTrack(editing); }} />
            </Suspense>
          </ErrorBoundary>
        )}
      </main>

      {feedbackOpen && <FeedbackDialog feedback={feedback} close={() => setFeedbackOpen(false)} />}
      {settingsOpen && (
        <SettingsDialog settings={settings} release={release} patch={patch} focusTarget={settingsTarget} busy={busy} controls={controls} onControls={saveControls}
                        onClose={closeSettings} />
      )}
      {playDialog}
      {songDelete.dialog}
      {!feedbackOpen && <ToastHost />}
      {installation && <InstallationToast key={`${settings.settings?.ac_path}:${installation.id}`} notice={installation} hidden={settingsOpen}
        onOpen={openInstallation} onDismiss={() => { if (installation.id.startsWith("csp-version-")) setAcknowledgedCspVersion(installation.id); }} />}
    </>
  );
}
