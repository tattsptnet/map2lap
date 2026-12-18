import {Seg} from "./Seg";
import {TOOLS} from "../editor/tools/toolDefs";
import {useEffect, useRef, useState, type ReactNode} from "react";
import {get, post} from "../api";
import {DEFAULT_CONTROLS, ELEVATION_SPEED_RANGE, MEMORY_RANGE, SPEED_RANGE, SPEEDS, type Controls} from "../editor/scene/controls";
import {fmtBytes} from "../format";
import type {useRelease} from "../hooks/useRelease";
import type {useSettings} from "../hooks/useSettings";
import styles from "./SettingsDialog.module.css";
import {CspSettings} from "./CspSettings";
import type {useCspStatus} from "../hooks/useCspStatus";
import type {InstallationTarget} from "./installationNotice";

const CACHE_CAPS = [5, 10, 20, 50, 100, 0];     // GB (0: no limit)

function Group({title, children}: {title: string; children: ReactNode}) {
  return <div className={styles.group}><h3 data-testid="settings-group-title">{title}</h3>{children}</div>;
}

function Installation({settings: s, release, patch}: {settings: ReturnType<typeof useSettings>; release: ReturnType<typeof useRelease>;
  patch: ReturnType<typeof useCspStatus>}) {
  const {note} = release;
  const browse = useRef<HTMLButtonElement>(null);
  const {folder, settings} = s;
  const path = folder?.path ?? settings?.ac_path ?? "";
  const error = folder?.error;
  const status = error || (s.browsing ? "Choosing a folder…" : folder?.saving ? "Checking folder…"
    : folder ? "Press Enter to save or leave the field to apply." : !settings ? "Reading settings…"
    : settings.ac_ok ? "✓ Assetto Corsa found – tracks are installed here" : "✗ No Assetto Corsa folder there");
  return (
    <Group title="Installation">
      <div className={`${styles.pathRow} ${styles.verRow}`}>
        <span>Map2Lap {s.settings?.version}</span>
        <button disabled={release.working} onClick={() => void (release.installTo ? release.install() : release.check())}>
          {release.installTo ? `Install ${release.installTo}` : "Check for updates"}
        </button>
      </div>
      <p id="upd-status" className={`small ${styles.releaseNote} ${note.tone === "ok" ? styles.good : note.tone === "bad" ? styles.fault : ""}`}>
        {note.text}{note.link && <a href={note.link.url} target="_blank" rel="noopener">{note.link.text}</a>}
      </p>
      <div className="label-row"><label htmlFor="ac">Assetto Corsa folder</label></div>
      <div className={styles.pathRow}>
        <input id="ac" type="text" spellCheck={false} aria-describedby="ac-status" aria-invalid={!!error}
               readOnly={s.browsing} value={path} onChange={e => s.setFolder({path: e.target.value})}
               onBlur={e => {
                 if (folder && !folder.saving && !error && e.relatedTarget !== browse.current) void s.choose(path);
               }}
               onKeyDown={e => {
                 if (e.key === "Enter" && !e.nativeEvent.isComposing && !folder?.saving && !s.browsing) {
                   e.preventDefault();
                   void s.choose(path);
                 }
               }} />
        <button ref={browse} disabled={s.browsing || folder?.saving} onClick={() => void s.browse()}>Browse …</button>
      </div>
      <p id="ac-status" data-testid="settings-ac-status" role="status"
         className={`small ${styles.folderStatus} ${error ? styles.fault : folder || !settings ? "muted" : settings.ac_ok ? styles.good : styles.fault}`}>
        {status}
        {error && settings?.ac_ok && <span className="muted">Tracks still go to {settings.ac_path}</span>}
      </p>
      {error && <div className={styles.folderActions}>
        <button type="button" disabled={s.browsing} onClick={() => void s.choose(path)}>Try again</button>
        <button type="button" disabled={s.browsing} onClick={() => s.setFolder(null)}>Revert</button>
      </div>}
      {s.notice && <p role="alert" className={`small ${styles.folderStatus} ${styles.fault}`}>{s.notice}</p>}
      {!folder && settings?.ac_ok && <CspSettings key={settings.ac_path} path={settings.ac_path} patch={patch} />}
    </Group>
  );
}

