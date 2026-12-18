import type {Role} from "./garageLayout";

export type PaintZone = Role | "roof";
export type PaintRange = [piece: number, zone: PaintZone, runs: number[]];
export type PaintRegion = {piece: number; zone: PaintZone; material: number};
export type Finish = {color: string; finish: "solid" | "gloss" | "satin" | "matte" | "metallic";
  gloss: number; metal: number; flakes: number; clear: number; cover?: boolean};
export type Coats = Record<number, Finish>;
export const presets: Record<Finish["finish"], Omit<Finish, "color">> = {
  solid: {finish: "solid", gloss: 55, metal: 0, flakes: 0, clear: 28},
  gloss: {finish: "gloss", gloss: 91, metal: 0, flakes: 0, clear: 100},
  satin: {finish: "satin", gloss: 36, metal: 4, flakes: 15, clear: 22},
  matte: {finish: "matte", gloss: 8, metal: 0, flakes: 0, clear: 0},
  metallic: {finish: "metallic", gloss: 78, metal: 67, flakes: 47, clear: 82},
};

export function inRange(value: number, low = 0, high = 100) {
  return Math.min(high, Math.max(low, value));
}
export function asHex(channels: number[]) {
  return "#"+channels.map(c => Math.round(inRange(c, 0, 255)).toString(16).padStart(2, "0")).join("").toUpperCase();
}
export function rgb(hex: string) {
  return [1, 3, 5].map(i => parseInt(hex.slice(i, i+2), 16));
}

export function asHsv(hex: string): [number, number, number] {
  const [r, g, b] = rgb(hex);
  const max = Math.max(r, g, b), delta = max-Math.min(r, g, b);
  const sector = !delta ? 0 : max === r ? (g-b)/delta : max === g ? 2+(b-r)/delta : 4+(r-g)/delta;
  return [(60*sector+360)%360, max ? 100*delta/max : 0, 100*max/255];
}
export function fromHsv(h: number, s: number, v: number) {
  return asHex([5, 3, 1].map(n => {
    const k = (n+h/60)%6;
    return 2.55*v*(1-s/100*inRange(Math.min(k, 4-k), 0, 1));
  }));
}

export function paintValues(coat: Omit<Finish, "color">) {
  const smooth = coat.gloss/100;
  return {roughness: .88-.79*smooth, metalness: coat.metal/100, clearcoat: coat.clear/100,
    clearcoatRoughness: .64-.59*smooth, envMapIntensity: .55+.6*smooth};
}

export function validCoat(value: unknown): value is Finish {
  const coat = value as Finish;
  return !!coat && /^#[a-f0-9]{6}$/i.test(coat.color) && Object.hasOwn(presets, coat.finish)
    && (coat.cover == null || typeof coat.cover === "boolean")
    && [coat.gloss, coat.clear, coat.flakes, coat.metal].every(v => Number.isInteger(v) && inRange(v) === v);
}

export function savedCoats(raw: string): Finish[] {
  try {
    const data = JSON.parse(raw);
    return Array.isArray(data) ? data.filter(validCoat) : [];
  } catch { return []; }
}

/** A saved assignment refers to the same geometry revision and the same regions only. */
export function readPaint(raw: string, geometry: string, count: number, skin: string, skins: string[]) {
  try {
    const data = JSON.parse(raw);
    if (data.version !== 1 || data.geometry !== geometry || !Array.isArray(data.layers)) return null;
    const coats: Coats = {};
    for (const {ids, coat} of data.layers) {
      if (!validCoat(coat) || !Array.isArray(ids)) return null;
      for (const id of ids) {
        if (!Number.isInteger(id) || id < 0 || id >= count || coats[id]) return null;
        coats[id] = coat;
      }
    }
    // Existing drafts used the currently selected skin. Pin it before the first livery change.
    const base = data.skin ?? skin;
    if (!Object.keys(coats).length || !skins.includes(base)) return null;
    return {coats, skin: base as string, active: data.active !== false};
  } catch { return null; }
}

export function layersOf(coats: Coats) {
  const byRecipe = new Map<string, {ids: number[]; coat: Finish}>();
  for (const [id, coat] of Object.entries(coats)) {
    const key = JSON.stringify(coat);
    if (!byRecipe.has(key)) byRecipe.set(key, {coat, ids: []});
    byRecipe.get(key)!.ids.push(Number(id));
  }
  return [...byRecipe.values()];
}

/** Adjust just the requested controls on each surface in a multicoloured group. */
export function changeCoats(coats: Coats, ids: number[], original: (id: number) => Finish, change?: Partial<Finish>) {
  const updated = {...coats};
  for (const id of ids) {
    if (change) updated[id] = {...(coats[id] ?? original(id)), ...change};
    else delete updated[id];
  }
  return updated;
}
