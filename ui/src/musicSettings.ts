import type {ElevationProfile, MusicKind, MusicLayout, TimedMode} from "./types";

export const ELEVATION_PROFILES: Record<ElevationProfile, {label: string; hint: string}> = {
  mountain: {label: "Mountain", hint: "Mostly uphill. Up to 16% uphill and 4% downhill."},
  downhill: {label: "Downhill", hint: "Mostly downhill. Up to 12% downhill and 4% uphill."},
  alpine: {label: "Alpine", hint: "Alternating climbs and descents of up to 12%."},
  extreme: {label: "Extreme", hint: "Steep climbs and descents of up to 18%."},
};

/** The layouts in the order they are offered, with what each is for. */
export const LAYOUTS: readonly (readonly [MusicLayout, string, string])[] = [
  ["route", "Route", "A mountain road from start to finish, shaped by the song."],
  ["circuit", "Circuit", "A closed lap with tight corners."],
];
export const LAYOUT_LABELS = Object.fromEntries(LAYOUTS) as Record<MusicLayout, string>;
export const KIND_LABELS = {...LAYOUT_LABELS, highway: "Highway"};

export const LENGTH_LABELS: Record<MusicKind, string> = {highway: "Loop length", route: "Stage length", circuit: "Lap length"};

/** Older circuits recorded a turn style at the original song length. Pure. */
export const lengthPercent = (kind: MusicKind, setting?: string) =>
  kind === "circuit" && setting && !/^\d+$/.test(setting) ? "100" : setting;

export const settingLabel = (kind: MusicKind, setting?: string) => setting ? `${lengthPercent(kind, setting)}%` : "";

export const DEFAULT_LENGTH: Record<MusicLayout, number> = {route: 230, circuit: 100};
export const DEFAULT_LANES: Record<MusicKind, number> = {highway: 4, route: 2, circuit: 3};

/** Lane counts on tracks built before the lane selector. Pure. */
export const legacyLanes = (kind: MusicKind) => kind === "route" ? 2 : 3;

/** How a song track's lanes read: "3", and "2–4" where Mixed lanes changes them. Pure. */
export const lanesLabel = (lanes: number, mixed: boolean) =>
  // No road goes below two lanes.
  mixed ? `${Math.max(2, lanes - 1)}–${lanes + 1}` : String(lanes);

/** How AC times a song track: a highway is a lap like a circuit. Pure. */
export const musicTiming = (kind: MusicKind): TimedMode => kind === "route" ? "route" : "circuit";
