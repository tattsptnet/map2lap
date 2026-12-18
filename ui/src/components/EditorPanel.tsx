import type {Ref} from "react";
import {TRACK_SOURCES} from "./MyTracksPane";
import {Seg} from "./Seg";
import type {EditorLoadStatus, TrackGroup} from "../types";
import styles from "./EditorPanel.module.css";
import {TrackPicker, type EditorFile} from "./TrackPicker";

/** The Editor tab's sidebar: File with the track to show, what is loading (a line of its own: nothing moves; its bar is a toast) and its Save and Play, the places the 3D view's buttons
    are drawn into (fileRef, toolsRef with the help: there while the page is, hidden with the tab, as the view keeps its state). */
export function EditorPanel({tracks, source, onSource, choice, status, hidden, fileRef, savedRef, toolsRef, onChoose, importing = false, onImport}: {tracks: EditorFile[]; source: TrackGroup; onSource: (source: TrackGroup) => void; choice: string; status: EditorLoadStatus; hidden: boolean;
                                                                                                      importing?: boolean; onImport?: () => void;
                                                                                                      fileRef: Ref<HTMLDivElement>; toolsRef: Ref<HTMLDivElement>;
                                                                                                      savedRef: Ref<HTMLSpanElement>;
                                                                                                      onChoose: (name: string) => void}) {
  return (
    <section id="editor" className="view" hidden={hidden}>
      <div className={styles.scroll}>
        <section className={styles.file}>
          <Seg choices={TRACK_SOURCES} value={source} onChoose={onSource} />
          <h3 className={styles.title}>File</h3>
          <TrackPicker tracks={tracks} key={source} source={source} choice={choice} onChoose={onChoose} />
          <div className={`small muted ${styles.status}`}>
            <span id="edit-status">{status.text}</span>
            <span id="edit-saved" ref={savedRef} />
          </div>
          {source === "built" && tracks.some(t => t.name === choice && !t.build_files && !t.edited) && (
            <p id="edit-note" className="small muted">This track’s build files are gone. The Editor uses the installed track
              and its editing data.</p>
          )}
          {source === "kunos" && choice && onImport && (
            <button type="button" data-testid="kunos-import" disabled={importing} onClick={onImport}
              title="Copy this layout into a new track under Built that the Editor can change. The Kunos track stays as it is.">
              {importing ? "Importing…" : "Import"}</button>
          )}
          <div ref={fileRef} />
        </section>
        <div ref={toolsRef} />
      </div>
    </section>
  );
}
