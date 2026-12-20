import {validSizes, type Axle, type Sizes} from "./garageSize";
import type {Wheel} from "./raceCarAssets";
import type {Role} from "./garageLayout";

export type PaintZone = Role | "roof" | "carbon" | "grille" | "front_mesh" | "rear_mesh" | `trim:${Role}`;
export type PaintRange = [piece: number, zone: PaintZone, runs: number[], hardware?:string | null, axle?:string | null, panel?:{id?:number; parent?:number; paired?:boolean}];
export type RimArea = "main" | "hub" | "outer";
export type FittedPiece = {index: number; revision: string; color?: string | null};
export type PaintRegion = {peer?:number; parent?:number; tint?:boolean; solid?:string; slat?:boolean; span?:number; centreX?:number; hardware?:string; axle?:string; tread?: boolean; size?: Wheel["size"]; fitted?: FittedPiece; piece: number; zone: PaintZone; material: number; corner?: Wheel["corner"]; area?: RimArea; centre?: number; sidewall?: boolean};
/** Order panels by size without changing their saved region IDs. Pure. */
export function panelParts(members: number[], regions: PaintRegion[]) {
  const size = (id:number) => regions[id]?.span ?? 0;
  const sorted = [...members].sort((a,b) => size(b)-size(a));
  if (regions[sorted[0]]?.zone === "grille") {
    const slats = members.filter(id => regions[id].slat);
    if (slats.length > 1) return {large:sorted.filter(id => !regions[id].slat), small:slats};
    return {large:sorted, small:[]};
  }
  // A fastener is small relative to its assembly. Cap the diagonal at a
  // hand span so that trim on a long shell remains individually selectable.
  const limit = Math.min(.25, size(sorted[0]) / 4);
  const small = members.filter(id => size(id) > 0 && size(id) < limit);
  if (small.length < 2) return {large:sorted, small:[]};
  const grouped = new Set(small);
  return {large:sorted.filter(id => !grouped.has(id)), small};
}

export const sidewallStyles = {whitewall:"Whitewall", pinstripe:"Pinstripe", twin:"Twin stripe", letters:"Letters", race:"Race"};
export const symbols = {none:"No symbol", star:"Star", bolt:"Bolt", flag:"Flag", diamond:"Diamond", heart:"Heart"};
export type CatalogueId = `game-${string}` | `flag-${string}`;
export type Sidewall = {style: keyof typeof sidewallStyles; stripe: string; ink: string; width: number;
  text: string; letterHeight?: number; letterSpacing?: number; repeat: number; symbol: keyof typeof symbols | CatalogueId | "upload"; image?: string;
  symbolInk?: string; symbolSize?: number; rotation?: number; position?: "before" | "between" | "after"};
export type Artwork = Pick<Sidewall,"symbol"|"image"|"ink"|"symbolInk"|"text"|"letterHeight"|"letterSpacing">;
type Vector = [number,number,number];
export type DecalAnchor = {region:number; point:Vector; normal:Vector; right:Vector};
export type DecalDesign = Artwork & {size:number; angle:number};
export type BodyDecal = DecalAnchor & DecalDesign;
export type Corner = Wheel["corner"];
export type BrakePart = "calipers" | "discs";
export type PaintPick = number | Corner | {brake:BrakePart; corner:Corner};
export type Brakes = {source?:string} & Partial<Record<BrakePart, Partial<Record<Corner,string>>>>;

