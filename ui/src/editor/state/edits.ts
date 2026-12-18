// What was changed on a track in the Editor, with undo, kept on the server a moment after each change (src/app/trackedits.py).
// No three.js, no React: the view and the toolbar each read it.
import {isUnplaced, type Placement} from "../tools/placing";
import {copyKeys, type ObjectCopy} from "../tools/copying";
import {joinedCuts, type SurfaceCut} from "../scene/surfaceCuts";
import type {AddedTree, ModelAppend, TreeFxChange} from "../types";
import {HistoryKeys, type HistoryChange, type Sent} from "./history";

export interface ModelInstance {
  id: string;
  asset: string;
  at: [number, number, number];
  replaces: string | null;
  collision: "none" | "mesh";
  scale?: number;               // physical fit to a replaced tree, before its editable relative pose
}

export interface WallEdit {
  id: string;
  rise: number;                // cap offset in metres; front and back feet stay fixed
  material: string | null;      // immutable retained colour texture, null: original masonry
}

export interface KerbEdit {
  id: string;
  line: ([number, number, number, number] | [number, number, number, number, number])[];
  // New lines use [x,y,z,road width]; saved five-value lines are read without their obsolete edge offset.
  road_ids?: string[];                 // mapped roads whose bend this kerb follows
  side: "left" | "right";
  centred?: boolean;                   // a free kerb: on its own clicked line, half its width each side
  profile: "flat" | "rounded" | "ribbed";
  width: number;
  height: number;
}

/** One rebuilt carriageway between two road clicks (src/app/trackstitch.py); the server cuts and rebuilds its meshes. */
export interface StitchEdit {
  material?: string;
  id: string;
  road_ids: string[];
  rows: [number, number][];            // centreline [x, z] from A to B
  width: [number, number];             // at A and at B
  heights: number[][];                 // collision height per row and lane column
  levels?: [number, number, "" | "bridge" | "tunnel"][]; // mapped spans along the strip; absent on older stitches
  marks: {t: [number, number]; w: [number, number]; dash: [number, number] | null}[];
}

// Match app/trackkerbs.py: broad runoff strips and high sausage kerbs, with AC collision on the generated mesh.
export const KERB_MIN_WIDTH = 0.2, KERB_MAX_WIDTH = 2, KERB_MAX_HEIGHT = 0.30;

export interface Removed {
  id: string;
  position: [number, number, number];
}

export interface CarDensity {
  percent: number;
  targets: string[] | null;
  hidden: string[];
}

export interface TreeSpacing {
  distance: number;
  targets: string[] | null;     // null: all trees; otherwise a retained selection, including its hidden trees
  hidden: string[];            // owned by thinning only, never manual deletion
}

/** waiting: changed, to be saved in a moment. failed: tried again by itself. stuck: only a reload helps (another tab or a
    build changed it, or it can't be read). */
export type SaveState = "loading" | "saved" | "waiting" | "saving" | "failed" | "stuck";

/** What the track's last Save was made of (its recipe, src/app/trackcopy.py), while it counts. */
export interface Recipe {
  at: number;                   // (Unix time)
  deleted: string[];
  objectSorts: string[];
  heights: string[];            // (the height changes' ids)
  placed: Placement[];
  copies?: ObjectCopy[];
  paints?: string[];
  models?: ModelInstance[];
  surfaces?: SurfaceCut[];
  trees?: AddedTree[];
  houses?: HouseEdit[];
  walls?: WallEdit[];
  kerbs?: KerbEdit[];
  aiCorrections?: AiCorrection[];
  aiLine?: string | null;
  aiMargins?: AiMargin[];
  stitches?: StitchEdit[];
  treeSpacing?: TreeSpacing | null;
  carDensity?: CarDensity | null;
  needsSave?: boolean;          // retained paints need writing with the current native material layout
}

/** A change of the ground's height, a raster of whole mm (src/app/trackheights.py). The server makes it: it isn't looked into here. */
export interface HeightChange {
  mesh_offsets?: Record<string, [number, number, number, number][]>;
  id: string;
  x: number;
  z: number;
  nx: number;
  nz: number;
  mm: number[];
}

export interface EditState {
  removed: Removed[];
  objectSorts: string[];        // whole sorts left out (all parked cars, all benches, all spruces): a rule, a long track's wouldn't fit a list of ids
  heights: HeightChange[];
  placed: Placement[];          // single objects placed anew (src/app/placement.py), each once
  copies: ObjectCopy[];
  paints: string[];             // Immutable texture edits, in compositing order; assets and masks stay on the server.
  models: ModelInstance[];
  surfaces: SurfaceCut[];       // track pieces left out by their triangles (src/app/tracksurfaces.py)
  trees: AddedTree[];           // TreeFX trees Copy added (src/app/tracktrees.py)
  houses: HouseEdit[];
  walls: WallEdit[];
  kerbs: KerbEdit[];
  aiCorrections: AiCorrection[];
  aiLine?: string | null;
  aiMargins: AiMargin[];
  stitches: StitchEdit[];
  treeSpacing?: TreeSpacing | null;
  carDensity?: CarDensity | null;
  keptRevision: number;         // the list's revision on the server: a new one, what is reckoned from it holds no more
  recipe: Recipe | null;        // null: never saved, or built again since
  canUndo: boolean;
  canRedo: boolean;
  save: SaveState;
  error: string | null;
  inTurn: number;               // changes still on their way (inTurn): a stroke's placement, its draft write
  refused?: {message: string; n: number} | null;    // the last change the server refused and that was taken back, n counting them
}

const SAVE_AFTER_MS = 400;      // the changes of a quick series go in one save, a reload right after loses next to nothing
const RETRY_MS = 5000;
const HISTORY = 100;            // undo steps kept, as many as the server keeps beside the draft (src/app/trackhistory.py MAX_STEPS)
const KEEPALIVE_BYTES = 60000;  // (what a browser still sends while a page closes)
const MAX_UNANSWERED = 64;      // (trackedits.MAX_UNANSWERED)
const JOIN_MS = 1000;           // notches of the wheel on the same thing this near each other are one step to undo: a turn by 90 degrees isn't 18
const CHANGED_ELSEWHERE = "This track was changed elsewhere: another tab or a build.";
const TRACK_CHANGED = "This track was built again: the view shows the build before.";

type Send = (url: string, options?: RequestInit) => Promise<Response>;

export interface AiMove {id: string; kind: "move"; range: number; routeOffset?: number; routeAlong?: number; offset?: number; free: boolean;
  anchor: AiAnchor}
export interface AiAnchor {metre: number; level: number; origin: number[]; context: number[][]; route?: string;
  lateral?: number; along?: number; angle?: number; after?: number}
