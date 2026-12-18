import {HINT_COLOURS} from "../aiHints";
import type {ReactNode} from "react";
import type {EditState} from "../state/edits";
import styles from "./ToolPanel.module.css";
import {offeredOn, TOOLS, type Tool, type ToolGroup} from "./toolDefs";

/** One titled group of the sidebar's tools. */
function Section({title, children}: {title: string; children: ReactNode}) {
  return (
    <section className={styles.group}>
      <h3 className={styles.title}>{title}</h3>
      {children}
    </section>
  );
}

/** File actions for the selected track. A missing action keeps its button disabled. */
export function FileButtons({onSave, onSaveAs, onPlay, playLabel = "▶ Play", onDelete, onLibrary}: {
  onSave?: () => void; onSaveAs?: () => void; onPlay?: () => void; playLabel?: string; onDelete?: () => void; onLibrary?: () => void;
}) {
  return (
    <div className={`${styles.tools} ${styles.fileButtons}`}>
      <div className={styles.row}>
        <span className={styles.split}>
          <button type="button" id="edit-save" title="Write this track for Assetto Corsa (Ctrl+S)" disabled={!onSave} onClick={onSave}>Save</button>
          <button type="button" id="edit-save-more" aria-label="Save as new track" title="Save as new track …"
                  disabled={!onSaveAs} onClick={onSaveAs}>▾</button>
        </span>
        <button type="button" id="edit-play" disabled={!onPlay} title="Save now if needed, then choose the drive in Assetto Corsa"
                onClick={onPlay}>{playLabel}</button>
      </div>
      <div className={styles.row}>
        <button type="button" className={styles.danger} disabled={!onDelete} onClick={onDelete}>Delete track</button>
        <button type="button" id="edit-library" title="Textures and objects: import them, paint the picked ground, place models"
                disabled={!onLibrary} onClick={onLibrary}>Library</button>
      </div>
    </div>
  );
}

/** The Editor's tools, by groups: undo and redo with the tools that change nothing, those of the ground and the road, those of objects; one tool at a time as in an
    image editor. tool: the one on. onTool: one was pressed. */
export function ToolPanel({routeTrack = true, kunos = false, aiPanel, save, editable, tool, onUndo, onRedo, onTool, onModels}: {
  routeTrack?: boolean; kunos?: boolean; aiPanel?: ReactNode; save?: EditState["save"]; editable?: boolean; tool?: Tool;
  onUndo?: () => void; onRedo?: () => void; onTool?: (tool: Tool) => void; onModels?: () => void;
}) {
  const buttons = (group: ToolGroup) => (
    <div className={styles.picker}>
      {TOOLS.filter(t => t.group === group && (!t.hintKind || routeTrack) && offeredOn(t.tool, kunos)).map(t => (
        <button type="button" key={t.tool} id={t.id ?? undefined} className={tool === t.tool ? styles.on : ""} aria-pressed={tool === t.tool}
                disabled={!onTool || (!editable && !t.free)} title={t.hint} onClick={() => t.library ? onModels?.() : onTool?.(t.tool)}>
          <span className={styles.buttonLabel}>{t.hintKind && <i aria-hidden="true" className={styles.hintColour} style={{backgroundColor:HINT_COLOURS[t.hintKind]}} />}{t.label}</span>{t.key && <span className={styles.key} aria-hidden="true">{t.key}</span>}
        </button>
      ))}
      {group === "ai" && aiPanel}
    </div>
  );
  return (
    <div id="edit-bar" className={styles.tools} data-kept={save}>
      <Section title="General">
        <div id="edit-history" className={styles.row}>
          <button type="button" disabled={!onUndo} title="Ctrl+Z" onClick={onUndo}>↶ Undo</button>
          <button type="button" disabled={!onRedo} title="Ctrl+Shift+Z" onClick={onRedo}>↷ Redo</button>
        </div>
        {buttons("general")}
      </Section>
      {!kunos && <Section title="Road">{buttons("road")}</Section>}
      {!kunos && <Section title="AI">{buttons("ai")}</Section>}
      {!kunos && <Section title="Terrain">{buttons("terrain")}</Section>}
      <Section title="Objects">{buttons("objects")}</Section>
    </div>
  );
}
