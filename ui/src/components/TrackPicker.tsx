import {useLayoutEffect, useRef, useState} from "react";
import type {TrackGroup} from "../types";
import styles from "./TrackPicker.module.css";

export interface EditorFile {name: string; title: string; edited?: boolean; build_files?: boolean}

const GROUPS = [[false, "Built"], [true, "Edited"]] as const;
const EMPTY = {name: "", title: "Choose a track"};

/** Search installed tracks by title or folder name. Only a confirmed choice changes the Editor. */
export function TrackPicker({tracks, source, choice, onChoose}: {
  tracks: EditorFile[]; source: TrackGroup; choice: string; onChoose: (name: string) => void;
}) {
  const [query, setQuery] = useState<string | null>(null);
  const [cursor, setCursor] = useState(choice);
  const pickerRef = useRef<HTMLSelectElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const restoreFocus = useRef(false);
  const open = query !== null;
  const needle = query?.trim().toLowerCase() ?? "";
  const matches = tracks.filter(t => t.name.toLowerCase().includes(needle) || t.title?.toLowerCase().includes(needle));
  const groups = source === "built" ? GROUPS.map(([edited, label]) => ({
    label, options: matches.filter(t => Boolean(t.edited) === edited),
  })) : [{label: "", options: matches}];
  const option = (t: EditorFile) => <option id={`edit-option-${t.name}`} key={t.name} value={t.name}>{t.title || t.name}</option>;
  const options = [...(needle ? [] : [EMPTY]), ...groups.flatMap(g => g.options)];
  const active = options.find(t => t.name === cursor) ?? options[0];

  useLayoutEffect(() => {
    if (open) field.current?.focus();
    else if (restoreFocus.current) pickerRef.current?.focus();
    restoreFocus.current = false;
  }, [open]);

  function start(value = "") {
    setCursor(value ? "" : choice);
    setQuery(value);
  }
  function close() {
    restoreFocus.current = true;
    setQuery(null);
  }
  function choose(name: string) {
    close();
    onChoose(name);
  }
  return <div className={styles.picker} onBlur={e => {
    if (!e.currentTarget.contains(e.relatedTarget)) setQuery(null);
  }}>
    {open && <input ref={field} type="text" role="combobox" aria-label="Track" aria-expanded="true"
      aria-controls="edit-track" aria-autocomplete="list" aria-activedescendant={active && `edit-option-${active.name}`}
      placeholder="Search tracks…" autoComplete="off" value={query} onChange={e => { setCursor(""); setQuery(e.target.value); }}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === "Escape") { e.preventDefault(); close(); }
        if (e.key === "Enter") { e.preventDefault(); if (active) choose(active.name); }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const index = options.indexOf(active);
          const next = options[index + (e.key === "ArrowDown" ? 1 : -1)];
          if (next) setCursor(next.name);
        }
      }} />}
    <select ref={pickerRef} id="edit-track" className={open ? styles.list : styles.track}
      aria-label={open ? "Matching tracks" : "Track"} aria-expanded={open ? undefined : false}
      size={open ? Math.max(2, Math.min(9, options.length + groups.filter(g => g.options.length).length)) : undefined}
      tabIndex={open ? -1 : 0} value={open ? active?.name ?? "" : choice}
      onMouseDown={e => { if (!open) e.preventDefault(); }}
      onClick={e => {
        if (!open) start();
        else if (e.target instanceof HTMLOptionElement) choose(e.target.value);
      }}
      onKeyDown={e => {
        if (open || e.ctrlKey || e.metaKey || e.key === "Tab") return;
        if (["Enter", " ", "ArrowUp", "ArrowDown", "F4"].includes(e.key)) { e.preventDefault(); start(); }
        else if (e.key.length === 1 && !e.altKey) { e.preventDefault(); start(e.key); }
      }}
      onChange={e => { if (!open) onChoose(e.target.value); }}>
      {!needle && <option id="edit-option-" value="">{EMPTY.title}</option>}
      {groups.map(g => g.label ? g.options.length > 0 && <optgroup key={g.label} label={g.label}>{g.options.map(option)}</optgroup>
        : g.options.map(option))}
    </select>
    {open && !options.length && <div className={styles.noMatch} role="status">No matching tracks</div>}
  </div>;
}
