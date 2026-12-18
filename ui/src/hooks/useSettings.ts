import {useEffect, useRef, useState} from "react";
import {get, post} from "../api";
import type {Settings} from "../types";

type FolderEdit = {path: string; saving?: boolean; error?: string};

/** Only a confirmed AC folder may reach the Garage, the CSP installer or a track build. */
export function useSettings() {
  const [saved, setSaved] = useState<Settings | null>(null);
  const [pending, setPending] = useState<Partial<Settings>[]>([]);
  const [folder, setFolder] = useState<FolderEdit | null>(null);
  const [browsing, setBrowsing] = useState(false);
  const [notice, setNotice] = useState<string>();
  const writes = useRef(Promise.resolve());

  useEffect(() => {
    let alive = true;
    get<Settings>("/api/settings").then(s => { if (alive && s) setSaved(current => current ?? s); });
    return () => { alive = false; };
  }, []);

  /** Submit changes in order. Checkboxes and sliders can already show their pending values. */
  async function save(values: Partial<Settings>) {
    const preference = values.ac_path === undefined;
    if (preference) setPending(all => [...all, values]);
    const result = writes.current.then(() => post<Settings & {warning?: string}>("/api/settings", values));
    writes.current = result.then(() => {});
    const {error, warning, ...confirmed} = await result;
    if (!error) setSaved(confirmed as Settings);
    if (preference) setPending(all => all.filter(edit => edit !== values));
    setNotice(preference ? error || warning : warning);
    return error;
  }

  /** An older reply can confirm the saved location but cannot replace a newer draft. */
  async function choose(path: string) {
    const attempt = {path, saving: true};
    setFolder(attempt);
    const error = await save({ac_path: path});
    setFolder(current => current !== attempt ? current : error ? {path, error} : null);
  }

  async function browse() {
    setBrowsing(true);
    const r = await post<{path: string | null}>("/api/browse");
    setBrowsing(false);
    if (r.error) setNotice(r.error);
    else if (r.path) await choose(r.path);
  }

  const settings = saved && pending.reduce<Settings>((s, edit) => ({...s, ...edit}), saved);
  return {settings, save, folder, setFolder, choose, browse, browsing, notice};
}
