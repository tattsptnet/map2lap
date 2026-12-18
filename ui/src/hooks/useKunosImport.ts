import {useState} from "react";
import {post} from "../api";
import {BRIEF_TOAST_MS, toasts} from "../components/toastStore";

const TOAST = "kunos-import";

/** The Kunos folder and layout of an Editor file name "<folder>~<layout>" (App's Kunos list), null for none. Pure. */
export function kunosLayout(file: string): {track: string; layout: string} | null {
  const at = file.indexOf("~");
  return at > 0 ? {track: file.slice(0, at), layout: file.slice(at + 1)} : null;
}

/** Import of the chosen Kunos layout as a new track (POST /api/kunos/import): running while the server writes it, its
    progress a toast; onDone gets the new track's name. */
export function useKunosImport(onDone: (name: string) => void) {
  const [importing, setImporting] = useState(false);
  const run = async (file: string, title: string) => {
    const chosen = kunosLayout(file);
    if (!chosen || importing) return;
    setImporting(true);
    toasts.post({id: TOAST, tone: "info", title: `Importing ${title}`, progress: {value: null, label: "Writing the track"}, dismissible: false});
    const r = await post<{name: string; title: string}>("/api/kunos/import", chosen);
    setImporting(false);
    if (r.error || !r.name) {
      toasts.post({id: TOAST, tone: "error", title: "Not imported", message: r.error ?? "No answer", duration: BRIEF_TOAST_MS});
      return;
    }
    toasts.post({id: TOAST, tone: "success", title: `${r.title ?? title} is under Built`, duration: BRIEF_TOAST_MS});
    onDone(r.name);
  };
  return {importing, run};
}