export type ScalarHint = "corner" | "braking" | "speedLimit";
interface HintAnchors {id: string; start: AiAnchor; end: AiAnchor}
type SideValues = {kind?: never; left: number | null; right: number | null; value?: never};
type ScalarValue = {kind: ScalarHint; value: number; left?: never; right?: never};
/** Untagged passing margins and scalar hints share the ordered recipe and their route anchors. */
export type AiMargin = HintAnchors & (SideValues | ScalarValue);
export interface AiRedraw {id: string; kind: "redraw"; free: boolean; anchor: AiAnchor; end: AiAnchor;
  points: number[][]; pins?: number[]; tail?: number[]}
export type AiCorrection = AiMove | AiRedraw;

export type HouseEdit = {id: string; chimney?: string; chimneyAt?: [number, number]; roof?: string; roofMaterial?: string; roofColour?: string; facade?: string; facadeColour?: string;
  facadeUpper?: string; facadeUpperColour?: string; facadePlinth?: string; facadePlinthColour?: string; plinthHeight?: number;
  facadeBasement?: string; facadeBasementColour?: string; addedFloors?: number; basement?: true;
  shopfront?: string; shopfrontColour?: string; wallSign?: string; wallSignColour?: string; wallSignText?: string;
  bladeSign?: string; bladeSignColour?: string; bladeSignText?: string;
  windows?: string; windowColour?: string; windowDensity?: number; hiddenWindows?: [number, number, number][]; door?: string; doorColour?: string};

/** Keep upper facade overrides only while the house has an upper floor. */
export function houseFloors(house: HouseEdit, sourceFloors: number, addedFloors: number): HouseEdit {
  const next = {...house};
  if (addedFloors) next.addedFloors = addedFloors; else delete next.addedFloors;
  if (sourceFloors + addedFloors === 1) {
    delete next.facadeUpper; delete next.facadeUpperColour;
  }
  return next;
}

/** Remove the draft basement and its separate finish together. */
export function houseBasement(house: HouseEdit, add: boolean): HouseEdit {
  const next = {...house};
  if (add) next.basement = true;
  else {
    delete next.basement; delete next.facadeBasement; delete next.facadeBasementColour;
  }
  return next;
}

type Edits = Pick<EditState, "removed" | "objectSorts" | "heights" | "placed" | "copies" | "paints" | "models" | "surfaces" | "trees" | "houses" | "walls" | "kerbs" | "stitches" | "aiCorrections" | "aiMargins" | "aiLine" | "treeSpacing" | "carDensity">;
const NONE: Edits = {removed: [], objectSorts: [], heights: [], placed: [], copies: [], paints: [], models: [], surfaces: [], trees: [], houses: [], walls: [], kerbs: [], stitches: [], aiCorrections: [], aiLine: null, aiMargins: [], treeSpacing: null, carDensity: null};

const draftField: Record<keyof Edits, string> = {
  removed: "deleted", objectSorts: "object_sorts", heights: "heights", placed: "placed", copies: "copies",
  paints: "paints", models: "models", surfaces: "surfaces", trees: "trees", houses: "houses", walls: "walls",
  kerbs: "kerbs", stitches: "stitches", aiCorrections: "aiCorrections", aiLine: "aiLine", aiMargins: "aiMargins",
  treeSpacing: "tree_spacing", carDensity: "car_density",
};

type ListPart = {start: number; count: number} | {add: object[]};

/** Describe the new order using runs of confirmed objects and newly created objects. Pure. */
function listParts(current: object[], before: object[]) {
  const positions = new Map(before.map((item, index) => [item, index]));
  const parts: ListPart[] = [];
  let reused = false;
  for (const item of current) {
    const index = positions.get(item), last = parts.at(-1);
    if (index === undefined) {
      if (last && "add" in last) last.add.push(item);
      else parts.push({add: [item]});
    } else {
      reused = true;
      if (last && "start" in last && last.start + last.count === index) last.count++;
      else parts.push({start: index, count: 1});
    }
  }
  return reused ? parts : null;
}

/** Draft sections since the last confirmed state. Without a baseline send the complete intended state. Pure. */
function draftSections(edits: Edits, baseline: Edits | null, reuseLists: boolean) {
  const sections: Record<string, unknown> = {}, lists: Record<string, ListPart[]> = {};
  for (const key of Object.keys(draftField) as (keyof Edits)[]) {
    if (baseline && edits[key] === baseline[key]) continue;
    if (baseline && reuseLists && (key === "placed" || key === "models")) {
      const current = edits[key], before = baseline[key];
      if (before.length === current.length && current.every((item, i) => item === before[i])) continue;
      const parts = listParts(current, before);
      if (parts) { lists[key] = parts; continue; }
    }
    sections[draftField[key]] = edits[key] ?? null;
  }
  if (Object.keys(lists).length) sections.list_parts = lists;
  return sections;
}

const same = (a: Iterable<string>, b: Iterable<string>) => {
  const x = new Set(a), y = new Set(b);
  return x.size === y.size && [...x].every(v => y.has(v));
};

/** Placements by all they hold. Pure. */
const placedKeys = (placed: Placement[]) => placed.map(p => [p.id, p.x, p.y, p.z, p.turn, p.scale].join(" "));

const editFields = Object.keys(NONE) as (keyof Edits)[];
const recipeMatches = new WeakMap<Recipe, {state: Edits; matches: boolean}>();

/** Edit lists are immutable. Loading progress and toolbar state can change without altering any list. */
function matchesRecipe(state: EditState, r: Recipe) {
  const prior = recipeMatches.get(r);
  if (prior && editFields.every(key => prior.state[key] === state[key])) return prior.matches;
  const matches = same(state.removed.map(d => d.id), r.deleted) && same(state.objectSorts, r.objectSorts)
    && same(state.heights.map(h => h.id), r.heights) && (state.placed === r.placed || same(placedKeys(state.placed), placedKeys(r.placed)))
    && same(copyKeys(state.copies), copyKeys(r.copies ?? [])) && JSON.stringify(state.paints ?? []) === JSON.stringify(r.paints ?? [])
    && (state.models === r.models || JSON.stringify(state.models ?? []) === JSON.stringify(r.models ?? [])) && JSON.stringify(state.surfaces ?? []) === JSON.stringify(r.surfaces ?? [])
    && JSON.stringify(state.trees ?? []) === JSON.stringify(r.trees ?? []) && JSON.stringify(state.houses ?? []) === JSON.stringify(r.houses ?? []) && JSON.stringify(state.walls ?? []) === JSON.stringify(r.walls ?? [])
    && JSON.stringify(state.kerbs ?? []) === JSON.stringify(r.kerbs ?? [])
    && JSON.stringify(state.aiCorrections ?? []) === JSON.stringify(r.aiCorrections ?? [])
    && (state.aiLine ?? null) === (r.aiLine ?? null)
    && JSON.stringify(state.aiMargins ?? []) === JSON.stringify(r.aiMargins ?? [])
    && JSON.stringify(state.stitches ?? []) === JSON.stringify(r.stitches ?? [])
    && JSON.stringify(state.treeSpacing ?? null) === JSON.stringify(r.treeSpacing ?? null)
    && JSON.stringify(state.carDensity ?? null) === JSON.stringify(r.carDensity ?? null);
  recipeMatches.set(r, {state, matches});
  return matches;
}