function BuildSpeed({settings: s}: {settings: ReturnType<typeof useSettings>}) {
  const [moving, setMoving] = useState<number | null>(null);
  const threads = s.settings?.threads ?? 2, pct = moving ?? s.settings?.cores ?? 75;
  // as parallel.workers: the share of the threads, at most all but one
  const n = Math.max(1, Math.min(threads - 1, Math.round(threads * pct / 100)));
  const commit = () => {
    if (moving === null) return;
    void s.save({cores: moving}).then(() => setMoving(null));
  };
  return (
    <Group title="Build speed">
      <div className="label-row"><span>CPU usage</span><span className="val">{pct} %</span></div>
      <input type="range" min={5} max={100} step={5} value={pct} aria-label="CPU usage"
             onChange={e => setMoving(+e.target.value)} onPointerUp={commit} onKeyUp={commit} />
      <p className="small muted">Up to {n} of {threads} threads at once (fewer if memory is short). Applies to the next build.</p>
    </Group>
  );
}

/** Bytes the server counts (every file: a moment) and can delete: the shown line and its deleting. */
function useStoredBytes(url: string, clearUrl: string) {
  const [bytes, setBytes] = useState<number | null>(null);
  const [line, setLine] = useState("counting …");
  const [clearing, setClearing] = useState(false);

  useEffect(() => {
    let alive = true;
    get<{bytes: number}>(url).then(r => {
      if (!alive) return;
      setBytes(r?.bytes ?? null);
      setLine(r ? fmtBytes(r.bytes) : "");
    });
    return () => { alive = false; };
  }, [url]);

  const clear = async (saying: string) => {
    setClearing(true);
    setLine(saying);
    const r = await post<{bytes: number}>(clearUrl);
    setClearing(false);
    setBytes(r.bytes ?? 0);
    setLine(r.error ? `✗ ${r.error}` : fmtBytes(r.bytes ?? 0));
  };

  return {bytes, line, clearing, clear};
}

function Storage({settings: s, busy}: {settings: ReturnType<typeof useSettings>; busy: boolean}) {
  const cache = useStoredBytes("/api/cache", "/api/cache/clear");
  const cap = s.settings?.cache_gb ?? 20;
  const caps = CACHE_CAPS.includes(cap) ? CACHE_CAPS : [...CACHE_CAPS, cap];
  return (
    <Group title="Storage">
      <div className="label-row"><span>Map data</span><span className="val">{cache.line}</span></div>
      <div className={styles.pathRow}>
        <select aria-label="Map data limit" value={cap} onChange={e => void s.save({cache_gb: +e.target.value})}>
          {caps.map(gb => <option key={gb} value={gb}>{gb ? `Keep up to ${gb} GB` : "No limit"}</option>)}
        </select>
        <button disabled={busy || cache.clearing} onClick={() => {
          if (confirm("Delete all downloaded map data? Builds download what they need again.")) void cache.clear("clearing …");
        }}>Clear now</button>
      </div>
      <p className="small muted">Downloaded maps are kept, so the same area builds faster next time. Above the limit the
        oldest goes first.</p>
    </Group>
  );
}

function BuildFiles({settings: s, busy}: {settings: ReturnType<typeof useSettings>; busy: boolean}) {
  const files = useStoredBytes("/api/buildfiles", "/api/buildfiles/clear");
  return (
    <Group title="Build files">
      <label className={styles.check}>
        <input type="checkbox" checked={!s.settings?.clean} onChange={e => void s.save({clean: !e.target.checked})} /> Keep build files
      </label>
      <p className="small muted">Keep the build log and intermediate files for diagnosing problems. The Editor uses the
        installed track and its editing data. This setting applies to the next build.</p>
      <div className={`${styles.pathRow} ${styles.verRow}`}>
        <span>All build files: <span className="val">{files.line}</span></span>
        <button disabled={busy || files.clearing} onClick={() => {
          if (confirm(`Delete the build files (${fmtBytes(files.bytes ?? 0)})? Your tracks in Assetto Corsa, the map data and your settings stay. A track under Built gets them back when it is built again.`)) {
            void files.clear("deleting …");
          }
        }}>Delete</button>
      </div>
    </Group>
  );
}

