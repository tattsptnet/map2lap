import {useEffect, useRef, useState} from "react";
import {TrackLoading} from "../editor/TrackLoading";
import {TrackView} from "../editor/scene/view";
import {RaceCars, type SlotAppearance} from "../editor/scene/raceCars";
import {fetchJson, MeshFetchError} from "../editor/scene/requests";
import type {Controls} from "../editor/scene/controls";
import {DEFAULT_WEATHER} from "../editor/scene/weather";
import type {MapCourse} from "./Multiplayer";
import type {FollowTarget, LiveRace, LiveTrail, RaceCamera} from "./liveRace";
import styles from "./RaceScene.module.css";

interface GridAppearance {
  race_id: string; cars: SlotAppearance[]; conditions?: MapCourse["conditions"]; sun_angle?: number;
}

export default function RaceScene({name, title, live, course, trail, controls, visible, follow, camera}: {
  name: string; title: string; live: LiveRace | null; course?: MapCourse; trail: LiveTrail; controls: Controls; visible: boolean; follow: FollowTarget;
  camera: RaceCamera;
}) {
  const host = useRef<HTMLDivElement>(null), labels = useRef<HTMLDivElement>(null);
  const view = useRef<TrackView | null>(null), cars = useRef<RaceCars | null>(null);
  const [opening, setOpening] = useState(true);
  const [status, setStatus] = useState("Reading the track …");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const scene = new TrackView(host.current!, true);
    view.current = scene;
    cars.current = new RaceCars(labels.current!, trail);
    scene.showRaceCars(cars.current);
    scene.setViewFailed(setError);
    void scene.open(name, (text, progress, about) => {
      if (progress === null) setOpening(true);
      else if (about?.failed !== undefined) setOpening(false);
      setStatus(progress !== undefined || about?.failed || about?.limited ? text : "");
    }, () => setOpening(false));
    return () => { scene.dispose(); cars.current = null; view.current = null; };
  }, [name, trail]);
  useEffect(() => view.current?.setControls(controls), [controls, name, trail]);
  useEffect(() => view.current?.show(visible), [visible, name, trail]);
  useEffect(() => cars.current?.follow(follow, camera), [follow, camera, name, trail]);
  const raceId = live?.race_id;
  const [gridSetup, setGridSetup] = useState<Pick<GridAppearance, "race_id" | "conditions" | "sun_angle"> | null>(null);
  const activeSetup = gridSetup?.race_id === (raceId ?? course?.raceId) ? gridSetup : null;
  const conditions = activeSetup?.conditions ?? course?.conditions;
  // The actual AC join angle takes over from the scheduled track-local clock once the grid exists.
  const hour = activeSetup?.sun_angle != null ? 13 + activeSetup.sun_angle / 16 : (course?.timeMinutes ?? 16 * 60) / 60;
  useEffect(() => view.current?.setWeather({...DEFAULT_WEATHER, ...conditions}), [conditions, name, trail]);
  useEffect(() => view.current?.setClock(hour), [hour, name, trail]);
  useEffect(() => {
    const markers = cars.current;
    if (!markers || !raceId) return;
    const abort = new AbortController();
    let retry: ReturnType<typeof setTimeout>;
    const readGrid = async () => {
      try {
        const grid = await fetchJson<GridAppearance>("/api/multiplayer/appearance", abort.signal);
        if (grid.race_id !== raceId) throw new Error("Race grid changed");
        if (!abort.signal.aborted) {
          setGridSetup({race_id: grid.race_id, conditions: grid.conditions, sun_angle: grid.sun_angle});
          markers.setGrid(grid.cars);
        }
      } catch (error) {
        if (error instanceof MeshFetchError && error.status === 404) return;
        if (!abort.signal.aborted) retry = setTimeout(readGrid, 5000);
      }
    };
    void readGrid();
    return () => { abort.abort(); clearTimeout(retry); markers.clearGrid(); };
  }, [raceId, name, trail]);
  useEffect(() => cars.current?.update(live), [live, name, trail]);

  return <section className={styles.scene} aria-label="3D race view">
    <div className={styles.canvas} ref={host} />
    <div className={styles.labels} ref={labels} />
    {opening && !error ? <TrackLoading title={title} /> : (error || status) && <div role="status" className={styles.status}>{error || status}</div>}
  </section>;
}