/** Whether Save already contains these edits and their current material layout. */
export function isCurrent(state: EditState) {
  return !!state.recipe && !state.recipe.needsSave && matchesRecipe(state, state.recipe);
}

/** Draft inputs the user can explicitly recalculate. Save checks object collisions in the written KN5. Pure. */
export function hasUnsavedAiChanges(state: EditState) {
  const saved = state.recipe;
  const walls = (entries: WallEdit[] = []) => entries.filter(w => w.rise !== 0).map(w => [w.id, w.rise]);
  const cuts = (entries: SurfaceCut[] = []) => entries.filter(s => !s.material && !s.mesh.startsWith("nocol_"));
  const stitches = (entries: StitchEdit[] = []) => entries.map(stitch => ({...stitch, material: undefined}));
  const differs = (a: unknown, b: unknown) => a !== b && JSON.stringify(a) !== JSON.stringify(b);
  return (state.aiLine ?? null) !== (saved?.aiLine ?? null)
    || differs(state.aiCorrections, saved?.aiCorrections ?? []) || differs(state.aiMargins, saved?.aiMargins ?? [])
    || !same(state.heights.map(h => h.id), saved?.heights ?? []) || differs(state.kerbs, saved?.kerbs ?? [])
    || differs(walls(state.walls), walls(saved?.walls)) || differs(cuts(state.surfaces), cuts(saved?.surfaces))
    || differs(stitches(state.stitches), stitches(saved?.stitches));
}

/** Unsaved user changes only; a required material-layout upgrade is not something Discard can undo. Pure. */
export function hasUnsavedChanges(state: EditState) {
  return state.recipe ? !matchesRecipe(state, state.recipe) : !sameEdits(state, NONE);
}

/** Undo and redo of a track saved as a copy, for the copy's edits to take over (handOver). */
let handed: {name: string; edits: Edits; past: Edits[]; future: Edits[]} | null = null;

const sameEdits = (a: Edits, b: Edits) =>
  same(a.removed.map(d => d.id), b.removed.map(d => d.id)) && same(a.objectSorts, b.objectSorts)
  && same(a.heights.map(h => h.id), b.heights.map(h => h.id)) && same(placedKeys(a.placed), placedKeys(b.placed)) && same(copyKeys(a.copies), copyKeys(b.copies)) && JSON.stringify(a.paints) === JSON.stringify(b.paints)
  && JSON.stringify(a.models) === JSON.stringify(b.models) && JSON.stringify(a.surfaces) === JSON.stringify(b.surfaces)
  && JSON.stringify(a.trees ?? []) === JSON.stringify(b.trees ?? []) && JSON.stringify(a.houses ?? []) === JSON.stringify(b.houses ?? []) && JSON.stringify(a.walls ?? []) === JSON.stringify(b.walls ?? [])
  && JSON.stringify(a.kerbs ?? []) === JSON.stringify(b.kerbs ?? [])
  && JSON.stringify(a.aiCorrections ?? []) === JSON.stringify(b.aiCorrections ?? [])
  && (a.aiLine ?? null) === (b.aiLine ?? null)
  && JSON.stringify(a.aiMargins ?? []) === JSON.stringify(b.aiMargins ?? [])
  && JSON.stringify(a.stitches ?? []) === JSON.stringify(b.stitches ?? [])
  && JSON.stringify(a.treeSpacing ?? null) === JSON.stringify(b.treeSpacing ?? null)
  && JSON.stringify(a.carDensity ?? null) === JSON.stringify(b.carDensity ?? null);

/** The edits of the track name. start() reads them, stop() saves what is left; subscribe and state as useSyncExternalStore wants
    them. bind() says which state of the track file the view shows: the numbers in a list only mean anything for one, so nothing can
    be changed while the two differ. */
export class TrackEdits {
  private now: EditState = {...NONE, keptRevision: 0, recipe: null, canUndo: false, canRedo: false, save: "loading", error: null, inTurn: 0};
  private onMeshes: (meshes: number[], revision: number, more: boolean, trees: TreeFxChange | null, previewed?: ReadonlySet<number> | null, appended?: ModelAppend, matrices?: Record<string, number[]> | null) => void = () => {};
  private onTextures: (textures: {i: number; version: string; size: number}[], paints: string[]) => void = () => {};
  private turns: Promise<unknown> = Promise.resolve();
  private past: Edits[] = [];
  private future: Edits[] = [];
  private history = new HistoryKeys();     // what the server holds of past and future, so a reload keeps them
  private savedEdits: Edits | null = null;
  private base: string | null = null;       // the state of the file the server's list is of
  private bound: string | null = null;      // the state of the file the view shows
  private revision = 0;
  private patchSupported = false;
  private listPartsSupported = false;
  private onServer: Edits | null = this.now;    // what the server holds (null: to be sent whatever it says)
  private timer: ReturnType<typeof setTimeout> | undefined;
  private sending = false;
  private stopped = false;
  private held = false;         // (the track is being written from these edits: hold)
  private opening?: AbortController;
  private asked = 0;            // a new number: what an older read still answers is dropped
  private sent = 0;             // the saves sent so far, and of them the last one answered
  private answered = 0;
  private unanswered: {id: string; number: number}[] = [];      // saves without an answer: one may have reached the file
  // Loaded meshes already placed by the browser since the last write. Any other edit needs the server geometry.
  private previewedMeshes: Set<number> | null = new Set();
  private joining: {key: string; at: number} | null = null;     // the last change, if one the next of its key joins (place)
  private listeners = new Set<() => void>();
  private url: string;
  private send: Send;

  private name: string;

  constructor(name: string, send: Send = (url, options) => fetch(url, options)) {
    this.name = name;
    this.url = `/api/editor/${encodeURIComponent(name)}/edits`;
    this.send = send;
  }

