import {useCallback, useEffect, useRef, useState} from "react";
import {get} from "../api";
import type {KunosTrack, Mode, MusicKind, MusicTrack, Track, TrackEditorState} from "../types";

/** The tracks built before and the car Play would start with. */
export function useTracks() {
  const [tracks, setTracks] = useState<Track[]>([]);
  const [car, setCar] = useState<string | null>(null);
  const asked = useRef(0);

  const reload = useCallback(async () => {
    const k = ++asked.current;
    const r = await get<{tracks?: Track[]; car: string | null}>("/api/tracks");
    if (k !== asked.current || !r?.tracks) return;
    setTracks(r.tracks);
    setCar(r.car);
  }, []);

  useEffect(() => {
    void reload();
    const onFocus = () => void reload();  // Best times may have been saved while AC had focus.
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [reload]);

  return {tracks, car, reload};
}

/** The selected track's draft count and whether its Editor files still match. */
export async function fetchTrackEditorState(name: string, signal?: AbortSignal): Promise<TrackEditorState | null> {
  const state = await get<TrackEditorState>(`/api/tracks/${encodeURIComponent(name)}/editor-state`, signal);
  return typeof state?.draft === "number" ? state : null;
}

/** Check the selected KN5 in the background. Refresh on focus for changes made in another tab. */
export function useTrackEditorState(track: Track | undefined) {
  const name = track?.kn5_bytes ? track.name : undefined;
  const key = name ? JSON.stringify([name, track?.kn5_bytes, track?.built, track?.saved]) : null;
  const [result, setResult] = useState<{key: string; state: TrackEditorState | null} | null>(null);

  useEffect(() => {
    if (!name || !key) return;
    let controller: AbortController | undefined;
    const refresh = async () => {
      controller?.abort();
      const request = controller = new AbortController();
      const state = await fetchTrackEditorState(name, request.signal);
      if (!request.signal.aborted) setResult({key, state});
    };
    void refresh();
    window.addEventListener("focus", refresh);
    return () => {
      controller?.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [name, key]);

  return result?.key === key ? result.state : null;
}


/** Installed layouts and the visible selection shared by Play, the preview and track details. */
export function useKunosTracks(active: boolean, query: string, filter: Mode | MusicKind | "all") {
  const [key, setKey] = useState("");
  const [tracks, setTracks] = useState<KunosTrack[]>([]);
  const [status, setStatus] = useState("Reading installed tracks…");
  useEffect(() => {
    if (!active) return;
    let request: AbortController;
    const refresh = async () => {
      request?.abort();
      const controller = request = new AbortController();
      const data = await get<{tracks: KunosTrack[]}>("/api/kunos", controller.signal);
      if (controller.signal.aborted) return;
      setTracks(data?.tracks ?? []);
      setStatus(data?.tracks ? "" : "Could not read the installed Kunos tracks.");
    };
    void refresh();
    window.addEventListener("focus", refresh);
    return () => { request.abort(); window.removeEventListener("focus", refresh); };
  }, [active]);
  const shown = tracks.filter(t => (filter === "all" || filter === t.kind)
    && [t.name, t.layout, t.title].some(value => value.toLowerCase().includes(query)));
  const picked = active ? shown.find(t => kunosKey(t) === key) ?? shown[0] : undefined;
  const empty = status || (tracks.length ? "No matching tracks." : "No Kunos tracks installed.");
  return {tracks, shown, picked, empty, select: (track: KunosTrack) => setKey(kunosKey(track))};
}

export const kunosKey = (track: KunosTrack) => `${track.name}/${track.layout}`;

/** Installed song tracks and the visible selection shared by Play, the preview and track details. */
export function useMusicTracks(active: boolean, query: string, filter: Mode | MusicKind | "all") {
  const [name, setName] = useState("");
  const [tracks, setTracks] = useState<MusicTrack[]>([]);
  const [status, setStatus] = useState("Reading song tracks…");
  const [ask, setAsk] = useState(0);
  useEffect(() => {
    if (!active) return;
    const refresh = () => setAsk(k => k + 1);      // Best times may have been saved while AC had focus.
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [active]);
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    void get<{tracks?: MusicTrack[]}>("/api/music/tracks", controller.signal).then(data => {
      if (controller.signal.aborted) return;
      setTracks(data?.tracks ?? []);
      setStatus(data?.tracks ? "" : "Could not read the installed song tracks.");
    });
    return () => controller.abort();
  }, [active, ask]);
  const shown = tracks.filter(t => (filter === "all" || filter === t.kind)
    && [t.name, t.title, t.preset_label].some(value => value.toLowerCase().includes(query)));
  const picked = active ? shown.find(t => t.name === name) ?? shown[0] : undefined;
  const empty = status || (tracks.length ? "No matching tracks." : "No song tracks yet. Generate one under “Music tracks”.");
  return {tracks, shown, picked, empty, select: (track: MusicTrack) => setName(track.name), reload: () => setAsk(k => k + 1)};
}
