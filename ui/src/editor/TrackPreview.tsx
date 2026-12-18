import {useEffect, useMemo, useState} from "react";
import {createPortal} from "react-dom";
import {KIND_LABELS, settingLabel} from "../musicSettings";
import type {MusicTrack, TrackGroup} from "../types";
import type {TrackView} from "./scene/view";
import {useCamera} from "./tools/Camera";
import type {SongProfile} from "./types";
import styles from "./TrackPreview.module.css";

const clock = (s: number) => `${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2, "0")}`;
const km = (m: number) => `${(m/1000).toFixed(2)} km`;
const percent = (energy: number) => `${Math.round(energy*100)}%`;

/** Find the song window under the camera. The pace varies with the energy. */
function sample(points: SongProfile["points"], metre: number) {
  let lo = 0, hi = points.length - 1;
  while (hi-lo > 1) {
    const mid = (lo+hi) >> 1;
    if (points[mid][0] <= metre) lo = mid;
    else hi = mid;
  }
  const [m, t, energy] = points[lo], [next, end] = points[hi];
  const share = Math.min(1, Math.max(0, (metre-m)/(next-m || 1)));
  return {time: t + share*(end-t), energy};
}

/** Average windows in each column of the chart, measured along the road. */
function curve(points: SongProfile["points"], length: number) {
  const columns = 320;   // About one sample per pixel of sidebar width.
  let index = 0, path = "M0 100";
  for (let i = 0; i < columns; i++) {
    const start = index;
    let sum = 0;
    while (index < points.length-1 && points[index][0] < (i+1)*length/columns) sum += points[index++][2];
    const value = index > start ? sum/(index-start) : points[Math.max(0, index-1)][2];
    path += ` L${i} ${Math.round(100-100*value)}`;
  }
  return path+" L320 100 Z";
}

function Energy({profile, metre, view}: {profile: SongProfile; metre: number; view: TrackView}) {
  const {points, sections} = profile;
  const [length, duration] = points[points.length-1];
  const path = useMemo(() => curve(points, length), [points, length]);
  const {time, energy} = sample(points, metre);
  const position = Math.min(1, metre/length);
  const active = sections.reduce((last, s, i) => s.metre <= metre ? i : last, -1);
  return <>
    <div className={styles.row}><strong>Song energy</strong><b>{percent(energy)}</b></div>
    <div className={styles.chart}>
      <svg viewBox="0 0 320 100" preserveAspectRatio="none" aria-hidden="true">
        <path d={path} fill="var(--accent)" opacity=".55" />
        {sections.slice(1).map(s => <line key={s.time} x1={320*s.metre/length} x2={320*s.metre/length} y2="100" stroke="var(--text)" strokeOpacity=".5" strokeDasharray="3 3" />)}
        <line x1={320*position} x2={320*position} y2="100" stroke="var(--text)" strokeWidth="2" />
      </svg>
      <input type="range" min="0" max="1000" value={Math.round(1000*position)} aria-label="Song position"
        aria-valuetext={`${clock(time)} · ${km(metre)}`} onChange={e => {
          // The song and camera sum route lengths separately. Clamp End to the camera's exact finish so Ride restarts.
          const fraction = e.target.valueAsNumber / 1000;
          view.seekRide(fraction === 1 ? Infinity : length * fraction);
        }} />
    </div>
    <div className={styles.row}><span>{clock(time)} / {clock(duration)}</span><span>{km(metre)} / {km(length)}</span></div>
    {!!sections.length && <div className={styles.parts}>
      <div className={styles.row}><strong>Sections</strong><span>Mean energy</span></div>
      {sections.map((s, i) => <button key={s.time} type="button" className={styles.part} aria-current={i === active}
        onClick={() => { view.seekRide(s.metre); view.focus(); }}>
        <span>{clock(s.time)}</span><span>{km(s.metre)}</span>
        <span className={styles.bar}><span style={{width: percent(s.energy)}} /></span><b>{percent(s.energy)}</b>
      </button>)}
    </div>}
  </>;
}

/** Read-only camera controls, with a timeline when the track came from a song. */
export function TrackPreview({view, song, source, visible, sidebar}: {view: TrackView; song?: MusicTrack; source: TrackGroup; visible: boolean; sidebar: HTMLElement | null}) {
  const [note, setNote] = useState<string | null>(null);
  const camera = useCamera({view, enabled: visible, onNote: setNote});
  const profile = view.songProfile;
  useEffect(() => {
    view.setWheelTaken(true);
    view.setToolWheel(camera.wheel);
    return () => { view.setWheelTaken(false); view.setToolWheel(() => {}); };
  }, [view, camera.wheel]);
  useEffect(() => {
    if (!visible) return;
    // Riding supplies its own metre. Limit nearest-road searches in free flight on long stages.
    const timer = window.setInterval(() => view.updateFreePosition(), 250);
    return () => window.clearInterval(timer);
  }, [view, visible]);
  return <>
    {camera.controller.options}
    {sidebar && createPortal(<section className={styles.panel} aria-label={song ? "Song preview" : "Track preview"}>
      <div className={styles.row}><strong>{song ? `${KIND_LABELS[song.kind]} ${settingLabel(song.kind, song.setting)} · ${song.preset_label}`
        : source === "kunos" ? "Kunos" : "Map2Lap"}</strong><span>View only</span></div>
      <p className="small muted">Fly with W A S D, zoom with the wheel and drag the middle mouse button to look around.</p>
      {note && <span role="status">{note}</span>}
      {profile ? <Energy profile={profile} metre={camera.metre ?? 0} view={view} /> : song && <p className="small muted">No saved song analysis available.</p>}
    </section>, sidebar)}
  </>;
}