  /** The track was saved as these edits say. */
  markSaved() {
    const e = this.edits();
    this.savedEdits = e;
    this.set({recipe: {at: Date.now() / 1000, deleted: e.removed.map(d => d.id), objectSorts: e.objectSorts,
                       heights: e.heights.map(h => h.id), placed: e.placed, copies: e.copies, paints: e.paints, models: e.models,
                       surfaces: e.surfaces, trees: e.trees, houses: e.houses, walls: e.walls, kerbs: e.kerbs, stitches: e.stitches, aiCorrections: e.aiCorrections, aiLine: e.aiLine ?? null, aiMargins: e.aiMargins, treeSpacing: e.treeSpacing, carDensity: e.carDensity}});
  }

  /** action once all before it are done. Strokes on their way to the server go on in the order they were made, and what comes after
      one waits for it: an undo takes back the stroke just made, a Save writes it, however late its answer comes. */
  inTurn(action: () => unknown) {
    this.set({inTurn: this.now.inTurn + 1});
    this.turns = this.turns.then(action).catch(() => {}).finally(() => this.set({inTurn: this.now.inTurn - 1}));
    return this.turns;
  }

  /** Done when all that is in turn now is: from outside a turn only, a turn waiting for this would wait for itself. */
  settled() {
    return this.turns;
  }

  /** The state of the track file the view shows, null: none yet. */
  boundRevision() {
    return this.bound;
  }

  /** onMeshes gets each answer's meshes the server now hands out otherwise, the revision of its list, whether more changes are on
      their way after it, and the TreeFX trees it changed. Not state: two answers in a row must both arrive. */
  setOnMeshes(onMeshes: typeof this.onMeshes) {
    this.onMeshes = onMeshes;
  }

  setOnTextures(onTextures: typeof this.onTextures) {
    this.onTextures = onTextures;
  }