function validBrakes(brakes: Brakes) {
  return typeof brakes === "object" && !!brakes && Object.keys(brakes).length > 0 &&
    Object.entries(brakes).every(([key, value]) => key === "source" ? typeof value === "string" && !!value :
      (key === "discs" || key === "calipers") && !!value && typeof value === "object" && Object.keys(value).length > 0 &&
      Object.entries(value).every(([side, color]) => ["LF","RF","LR","RR"].includes(side) && /^#[a-f0-9]{6}$/i.test(color)));
}

// Match garagesize.TYRE_RANGES. Only overrides are saved, so unedited fields still track width and mass.
export const tyreRanges = {
  FZ0:[100,15000,1], DX_REF:[.1,3,.001], DY_REF:[.1,3,.001],
  LS_EXPX:[.0001,.9999,.0001], LS_EXPY:[.0001,.9999,.0001],
} as const;
export type TyreField = keyof typeof tyreRanges;
export type TyreSetup = Partial<Record<Axle,Partial<Record<TyreField,number>>>>;

function validTyreSetup(setup:TyreSetup) {
  return !!setup && Object.keys(setup).length > 0 && Object.entries(setup).every(([axle,row]) =>
    (axle==="F" || axle==="R") && !!row && Object.keys(row).length > 0 && Object.entries(row).every(([key,value])=>{
      if (!Object.hasOwn(tyreRanges,key) || !Number.isFinite(value)) return false;
      const [min,max] = tyreRanges[key as TyreField];
      return value >= min && value <= max;
    }));
}

export type CompoundChoice = number | {model: string; index: number};
export type Treads = Partial<Record<Corner, string>>;
export type Rims = Partial<Record<Corner, string>>;
export type Cap = Pick<Sidewall, "symbol" | "image" | "symbolInk"> & {color: string; diameter: number; matchRim?: boolean; coat?: Finish};
export type Caps = Partial<Record<Corner, Cap>>;
export type RimPaint = Partial<Record<Corner, {revision: string; layers: ReturnType<typeof layersOf>}>>;
export type Sidewalls = Partial<Record<Corner, Sidewall>>;

function validSidewall(value: Sidewall) {
  if (!value || !Object.hasOwn(sidewallStyles, value.style)) return false;
  const {symbol, image, symbolSize = 100, letterHeight = 100, letterSpacing = 0, rotation = 0, position = "between"} = value;
  const valid = symbol === "upload" ? typeof image === "string" && image.length <= 600000 &&
    /^data:image\/png;base64,[a-zA-Z0-9+/]+=*$/.test(image)
    : image === undefined && (Object.hasOwn(symbols, symbol) || /^(game|flag)-[a-z0-9-]+$/.test(symbol));
  return valid && Number.isInteger(symbolSize) && symbolSize >= 50 && symbolSize <= 150
    && Number.isInteger(letterHeight) && letterHeight >= 50 && letterHeight <= 150
    && Number.isInteger(letterSpacing) && letterSpacing >= -10 && letterSpacing <= 50
    && Number.isInteger(rotation) && rotation >= -180 && rotation <= 180
    && ["between","before","after"].includes(position)
    && [value.stripe, value.ink, value.symbolInk ?? value.ink].every(color => /^#[a-f0-9]{6}$/i.test(color))
    && typeof value.text === "string" && value.text.length <= 32 && !/[\r\n\t]/.test(value.text)
    && Number.isInteger(value.repeat) && value.repeat >= 1 && value.repeat <= 4
    && Number.isInteger(value.width) && value.width >= 1 && value.width <= 80;
}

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
export function readPaint(raw: string, geometry: string, count: number, skin: string, skins: string[], regions: PaintRegion[] = []) {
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
    // A pre-split coat covered every child. A restored child in a new draft
    // must stay stock even if its parent is still painted.
    if (!data.panelVersion) regions.forEach(({parent},id) => {
      if (parent != null && coats[parent]) coats[id] ??= coats[parent];
    });
    // Old generated pattern IDs are not installed car IDs. Keep the rest of the draft.
    const treads: Treads = data.treadSources ?? {};
    if (typeof treads !== "object" || Array.isArray(treads) || Object.entries(treads).some(([corner, model]) =>
      !["LF","RF","LR","RR"].includes(corner) || typeof model !== "string" || !model)) return null;
    const compound: CompoundChoice | undefined = data.compound;
    if (compound !== undefined) {
      const index = typeof compound === "number" ? compound : compound.index;
      if (!Number.isInteger(index) || index < 0 || (typeof compound !== "number" &&
          (typeof compound.model !== "string" || !compound.model || Object.keys(compound).length !== 2))) return null;
    }
    const tyreSetup: TyreSetup | undefined = data.tyreSetup;
    if (tyreSetup !== undefined && !validTyreSetup(tyreSetup)) return null;
    const brakes: Brakes | undefined = data.brakes;
    if (brakes !== undefined && !validBrakes(brakes)) return null;
    const sizes: Sizes = data.sizes ?? {};
    if (!validSizes(sizes)) return null;
    const decals: BodyDecal[] | undefined = data.decals;
    if (decals !== undefined) {
      if (!Array.isArray(decals) || !decals.length || decals.length>32) return null;
      for (const d of decals) {
        if (!Number.isInteger(d.region) || d.region<0 || d.region>=count ||
            !Number.isInteger(d.size) || d.size<20 || d.size>2000 ||
            !Number.isInteger(d.angle) || Math.abs(d.angle)>180 ||
            ![d.point,d.normal,d.right].every(v => Array.isArray(v) && v.length===3 && v.every(Number.isFinite)) ||
            !validSidewall({...d,style:"letters",stripe:d.ink,width:1,repeat:1}) ||
            (!d.text.trim() && d.symbol==="none")) return null;
      }
    }
    const sidewalls = data.sidewalls ?? {};
    if (typeof sidewalls !== "object" || Array.isArray(sidewalls)) return null;
    for (const corner of Object.keys(sidewalls)) {
      const design = sidewalls[corner];
      // Older drafts stored the two pinstripe colour presets as separate styles.
      if (design?.style === "redline" || design?.style === "goldline") design.style = "pinstripe";
      if (!["LF","RF","LR","RR"].includes(corner) || !validSidewall(design)) return null;
    }
    const rims = data.rims ?? {};
    if (typeof rims !== "object" || Array.isArray(rims) || Object.entries(rims).some(([corner, model]) =>
      !["LF","RF","LR","RR"].includes(corner) || typeof model !== "string" || !model)) return null;
    const caps: Caps = data.caps ?? {}, rimPaint: RimPaint = data.rimPaint ?? {};
    if ([caps, rimPaint].some(map => typeof map !== "object" || Array.isArray(map) ||
      Object.keys(map).some(k => !["LF","RF","LR","RR"].includes(k)))) return null;
    for (const cap of Object.values(caps)) {
      // Earlier drafts used a fixed dark backing. Keep any other chosen colour.
      if (cap.matchRim === undefined && cap.color === "#20252C") cap.matchRim = true;
      if ((cap.matchRim !== undefined && typeof cap.matchRim !== "boolean") || !Number.isInteger(cap.diameter) || (cap.diameter !== 0 && (cap.diameter < 20 || cap.diameter > 120))
        || !validSidewall({...cap, style:"letters", stripe:cap.color, ink:cap.color, width:1, text:"", repeat:1})) return null;
    }
    for (const [corner, paint] of Object.entries(rimPaint)) {
      if (!rims[corner] || typeof paint.revision !== "string" || !Array.isArray(paint.layers)) return null;
      const seen = new Set<number>();
      for (const {ids, coat} of paint.layers) {
        if (!validCoat(coat) || !Array.isArray(ids) || !ids.length) return null;
        for (const id of ids) {
          if (!Number.isInteger(id) || id < 0 || seen.has(id)) return null;
          seen.add(id);
        }
      }
    }
    // Existing drafts used the currently selected skin. Pin it before the first livery change.
    const base = data.skin ?? skin;
    if (!skins.includes(base) || (!decals && !brakes && !tyreSetup && compound === undefined &&
      [sizes, coats, sidewalls, rims, caps, treads].every(group => !Object.keys(group).length))) return null;
    return {coats, decals, sizes, caps, treads, brakes, compound, tyreSetup, rimPaint, rims: rims as Rims, sidewalls: sidewalls as Sidewalls, skin: base as string, active: data.active !== false};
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


/** Fitted pieces have transient scene IDs. Each wheel stores only its local donor indices. Pure. */
export function fittedCoats(regions: PaintRegion[], stock: Coats, edits: RimPaint) {
  const result = {...stock};
  const inherited = new Map<Corner, Finish | undefined>();
  const layers = new Map<Corner, Coats>();
  regions.forEach(({zone, fitted, corner}, id) => {
    if (zone !== "rims" || !corner) return;
    if (!fitted) {
      if (!inherited.has(corner)) inherited.set(corner, stock[id]);
      return;
    }
    const edit = edits[corner];
    if (edit?.revision === fitted.revision && !layers.has(corner)) {
      const byIndex: Coats = {};
      for (const {coat, ids} of edit.layers) for (const i of ids) byIndex[i] = coat;
      layers.set(corner, byIndex);
    }
    const coat = layers.has(corner) ? layers.get(corner)![fitted.index] : inherited.get(corner);
    if (coat) result[id] = coat;
  });
  return result;
}

/** Use each visible hub's own finish, keeping custom cap colours through later repaints. Pure. */
export function matchedCaps(caps: Caps, ids: number[], regions: PaintRegion[], coats: Coats,
                            materials: {baseColor?: string | null}[]): Caps {
  const resolved: Caps = {};
  for (const corner of Object.keys(caps) as Corner[]) {
    const cap = caps[corner]!;
    const wheel = ids.filter(id => regions[id].corner === corner);
    if (!wheel.length) continue;
    const rank = (id: number) => regions[id].centre ?? Infinity;
    const hub = wheel.reduce((a,b) => rank(a) <= rank(b) ? a : b);
    const {fitted, material} = regions[hub];
    // Match finish()'s stock metal response until the user applies a paint recipe.
    const source = coats[hub] ?? {...presets.metallic, gloss:76, metal:61, clear:0, flakes:0,
      color:fitted?.color ?? materials[material]?.baseColor ?? "#929E9D"};
    const color = cap.matchRim ? source.color : cap.color;
    resolved[corner] = {...cap, color, coat:{...source, color}};
  }
  return resolved;
}

export function separateCoats(regions: PaintRegion[], changed: number[], coats: Coats, edits: RimPaint) {
  const stock: Coats = {}, rimPaint = {...edits};
  const selected = new Set(changed.filter(id => regions[id].fitted).map(id => regions[id].corner));
  const local = new Map<Corner, Coats>();
  regions.forEach(({corner, fitted}, id) => {
    if (!corner || !fitted) {
      if (coats[id]) stock[id] = coats[id];
    } else if (selected.has(corner)) {
      if (!local.has(corner)) {
        local.set(corner, {});
        rimPaint[corner] = {revision: fitted.revision, layers: []};
      }
      if (coats[id]) local.get(corner)![fitted.index] = coats[id];
    }
  });
  for (const [corner, values] of local) rimPaint[corner]!.layers = layersOf(values);
  return {stock, rimPaint};
}
