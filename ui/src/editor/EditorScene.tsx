// The 3D view over the map. Loaded on the Editor tab's first visit (with three.js: most of the page's bytes).
import {useCallback, useEffect, useRef, useState} from "react";
import {createPortal} from "react-dom";
import type {MusicTrack, TrackGroup, TimedMode, TrackBuildOptions} from "../types";
import {TrackPreview} from "./TrackPreview";
import type {Controls} from "./scene/controls";
import styles from "./EditorScene.module.css";
import {EditTools} from "./EditTools";
import {TrackView, type Say} from "./scene/view";
import {PointerInfo} from "./inspector/PointerInfo";
import {InspectorPanel} from "./inspector/Inspector";
import {FileButtons, ToolPanel} from "./tools/ToolPanel";
import {TrackLoading} from "./TrackLoading";
import {EmptyWorkspace} from "./EmptyWorkspace";
import type {SelectionRectangle} from "./scene/marquee";

/** The track name in 3D; built: when it was built, built again it loads again (a Save leaves it: the view shows the track's
    source). title: its title, taken: the other tracks'. visible: its tab is open. controls: how it moves. fileHost, toolsHost: where in the sidebar its buttons are drawn.
    onStatus gets what is loading; onSaved the track saved, by its name (a copy: another one); onDelete: its Delete was pressed. */
export default function EditorScene({name, title, song, source = "built", routeTrack, kunos = false, timedMode, taken, built, buildOptions, visible, controls, fileHost, savedHost, toolsHost, onStatus, onSaved, onDelete}: {
  name: string;
  song?: MusicTrack;
  source?: TrackGroup;
  title: string;
  routeTrack: boolean;
  kunos?: boolean;
  timedMode?: TimedMode;
  taken: string[];
  built: number | null;
  buildOptions?: TrackBuildOptions;
  visible: boolean;
  controls: Controls;
  fileHost: HTMLElement | null;
  savedHost: HTMLElement | null;
  toolsHost: HTMLElement | null;
  onStatus: Say;
  onSaved: (name: string) => void;
  onDelete: () => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<TrackView | null>(null);
  const [previewed, setPreviewed] = useState<string | null>(null);
  const [rectangle, setRectangle] = useState<SelectionRectangle | null>(null);
  const [inspectorHost, setInspectorHost] = useState<HTMLDivElement | null>(null);

  const hasTrack = !!name;
  const readOnly = source !== "built";
  useEffect(() => {
    if (!hasTrack) return;
    const v = new TrackView(host.current!, source === "kunos" ? "kunos" : readOnly);
    v.setSelectionRectangle(setRectangle);
    setView(v);
    return () => { v.dispose(); setView(null); setPreviewed(null); };
  }, [hasTrack, readOnly, source]);

  useEffect(() => { view?.show(visible); }, [view, visible]);

  useEffect(() => { view?.setControls(controls); }, [view, controls]);

  const trackKey = JSON.stringify([name, built]);
  const [loaded, setLoaded] = useState<string | null>(null);
  const report = useCallback<Say>((text, progress, about) => {
    if (progress === null) setPreviewed(null);
    else if (about?.failed !== undefined) setPreviewed(trackKey);
    setLoaded(progress === undefined && !about?.failed && name ? trackKey : null);
    onStatus(text, progress, about);
  }, [trackKey, name, onStatus]);
  const openTrack = useCallback(() => {
    if (name) void view?.open(name, report, () => setPreviewed(trackKey));
    else onStatus("");
  }, [view, name, report, trackKey, onStatus]);
  useEffect(openTrack, [openTrack]);

  return (
    <div className={`${styles.layout}${readOnly ? ` ${styles.preview}` : ""}`} hidden={!visible}>
      <div id="scene" className={styles.scene}>
        {name ? <div className={styles.view} ref={host} onKeyDown={readOnly ? e => {
          if (e.key === "Escape") view?.stopRide();
          if (e.key === "Home") { e.preventDefault(); view?.home(); }
        } : undefined} /> : <EmptyWorkspace />}
        {rectangle && <div className={styles.rectangle} aria-label="Selection rectangle"
          style={{left: rectangle.x, top: rectangle.y, width: rectangle.width, height: rectangle.height}} />}
        {view && readOnly && loaded === trackKey && <TrackPreview source={source} key={trackKey} view={view} song={song} visible={visible} sidebar={toolsHost} />}
        {view && name && !readOnly && <PointerInfo key={trackKey} view={view} />}
      {view && name && !readOnly && <EditTools loaded={loaded === trackKey} routeTrack={routeTrack} kunos={kunos} key={`${name} ${built}`} name={name} title={title} timedMode={timedMode} visible={visible} taken={taken} view={view} fileHost={fileHost} savedHost={savedHost} toolsHost={toolsHost} elevationSpeed={controls.elevationSpeed}
                                  inspectorHost={inspectorHost} buildOptions={buildOptions}
                                  reopen={openTrack} onSaved={onSaved} onDelete={onDelete} />}
      </div>
      {name && previewed !== trackKey && <TrackLoading title={title || name} />}
      {!readOnly && <div className={styles.inspectorHost} ref={setInspectorHost}>{!name && <InspectorPanel />}</div>}
      {!readOnly && !name && fileHost && createPortal(<FileButtons />, fileHost)}
      {!readOnly && !name && toolsHost && createPortal(<ToolPanel />, toolsHost)}
    </div>
  );
}