  /** The track was saved as the copy name: its edits, read anew, take over undo and redo if they are these. */
  handOver(name: string) {
    handed = {name, edits: this.edits(), past: this.past, future: this.future};
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  state = () => this.now;

  private set(change: Partial<EditState>) {
    this.now = {...this.now, ...change};
    for (const listener of this.listeners) listener();
  }

  /** Whether changes can be made now. */
  canEdit() {
    return !this.held && !["loading", "stuck"].includes(this.now.save) && this.bound === this.base && this.bound !== null;
  }

  /** While on, nothing changes: the track is being written from these edits, and "saved" is to mean these. */
  hold(on: boolean) {
    this.held = on;
    this.set({});
  }

  /** The view now shows this state of the track file (null: none yet). */
  bind(revision: string | null) {
    this.bound = revision;
    this.compare();
  }

  /** Whether the view must load the track again to fit the list. */
  viewBehind() {
    return this.base !== null && this.bound !== null && this.base !== this.bound;
  }

  private compare() {
    if (this.now.save === "loading") return;
    if (this.viewBehind()) this.set({save: "stuck", error: TRACK_CHANGED});
    else if (this.now.error === TRACK_CHANGED) this.set({save: "saved", error: null});
    else this.set({});
    // (steps the server doesn't hold, as those a copy took over: they go without waiting for a change)
    if (this.canEdit() && !this.isSaved() && !this.sending) { clearTimeout(this.timer); this.timer = setTimeout(() => void this.flush(), SAVE_AFTER_MS); }
  }

  async start(firstPart?: (signal: AbortSignal) => Promise<void>, retryHistory = true): Promise<void> {
    this.opening?.abort();
    const controller = this.opening = new AbortController();
    this.stopped = false;
    const asked = ++this.asked;
    clearTimeout(this.timer);
    this.set({save: "loading", error: null});
    try {
      const r = await this.send(this.url, firstPart ? {headers: {"X-Map2Lap-Edits": "compact"}, signal: controller.signal} : undefined);
      const d = await r.json();
      if (asked !== this.asked) return;
      if (!r.ok) throw new Error(d.error ?? `${r.status}`);
      this.patchSupported = d.edits_patch === true;
      this.listPartsSupported = d.edits_list_parts === true;
      this.base = d.base;
      this.revision = d.revision;
      const edits = {removed: d.deleted as Removed[], objectSorts: (d.object_sorts ?? []) as string[],
                     heights: (d.heights ?? []) as HeightChange[], placed: (d.placed ?? []) as Placement[], copies: (d.copies ?? []) as ObjectCopy[], paints: (d.paints ?? []) as string[], models: (d.models ?? []) as ModelInstance[],
                     surfaces: (d.surfaces ?? []) as SurfaceCut[], trees: (d.trees ?? []) as AddedTree[], houses: d.houses ?? [], walls: (d.walls ?? []) as WallEdit[],
                     kerbs: (d.kerbs ?? []) as KerbEdit[], aiCorrections: (d.aiCorrections ?? []) as AiCorrection[], aiLine: d.aiLine ?? null, aiMargins: (d.aiMargins ?? []) as AiMargin[], stitches: (d.stitches ?? []) as StitchEdit[], treeSpacing: (d.tree_spacing ?? null) as TreeSpacing | null, carDensity: (d.car_density ?? null) as CarDensity | null};
      const s = d.saved;
      const shared: ("models" | "placed")[] = s?.from_draft ?? [];
      const recipeOf = (current: Edits): Recipe | null => s ? {
        at: s.at, deleted: s.deleted, objectSorts: s.object_sorts, heights: s.heights ?? [],
        placed: shared.includes("placed") ? current.placed : s.placed ?? [],
        models: shared.includes("models") ? current.models : s.models ?? [],
        copies: s.copies ?? [], paints: s.paints ?? [], surfaces: s.surfaces ?? [], trees: s.trees ?? [],
        houses: s.houses ?? [], walls: s.walls ?? [], kerbs: s.kerbs ?? [], stitches: s.stitches ?? [], aiCorrections: s.aiCorrections ?? [],
        aiLine: s.aiLine ?? null, aiMargins: s.aiMargins ?? [], treeSpacing: s.tree_spacing ?? null,
        carDensity: s.car_density ?? null, needsSave: !!s.needs_save,
      } : null;
      const taken = handed?.name === this.name && sameEdits(handed.edits, edits) ? handed : null;
      if (!taken && d.history_pending) {
        this.set({...edits, recipe: recipeOf(edits), keptRevision: d.revision, canUndo: false, canRedo: false});
        await firstPart?.(controller.signal);
        if (asked !== this.asked) return;
        const query = new URLSearchParams({base: d.base, revision: String(d.revision)});
        const response = await this.send(this.url + "/history?" + query, {signal: controller.signal});
        if (asked !== this.asked) return;
        if (retryHistory && response.status === 409) return this.start(firstPart, false);
        const result = await response.json();
        if (asked !== this.asked) return;
        if (!response.ok) throw new Error(result.error ?? `${response.status}`);
        d.history = result.history;
      }
      handed = null;
      this.history = new HistoryKeys();
      // (steps of another draft revision than this one are not its steps)
      const kept = !taken && d.history?.revision === d.revision ? this.history.restore<Edits>(d.history as HistoryChange, edits) : null;
      if (kept) Object.assign(edits, kept.current);
      else if (!taken) this.history.none();
      const recipe = recipeOf(edits);
      this.past = taken?.past ?? kept?.past ?? [];
      this.future = taken?.future ?? kept?.future ?? [];
      this.onServer = edits;
      this.previewedMeshes = new Set();
      this.unanswered = [];
      this.set({...edits, keptRevision: d.revision, recipe, canUndo: this.past.length > 0, canRedo: this.future.length > 0, save: "saved"});
      this.savedEdits = recipe && !hasUnsavedChanges(this.now) ? edits : null;
      this.compare();
    } catch (e) {
      if (asked === this.asked) this.set({save: "stuck", error: (e as Error).message});
    }
  }

  stop() {
    this.stopped = true;
    this.asked++;
    this.opening?.abort();
    this.saveNow(true);
  }

  /** The revision on the server once this requested list lies there; null if it failed or was taken back. */
  async saved() {
    const requested = this.edits();
    while (!this.isSaved() && !["stuck", "failed"].includes(this.now.save)) await new Promise(ok => setTimeout(ok, 50));
    return this.isSaved() && sameEdits(this.edits(), requested) ? this.revision : null;
  }

  /** The list as it is goes to the server now, if it isn't there. leaving: the page closes: the request has to outlive it, and it
      can't wait for the answer to one under way. */
  saveNow(leaving = false) {
    clearTimeout(this.timer);
    void this.flush(leaving);
  }

  remove(items: Removed[]) {
    const have = new Set(this.now.removed.map(r => r.id));
    this.change({...this.edits(), removed: [...this.now.removed, ...items.filter(r => !have.has(r.id))]});
  }

  /** Explicit objects and any whole sorts selected together are one delete and one undo. */
  removeSelected(items: Removed[], groups: {sort: string}[]) {
    const have = new Set(this.now.removed.map(r => r.id));
    this.change({...this.edits(), removed: [...this.now.removed, ...items.filter(r => !have.has(r.id))],
      objectSorts: [...new Set([...this.now.objectSorts, ...groups.map(g => g.sort)])]});
  }

  /** A connected surface section and its anchored objects, as one change and one Undo. */
  removeSurfaceSection(cuts: SurfaceCut[], items: Removed[] = []) {
    if (!this.canEdit()) return false;
    const surfaces = [...joinedCuts(this.now.surfaces.filter(s => !s.material), cuts), ...this.now.surfaces.filter(s => s.material)];
    const have = new Set(this.now.removed.map(r => r.id));
    const removed = [...this.now.removed, ...items.filter(r => !have.has(r.id))];
    if (JSON.stringify(surfaces) === JSON.stringify(this.now.surfaces) && removed.length === this.now.removed.length) return false;
    this.change({...this.edits(), surfaces, removed});
    return true;
  }

  /** Stretches of road verge, by their triangles, as one change and one Undo. */
  removeSurfaces(cuts: SurfaceCut[]) {
    return this.removeSurfaceSection(cuts);
  }

  /** All listed objects of a sort (track/objectlist.py), wherever they stand. */
  removeObjectSort(sort: string) {
    if (!this.now.objectSorts.includes(sort)) this.change({...this.edits(), objectSorts: [...this.now.objectSorts, sort]});
  }

  /** A stroke of the brush, as the server made it. */
  addHeight(change: HeightChange) {
    this.change({...this.edits(), heights: [...this.now.heights, change]});
  }

  /** Update the active smoothing result instead of adding it again; its adjustments share one Undo entry. */
  replaceHeight(previous: string | string[] | null, height: HeightChange | null, join: boolean) {
    const old = new Set(previous === null ? [] : typeof previous === "string" ? [previous] : previous);
    if (!this.canEdit() || [...old].some(id => !this.now.heights.some(h => h.id === id))) return false;
    const next = {...this.edits(), heights: [...this.now.heights.filter(h => !old.has(h.id)), ...(height ? [height] : [])]};
    if (sameEdits(next, this.edits())) return true;
    if (join && this.past.length) {
      if (sameEdits(next, this.past.at(-1)!)) this.past.pop();
      this.future = [];
      this.apply(next);
    } else this.change(next);
    return true;
  }

  /** A new instance, as one undoable step; its source remains ready for the next click. */
  addCopy(copy: ObjectCopy, house?: HouseEdit) {
    const houses = house ? [...this.now.houses, {...house, id: copy.id + "#0"}] : this.now.houses;
    this.change({...this.edits(), houses, copies: [...this.now.copies, copy]});
  }

  /** A selected kerb stretch as one Undo step; its generated mesh comes from the server. */
  addKerb(kerb: KerbEdit) {
    this.change({...this.edits(), kerbs: [...this.now.kerbs, kerb]});
  }

  /** A kerb's whole record replaced, as one Undo step (a free kerb growing by a click). */
  replaceKerb(id: string, kerb: KerbEdit) {
    this.change({...this.edits(), kerbs: this.now.kerbs.map(k => k.id === id ? kerb : k)});
  }

  /** Adjust one existing kerb profile without changing its road range. */
  updateKerb(id: string, patch: Partial<Pick<KerbEdit, "side" | "profile" | "width" | "height">>) {
    this.change({...this.edits(), kerbs: this.now.kerbs.map(kerb => kerb.id === id ? {...kerb, ...patch} : kerb)});
  }

  /** Add a marked hint with its values as one Undo step. */
  addAiMargin(margin: AiMargin, wheelField?: "left" | "right" | "value") {
    this.change({...this.edits(), aiMargins: [...this.now.aiMargins, margin]}, wheelField && `margin:${margin.id}:${wheelField}`);
  }

  /** Change a hint’s anchors or settings. Switching both sides Off removes a passing margin. */
  updateAiMargin(id: string, patch: Partial<Pick<AiMargin, "start" | "end" | "value" | "left" | "right">>, wheelField?: "left" | "right" | "value") {
    const current = this.now.aiMargins.find(m => m.id === id);
    if (!current) return;
    const anchors = {start: patch.start ?? current.start, end: patch.end ?? current.end};
    const next: AiMargin = current.kind ? {...current, ...anchors, value:patch.value ?? current.value}
      : {...current, ...anchors, left:patch.left === undefined ? current.left : patch.left,
        right:patch.right === undefined ? current.right : patch.right};
    if (next.value === current.value && next.left === current.left && next.right === current.right &&
        next.start === current.start && next.end === current.end) return;
    const aiMargins = next.left === null && next.right === null ? this.now.aiMargins.filter(m => m.id !== id)
      : this.now.aiMargins.map(m => m.id === id ? next : m);
    this.change({...this.edits(), aiMargins}, wheelField && `margin:${id}:${wheelField}`);
  }

  /** Remove the stretch with id as one Undo step. */
  removeAiMargin(id: string) {
    this.change({...this.edits(), aiMargins: this.now.aiMargins.filter(m => m.id !== id)});
  }

  addAiCorrection(move: AiCorrection) {
    const corrections = [...this.now.aiCorrections];
    const index = corrections.findIndex(item => item.id === move.id);
    if (index < 0) corrections.push(move);
    else corrections[index] = move;
    this.change({...this.edits(), aiCorrections: corrections});
  }

  removeAiCorrection(id: string) {
    this.change({...this.edits(), aiCorrections: this.now.aiCorrections.filter(item => item.id !== id)});
  }

  /** A rebuilt road stretch as one Undo step, replacing the stitches it grew over; meshes and cut-out faces come from the server. */
  addStitch(stitch: StitchEdit, replaces: string[] = []) {
    this.change({...this.edits(), stitches: [...this.now.stitches.filter(s => !replaces.includes(s.id)), stitch]});
  }

  /** Remove a rebuilt stretch, restoring the faces it cut out. */
  removeStitch(id: string) {
    this.change({...this.edits(), stitches: this.now.stitches.filter(stitch => stitch.id !== id)});
  }

  /** Remove a kerb stretch, including one already saved into the track's recipe. */
  removeKerb(id: string) {
    this.change({...this.edits(), kerbs: this.now.kerbs.filter(kerb => kerb.id !== id)});
  }

  /** A TreeFX tree Copy placed, as one undoable step. */
  addTree(tree: AddedTree) {
    this.change({...this.edits(), trees: [...this.now.trees, tree]});
  }

  /** Remove a refused background copy from every history snapshot; other user edits keep their order. */
  rejectCopy(id: string) {
    this.rejectModels([id]);
  }

  /** Remove a refused batch and its poses from every history snapshot in one pass. */
  rejectModels(ids: string[]) {
    const rejected = new Set(ids), owner = (id: string) => id.split("#")[0];
    const without = (e: Edits): Edits => ({...e, copies: e.copies.filter(c => !rejected.has(c.id)), models: e.models.filter(m => !rejected.has(m.id)),
      trees: e.trees.filter(t => !rejected.has(t.id)), houses: e.houses.filter(h => !rejected.has(owner(h.id))),
      placed: e.placed.filter(p => !rejected.has(owner(p.id))), removed: e.removed.filter(d => !rejected.has(owner(d.id)))});
    const clean = without(this.edits());
    const distinct = (history: Edits[]) => history.map(without).filter((e, i, all) => !sameEdits(e, all[i + 1] ?? clean));
    this.past = distinct(this.past); this.future = distinct(this.future);
    // A definitive refusal or conflict stays blocked for Read again. An uncertain network result is compensated by autosave.
    if (this.now.save === "stuck") this.set({...clean, canUndo: this.past.length > 0, canRedo: this.future.length > 0});
    else this.apply(clean);
  }

  /** An asset binding and its prepared source pose enter the same undo step; rebinding preserves identity and pose. */
  addModel(model: ModelInstance, prepared: Placement[] = []) {
    this.addModels([model], prepared);
  }

  /** A whole selection of replacements and their source poses enters one Undo step. */
  addModels(models: ModelInstance[], prepared: Placement[] = [], cuts: SurfaceCut[] = []) {
    const ids = new Set(prepared.map(p => p.id));
    const modelIds = new Set(models.map(m => m.id));
    const surfaces = cuts.length ? [...joinedCuts(this.now.surfaces.filter(s => !s.material), cuts), ...this.now.surfaces.filter(s => s.material)] : this.now.surfaces;
    this.change({...this.edits(), surfaces, models: [...this.now.models.filter(m => !modelIds.has(m.id)), ...models],
      placed: [...this.now.placed.filter(p => !ids.has(p.id)), ...prepared]});
  }

  /** Applying an area again moves that immutable edit last; its old colour is not layered into the edge. */
  addPaint(id: string) {
    if (this.now.paints.at(-1) === id) return;
    this.change({...this.edits(), paints: [...this.now.paints.filter(p => p !== id), id]});
  }

  /** One applied texture with other settings: its new edit takes the old one's place, so what lies over it still does. */
  replacePaint(old: string, id: string) {
    if (old === id || !this.now.paints.includes(old)) return;
    this.change({...this.edits(), paints: this.now.paints.filter(p => p !== id).map(p => p === old ? id : p)});
  }

  /** Objects placed anew, each instead of how it was placed before; one placed as built is left out. join: a key, the change goes with the
      last one into one step to undo if that had the same key and came a moment ago (the notches of a wheel). */
  place(items: Placement[], join?: string, previewed?: Set<number>) {
    const ids = new Set(items.map(p => p.id));
    const moved = items.filter(p => !isUnplaced(p));
    const placed = [...this.now.placed.filter(p => !ids.has(p.id)), ...moved];
    // Inverting a rotation or scale on float32 vertices leaves rounding errors. When a pose
    // returns to its source, replace the immediate preview with the exact mesh from the server.
    this.change({...this.edits(), placed}, join, moved.length === items.length ? previewed : undefined);
  }

  /** How the object id is placed now, undefined: as built. */
  placementOf(id: string) {
    return this.now.placed.find(p => p.id === id);
  }

  /** Capture the placements confirmed when a view read starts. A reply may update each object whose placement still matches. */
  modelPoseFilter = () => {
    const confirmed = this.onServer?.placed;
    let compared: Placement[] | undefined;
    const changed = new Set<string>();
    return (instance: string) => {
      const current = this.now.placed;
      if (!confirmed || current === confirmed) return true;
      if (current !== compared) {
        compared = current;
        changed.clear();
        // Edits share untouched placement entries. Include removals so Undo or Reset can win over a pending read.
        const retained = new Set(current);
        const previous = new Set(confirmed);
        for (const p of confirmed) if (!retained.has(p)) changed.add(p.id);
        for (const p of current) if (!previous.has(p)) changed.add(p.id);
      }
      return !changed.has(instance + "#0");
    };
  };

  setSurfaces(surfaces: SurfaceCut[], stitches = this.now.stitches) {
    if (JSON.stringify(this.now.surfaces) !== JSON.stringify(surfaces) || JSON.stringify(this.now.stitches) !== JSON.stringify(stitches)) this.change({...this.edits(), surfaces, stitches});
  }

  /** The prepared wall settings as one undoable edit. */
  setHouse(edit: HouseEdit) {
    const houses = this.now.houses.filter(h => h.id !== edit.id);
    const {id, ...overrides} = edit;
    if (Object.values(overrides).some(value => value !== undefined && value !== "")) houses.push({id, ...overrides});
    this.change({...this.edits(), houses});
  }

  setWalls(walls: WallEdit[]) {
    if (JSON.stringify(walls) !== JSON.stringify(this.now.walls)) this.change({...this.edits(), walls});
  }

  /** Adopt the immutable lap and both independent reset choices in one history entry. */
  acceptRecording(aiLine: string, resetHints: boolean, resetMoves: boolean) {
    this.change({...this.edits(), aiLine, aiMargins: resetHints ? [] : this.now.aiMargins,
      aiCorrections: resetMoves ? [] : this.now.aiCorrections});
  }

  /** A prepared spacing layer as one undoable edit, kept separately from manual deletions. */
  setTreeSpacing(treeSpacing: TreeSpacing) {
    if (JSON.stringify(treeSpacing) !== JSON.stringify(this.now.treeSpacing)) this.change({...this.edits(), treeSpacing});
  }

  /** The parked-car percentage layer as one undoable edit, independent of manual deletion. */
  setCarDensity(carDensity: CarDensity) {
    if (JSON.stringify(carDensity) !== JSON.stringify(this.now.carDensity)) this.change({...this.edits(), carDensity});
  }

  /** Whether anything is changed. */
  changed() {
    return this.now.removed.length > 0 || this.now.objectSorts.length > 0 || this.now.heights.length > 0
      || this.now.placed.length > 0 || this.now.copies.length > 0 || this.now.paints.length > 0 || this.now.models.length > 0
      || this.now.surfaces.length > 0 || this.now.trees.length > 0 || this.now.houses.length > 0 || this.now.walls.length > 0 || this.now.kerbs.length > 0 || this.now.stitches.length > 0 || this.now.aiCorrections.length > 0 || !!this.now.aiLine || this.now.aiMargins.length > 0 || !!this.now.treeSpacing || !!this.now.carDensity;
  }

  /** Unsaved changes taken back to the last Save, as one step that can be undone. */
  async discard() {
    if (!this.canEdit() || !hasUnsavedChanges(this.now)) return;
    let target = this.savedEdits ?? NONE;
    if (this.now.recipe && !this.savedEdits) {
      const base = this.base, asked = this.asked;
      this.hold(true);
      try {
        const response = await this.send(this.url + "/saved"), d = await response.json();
        if (asked !== this.asked) return;
        if (!response.ok) throw new Error(d.error ?? "Could not read the last Save");
        if (d.base !== base || this.base !== base) throw new Error(TRACK_CHANGED);
        target = {removed: d.deleted ?? [], objectSorts: d.object_sorts ?? [],
          heights: d.heights ?? [], placed: d.placed ?? [], copies: d.copies ?? [], paints: d.paints ?? [], models: d.models ?? [],
          surfaces: d.surfaces ?? [], trees: d.trees ?? [], houses: d.houses ?? [], walls: d.walls ?? [], kerbs: d.kerbs ?? [], stitches: d.stitches ?? [], aiCorrections: d.aiCorrections ?? [], aiLine: d.aiLine ?? null, aiMargins: d.aiMargins ?? [], treeSpacing: d.tree_spacing ?? null, carDensity: d.car_density ?? null};
        this.savedEdits = target;
      } catch (error) {
        const message = (error as Error).message;
        this.set({error: message, ...(message === TRACK_CHANGED ? {save: "stuck" as const} : {})});
        return;
      } finally { this.hold(false); }
    }
    if (this.canEdit() && !sameEdits(this.edits(), target)) this.change(target);
  }

  private edits(): Edits {
    return {removed: this.now.removed, objectSorts: this.now.objectSorts, heights: this.now.heights, placed: this.now.placed, copies: this.now.copies, paints: this.now.paints, models: this.now.models,
            surfaces: this.now.surfaces, trees: this.now.trees, houses: this.now.houses, walls: this.now.walls, kerbs: this.now.kerbs, stitches: this.now.stitches, aiCorrections: this.now.aiCorrections, aiLine: this.now.aiLine ?? null, aiMargins: this.now.aiMargins, treeSpacing: this.now.treeSpacing, carDensity: this.now.carDensity};
  }

  private applyHistory(next: Edits, preview?: (from: Placement[], to: Placement[]) => void) {
    // Reopened history shares its items with the draft, even when it has separate list containers.
    const sameItems = (a: object[], b: object[]) => a === b || (a.length === b.length && a.every((v, i) => v === b[i]));
    if (preview && next.placed !== this.now.placed && sameItems(this.now.models, next.models) && sameItems(this.now.heights, next.heights))
      preview(this.now.placed, next.placed);
    this.apply(next);
  }

  undo(preview?: (from: Placement[], to: Placement[]) => void) {
    if (!this.canEdit()) return;
    this.joining = null;
    const last = this.past.pop();
    if (!last) return;
    this.future.push(this.edits());
    this.applyHistory(last, preview);
  }

  redo(preview?: (from: Placement[], to: Placement[]) => void) {
    if (!this.canEdit()) return;
    this.joining = null;
    const next = this.future.pop();
    if (!next) return;
    this.past.push(this.edits());
    this.applyHistory(next, preview);
  }

  private change(edits: Edits, join?: string, previewed?: Set<number>) {
    if (!this.canEdit()) return;
    const now = performance.now();
    // A wheel burst keeps the snapshot from before its first notch.
    if (!join || this.joining?.key !== join || now - this.joining.at >= JOIN_MS || !this.past.length)
      this.past.push(this.edits());
    this.joining = join ? {key:join, at:now} : null;
    if (this.past.length > HISTORY) this.past.shift();
    this.future = [];
    this.apply(edits, previewed, !!join && edits.placed !== this.now.placed);
  }

  private apply(edits: Edits, previewed?: Set<number>, wheelPlacement = false) {
    if (previewed) {
      for (const mesh of previewed) this.previewedMeshes?.add(mesh);
    } else this.previewedMeshes = null;
    // (a height change or a placement at once: the view shows it by what the server hands out, deleting is shown here and can wait for more)
    const after = edits.heights === this.now.heights && edits.placed === this.now.placed && edits.copies === this.now.copies && edits.paints === this.now.paints && edits.models === this.now.models
      && edits.trees === this.now.trees && edits.houses === this.now.houses && edits.walls === this.now.walls && edits.kerbs === this.now.kerbs && edits.aiCorrections === this.now.aiCorrections && edits.aiMargins === this.now.aiMargins && edits.stitches === this.now.stitches && edits.treeSpacing === this.now.treeSpacing && edits.carDensity === this.now.carDensity ? SAVE_AFTER_MS : 0;
    this.set({...edits, canUndo: this.past.length > 0, canRedo: this.future.length > 0, save: "waiting", error: null});
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), wheelPlacement ? SAVE_AFTER_MS : after);
  }

  private isSaved() {
    return this.now.removed === this.onServer?.removed
      && this.now.objectSorts === this.onServer?.objectSorts && this.now.heights === this.onServer?.heights && this.now.placed === this.onServer?.placed && this.now.copies === this.onServer?.copies && this.now.paints === this.onServer?.paints && this.now.models === this.onServer?.models
      && this.now.surfaces === this.onServer?.surfaces && this.now.trees === this.onServer?.trees && this.now.houses === this.onServer?.houses && this.now.walls === this.onServer?.walls && this.now.kerbs === this.onServer?.kerbs && this.now.aiCorrections === this.onServer?.aiCorrections && this.now.aiLine === this.onServer?.aiLine && this.now.aiMargins === this.onServer?.aiMargins && this.now.stitches === this.onServer?.stitches
      && this.now.treeSpacing === this.onServer?.treeSpacing && this.now.carDensity === this.onServer?.carDensity
      && this.history.saved(this.past, this.future);
  }

  /** The server kept the steps sent (from past and future as they were then), of them answer's newest; the older ones go here too.
      missing: it lost some it was thought to hold, it is sent all again. No answer (an older server): all of them. */
  private kept(sent: Sent, past: Edits[], future: Edits[], answer?: {past: number; future: number; missing: boolean} | null) {
    if (answer?.missing) return this.history.forget();
    const keptPast = answer?.past ?? sent.change.past.length, keptFuture = answer?.future ?? sent.change.future.length;
    const gone = new Set<Edits>([...past.slice(0, past.length - keptPast), ...future.slice(0, future.length - keptFuture)]);
    if (gone.size) {
      this.past = this.past.filter(e => !gone.has(e));
      this.future = this.future.filter(e => !gone.has(e));
      this.set({canUndo: this.past.length > 0, canRedo: this.future.length > 0});
    }
    this.history.confirm(sent, keptPast, keptFuture);
  }

  /** The changes after the last one the server kept are taken back, as by Undo, with the reason as `refused`. */
  private refuse(message: string) {
    const back = this.onServer!;
    this.previewedMeshes = new Set();
    if (back.placed !== this.now.placed) this.onMeshes([], this.revision, false, null, null, undefined, null);
    let k = this.past.length - 1;
    while (k >= 0 && !sameEdits(this.past[k], back)) k--;
    if (k >= 0) this.past = this.past.slice(0, k);
    this.future = [];
    clearTimeout(this.timer);
    this.set({...back, canUndo: this.past.length > 0, canRedo: false, save: "saved", error: null,
              refused: {message, n: (this.now.refused?.n ?? 0) + 1}});
    if (!this.isSaved()) this.timer = setTimeout(() => void this.flush(), SAVE_AFTER_MS);     // (its steps are fewer now)
  }

  private async flush(leaving = false) {
    // (one save at a time, each from the answer of the one before: a late answer can't undo a newer list. Only a page closing can't
    // wait: its save goes along, naming the one under way as unanswered.)
    if (this.isSaved() && !this.sending && ["waiting", "failed"].includes(this.now.save)) {
      return this.set({save: "saved", error: null});    // (undone before it went out: what the server holds already)
    }
    if ((this.sending && !leaving) || this.now.save === "loading" || this.now.save === "stuck" || this.isSaved() || this.bound === null) return;
    const previewed = this.previewedMeshes;
    this.previewedMeshes = new Set();
    const edits = this.edits(), number = ++this.sent, id = `${Date.now()}-${number}-${Math.random().toString(36).slice(2, 10)}`;
    const steps = this.history.change(this.past, this.future), past = [...this.past], future = [...this.future];
    // A lost reply can mean the server applied that request already. Send the complete desired state then,
    // including sections restored by Undo while waiting for the reply.
    const baseline = this.patchSupported && this.unanswered.length === 0 ? this.onServer : null;
    const body = JSON.stringify({base: this.bound, revision: this.revision, id, patch: baseline ? true : undefined, keep_unchanged_paints: baseline ? true : undefined,
      ...draftSections(edits, baseline, this.listPartsSupported), unanswered: this.unanswered.map(u => u.id), history: steps.change});
    this.unanswered = [...this.unanswered, {id, number}].slice(-MAX_UNANSWERED);
    this.sending = true;
    this.set({save: "saving"});
    try {
      const r = await this.send(this.url, {method: "PUT", headers: {"Content-Type": "application/json"}, body,
                                           keepalive: leaving && body.length < KEEPALIVE_BYTES});
      const d = await r.json().catch(() => ({}));
      if (number >= this.sent) this.sending = false;
      if (number < this.answered) return;       // (a newer save got through already)
      if ([400, 413].includes(r.status) && this.onServer) {
        // (this change can never go through, as a kerb whose edge crosses itself: it alone is taken back, the rest stays,
        // Undo with it; nothing is locked)
        this.sending = false;
        return this.refuse(d.error ?? `${r.status}`);
      }
      if ([404, 409].includes(r.status)) {
        // (409: another tab or a build. 400, 404, 413: the same request can't ever go through, trying again helps nothing.)
        this.sending = false;
        return this.set({save: "stuck", error: r.status === 409 ? CHANGED_ELSEWHERE : (d.error ?? `${r.status}`)});
      }
      if (!r.ok) throw new Error(d.error ?? `${r.status}`);
      if (!Number.isSafeInteger(d?.revision)) throw new Error("The draft save response was incomplete");
      this.answered = number;
      this.revision = d.revision;
      this.onServer = edits;
      this.kept(steps, past, future, d.history);
      this.unanswered = this.unanswered.filter(u => u.number > number);
      const more = !this.isSaved();
      if (more && !previewed) this.previewedMeshes = null;  // the next pose was previewed before this correction arrived
      this.onMeshes(d.meshes ?? [], d.revision, more, d.treefx ?? null, previewed, d.model_append, d.model_matrices);
      if (d.textures !== null) this.onTextures(d.textures ?? [], edits.paints);
      this.set({keptRevision: d.revision});
      if (!this.isSaved()) return void this.flush(leaving);
      if (!this.sending) this.set({save: "saved", error: null});
    } catch (e) {
      this.previewedMeshes = null;
      if (number >= this.sent) this.sending = false;
      this.set({save: "failed", error: (e as Error).message});
      if (!this.stopped) this.timer = setTimeout(() => void this.flush(), RETRY_MS);
    }
  }
}