/** How the 3D view moves: applies at once, kept by this browser. */
function ControlsGroup({controls, onChange}: {controls: Controls; onChange: (c: Controls) => void}) {
  const changed = JSON.stringify(controls) !== JSON.stringify(DEFAULT_CONTROLS);
  return (
    <Group title="Controls">
      {SPEEDS.map(({name, label}) => (
        <div key={name} className="field">
          <div className="label-row"><span>{label}</span><span className="val">{controls[name]} %</span></div>
          <input id={`control-${name}`} type="range" min={SPEED_RANGE[0]} max={SPEED_RANGE[1]} step={SPEED_RANGE[2]}
                 value={controls[name]} aria-label={label}
                 onChange={e => onChange({...controls, [name]: +e.target.value})} />
        </div>
      ))}
      <div className="field">
        <div className="label-row"><span>Elevation while held</span><span className="val">{controls.elevationSpeed} cm/s</span></div>
        <input id="control-elevation-speed" type="range" min={ELEVATION_SPEED_RANGE[0]} max={ELEVATION_SPEED_RANGE[1]} step={ELEVATION_SPEED_RANGE[2]}
               value={controls.elevationSpeed} aria-label="Elevation while held"
               onChange={e => onChange({...controls, elevationSpeed: +e.target.value})} />
      </div>
      <label className={styles.check}>
        <input id="control-invert" type="checkbox" checked={controls.invertLook}
               onChange={e => onChange({...controls, invertLook: e.target.checked})} /> Invert up and down when looking around
      </label>
      <button id="control-reset" className="add-stop" disabled={!changed} onClick={() => onChange(DEFAULT_CONTROLS)}>
        Reset to defaults
      </button>
    </Group>
  );
}

// (what ui/src/editor/scene/navigation.ts and EditTools.tsx answer to)
const KEYS: {title: string; rows: [string, string][]}[] = [
  {title: "Camera", rows: [
    ["W A S D", "Move over the ground, at the same height"],
    ["Right drag", "Take the ground along"],
    ["Wheel", "Zoom towards the mouse"],
    ["Wheel held, drag", "Turn and tilt around the view's middle"],
    ["K", "Camera tool: follow the route or ride automatically"],
    ["Home", "Reset the camera to the first view"],
  ]},
  {title: "Objects", rows: [
    ["V", "Select: click an object"],
    ["Left drag", "Select objects in a rectangle; Add or Ctrl keeps existing picks"],
    ["Shift+Click", "Select all matching objects or ground areas, including separate ones"],
    ["Ctrl+Click", "Add to the selection, or remove an object from it"],
    ["Right click", "Its menu: Move, Duplicate, Mark all of its sort, Delete"],
    ["T", "Transform: move selected objects together; walls edit their top in Options"],
    ["E", "Edit the selected house or surface"],
    ["Q", "Insert: open the object library to import or place a model"],
    ["C", "Copy: pick once, then click to place repeatedly"],
    ["Delete", "Delete the selection or marked objects"],
    ["X", "Delete the selection; with nothing selected, toggle click-to-delete"],
  ]},
  {title: "Terrain", rows: [
    ["R", "Smooth road: mark a road region, add points for branches, then raise strength from 0%; changes apply automatically"],
    ["H", "Elevation: on and off"],
  ]},
  {title: "AI", rows: [
    ...TOOLS.filter(t => t.group === "ai" && t.key).map((t): [string,string] => [t.key!, t.label]),
    ["Shift+Wheel", "Hint value in fine steps, or left reserve for Danger zone"],
    ["Ctrl+Wheel", "Hint value in coarse steps, or right reserve for Danger zone"],
    ["Click a coloured hint", "Open its tool and select the zone"],
    ["Shift+Click", "Start a hint or redraw inside another hint"],
    ["Alt+Wheel", "Visit the next or previous hint of the active type"],
  ]},
  {title: "Tool options", rows: [
    ["Shift", "First tool option; Elevation: reverse direction"],
    ["Shift+Wheel", "Smooth road: strength; Road camera: route; Move/Copy: turn"],
    ["Ctrl+Wheel", "Elevation: radius; Smooth road: terrain transition; Road camera/Move/Copy: height"],
    ["Alt+Wheel", "Elevation: height; Camera: speed; Move/Copy: size"],
    ["Ctrl+Alt+Wheel", "Elevation: soft edge"],
  ]},
  {title: "General", rows: [
    ["Esc", "Back to Select; end the active tool or close its menu"],
    ["Ctrl+Z", "Undo"], ["Ctrl+Shift+Z, Ctrl+Y", "Redo"], ["Ctrl+S", "Save the track"],
  ]},
];

/** The Editor's keys and mouse, while the 3D view has the focus (a click into it). */
function Keys() {
  return (
    <Group title="Keys and mouse">
      <div id="editor-keys" className={styles.keySections}>
        {KEYS.map(({title, rows}) => <table key={title} className={styles.keys}>
          <caption>{title}</caption>
          <tbody>{rows.map(([key, what]) => <tr key={key}><th scope="row"><kbd>{key}</kbd></th><td>{what}</td></tr>)}</tbody>
        </table>)}
      </div>
    </Group>
  );
}

/** What the 3D view shows and how much memory it may take. */
function View3D({controls, onChange}: {controls: Controls; onChange: (c: Controls) => void}) {
  return (
    <Group title="3D view">
      <div className="field">
        <div className="label-row"><span>Memory limit</span><span className="val">{controls.memoryGb} GB</span></div>
        <input id="control-memory" type="range" min={MEMORY_RANGE[0]} max={MEMORY_RANGE[1]} step={MEMORY_RANGE[2]}
               value={controls.memoryGb} aria-label="Memory limit"
               onChange={e => onChange({...controls, memoryGb: +e.target.value})} />
      </div>
      <p className="small muted">About what the 3D view may take for a track. Above it, only the parts nearest the start load,
        some without their textures. A limit too high for this computer can crash the browser tab. Applies the next time a
        track loads.</p>
      <p className="small muted">Light and water are simpler here than in Assetto Corsa: the drive decides how a track looks.</p>
    </Group>
  );
}

function Testing({settings: s}: {settings: ReturnType<typeof useSettings>}) {
  return (
    <Group title="Testing">
      <label className={styles.check}>
        <input type="checkbox" checked={Boolean(s.settings?.debug_app)} onChange={e => void s.save({debug_app: e.target.checked})} /> Track Debug app in Assetto Corsa
      </label>
      <p className="small muted">A CSP app (in the app bar while driving): shows the metre along the route, <b>F10</b> (or
        a wheel button set in the app) marks a spot (with the drive around it and a screenshot), “Start recording” records
        the whole drive. Each session gets its own folder in Documents\Assetto Corsa\map2lap_debug – attach that folder to
        a bug report.</p>
    </Group>
  );
}

const TABS = [["general", "General"], ["map2lap", "Map2Lap"], ["editor", "Editor"]] as const;

/** Settings: the gear's popup over the page, always the same height (switching its tabs doesn't jump); closed by its ×, a
    click beside it or Esc. Mounted while open; all its tabs stay mounted (what the server counted stays). */
export function SettingsDialog({settings, release, patch, focusTarget, busy, controls, onControls, onClose}: {
  settings: ReturnType<typeof useSettings>;
  release: ReturnType<typeof useRelease>;
  patch: ReturnType<typeof useCspStatus>;
  focusTarget: InstallationTarget | null;
  busy: boolean;
  controls: Controls;
  onControls: (c: Controls) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("general");
  const dialog = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!focusTarget) return;
    const frame = requestAnimationFrame(() => {
      const target = dialog.current?.querySelector<HTMLElement>(focusTarget === "ac" ? "#ac" : "#csp-settings button");
      target?.focus();
      target?.scrollIntoView({block: "nearest"});
    });
    return () => cancelAnimationFrame(frame);
  }, [focusTarget]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div id="settings-back" data-testid="settings-backdrop" className={styles.back} onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <section ref={dialog} id="settings" data-testid="settings-dialog" className={styles.dialog} role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <div className={styles.head}>
          <b id="settings-title">Settings</b>
          <button id="settings-close" data-testid="settings-close" className={styles.close} title="Close" aria-label="Close settings" onClick={onClose}>×</button>
        </div>
        <Seg choices={TABS} value={tab} onChoose={setTab}
          tabs={{label: "Settings", buttonPrefix: "set-", panelPrefix: "settings-panel-", testPrefix: "settings-tab-"}} />
        <div className={styles.tab} role="tabpanel" id="settings-panel-general" aria-labelledby="set-general" hidden={tab !== "general"}>
          <Installation settings={settings} release={release} patch={patch} />
          <BuildSpeed settings={settings} />
          <Storage settings={settings} busy={busy} />
          <Testing settings={settings} />
        </div>
        <div className={styles.tab} role="tabpanel" id="settings-panel-map2lap" aria-labelledby="set-map2lap" hidden={tab !== "map2lap"}>
          <Group title="Weather">
            <label className={styles.check}>
              <input type="checkbox" checked={settings.settings?.weather_effects ?? true}
                onChange={e => void settings.save({weather_effects: e.target.checked})} />Map2Lap weather effects
            </label>
            <p className="small muted">Adds rain, snow and windscreen effects in Assetto Corsa. Turn off when using CSP Preview’s own effects. Applies on the next Play.</p>
          </Group>
        </div>
        <div className={styles.tab} role="tabpanel" id="settings-panel-editor" aria-labelledby="set-editor" hidden={tab !== "editor"}>
          <div className={styles.viewSettings}>
            <BuildFiles settings={settings} busy={busy} />
            <View3D controls={controls} onChange={onControls} />
          </div>
          <ControlsGroup controls={controls} onChange={onControls} />
          <Keys />
        </div>
      </section>
    </div>
  );
}
