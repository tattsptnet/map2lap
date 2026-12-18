// The objects of the track the view shows: which triangles of the loaded meshes each takes (the build's list), what belongs to
// which, and which the draft leaves out; the TreeFX trees (treeFx.ts), which have no triangles, by their rooms. A left out
// object's triangles shrink to a point: nothing draws or hits them, the others keep their numbers.
import * as THREE from "three";
import {ObjectTint} from "./objectTint";
import {FrameFit} from "./objectFrame";
import type {MeshInfo, TrackIndex} from "../types";
import {childrenOf, countOfSort, idsOfSorts, objectAt, objectIndex, takenAlong} from "./inspect";
import {cutsOf, isRoadTop, isVerge, joinedCuts, type SurfaceCut} from "./surfaceCuts";

export const STRUCTURAL = new Set(["power line", "retaining wall", "parapet"]);
/** Kinds picked for their material only, never moved, copied or deleted: an imported Kunos layout's ground (kunosobjects.GROUND_KIND),
    whose physics would stay where it is under the hole. */
export const FIXED = new Set(["kunos_ground"]);
const TREES = "trees#";                                 // (a TreeFX tree's id: objectlist.TREEFX)

/** The triangles of a mesh that make up an object. */
export interface Piece {
  mesh: number;
  from: number;
  end: number;
}

/** What TrackObjects asks of the TreeFX trees (treeFx.ts): they have no triangles in the kn5, their ids are "trees#<number>". */
export interface TreeRooms {
  bounds(id: string, shown?: boolean, fit?: FrameFit): THREE.Box3 | null;
  countOf(model: string, ids: ReadonlySet<string>, sorts: ReadonlySet<string>): number;
  countTrees(ids: ReadonlySet<string>, sorts: ReadonlySet<string>): number;
  idsOf(model?: string): string[];
}

/** What TrackObjects needs of the view it serves. */
export interface ObjectHost {
  data(): TrackIndex | null;            // the track's index as the view has it now
  mesh(i: number): THREE.Mesh | undefined;      // the loaded mesh number i
  loaded(): Iterable<THREE.Mesh>;       // all loaded meshes
  modelBounds(base: string, fit?: FrameFit): THREE.Box3 | null;  // the room an imported model's instance takes, null for none
  tintInstances(ids: ReadonlySet<string>): void;
  trees(): TreeRooms;                   // the TreeFX trees: rooms and counts by id and model
  take(bytes: number): void;            // memory a mesh's copy of its indices takes
  changed(): void;                      // what is shown changed: drawn again, what the mouse points at looked at again
  removedChanged(): void;               // what is left out changed: the frames of marked sorts too
}

/** The objects of the track a view shows and what of them is left out. clear() forgets them. */
export class TrackObjects {
  private tint = new ObjectTint();
  private countListeners = new Set<() => void>();
  private countVersion = 0;
  subscribeCounts = (listener: () => void) => { this.countListeners.add(listener); return () => { this.countListeners.delete(listener); }; };
  countsRevision = () => this.countVersion;
  countsChanged() { this.countVersion++; for (const listener of this.countListeners) listener(); }
  private wallHidden: [number, number, number][] = [];
  private objectPieces: ReturnType<typeof objectIndex> = new Map();    // the build's objects by mesh number
  private belonging: ReturnType<typeof childrenOf> = new Map();        // what belongs to which of them
  private surfacesOut = new Map<string, [number, number][]>();   // the verge's triangles left out, by mesh name (as setRemovedSurfaces was told)
  private removedIds = new Set<string>();               // the ids of the objects left out, those of the sorts below too
  private named: {ids: string[]; objectSorts: Set<string>} = {ids: [], objectSorts: new Set()};    // (as setRemoved was told)
  private listedOut = new Map<number, Piece[]>();       // what of the listed objects left out lies in each mesh, for one loading later
  private host: ObjectHost;

  constructor(host: ObjectHost) {
    this.host = host;
  }

  /** The ids of the objects left out now. */
  get removed(): ReadonlySet<string> { return this.removedIds; }

  /** The sorts named to leave out (the models of TreeFX trees among them: treeFx leaves those out itself). */
  get removedObjectSorts(): ReadonlySet<string> { return this.named.objectSorts; }

  /** The objects of an index, all of them (a track opened or its models reloaded); what to leave out follows with rewant. */
  index(objects: TrackIndex["objects"]) {
    this.objectPieces = objectIndex(objects);
    this.belonging = childrenOf(objects);
    this.countsChanged();
  }

  /** The copies' objects anew, copyObjects: only copied lists changed, the source's indexes (millions of entries) stay. */
  indexCopies(copyObjects: TrackIndex["objects"]) {
    for (const [key, pieces] of this.objectPieces) if (pieces[0]?.id.startsWith("copy_")) this.objectPieces.delete(key);
    for (const key of this.belonging.keys()) if (key.startsWith("copy_")) this.belonging.delete(key);
    this.indexAdded(copyObjects);
  }

  /** Add disjoint object and mesh numbers to the existing picking index. */
  indexAdded(objects: TrackIndex["objects"]) {
    for (const [key, value] of objectIndex(objects)) this.objectPieces.set(key, value);
    for (const [key, value] of childrenOf(objects)) this.belonging.set(key, value);
    this.countsChanged();
  }

  /** What to leave out worked out again for the index as it is now; show: the loaded meshes follow at once. */
  rewant(show = false) {
    const previous = this.removedIds;
    this.removedIds = this.wanted();
    this.noteListedOut();
    if (!show) return;
    for (const id of previous) if (!this.removedIds.has(id)) this.leaveOut(id, false);
    for (const id of this.removedIds) if (!previous.has(id)) this.leaveOut(id, true);
  }

  /** The ids with what belongs to them. */
  withMembers(ids: Iterable<string>) { return takenAlong(ids, this.belonging); }

  /** Whether listed objects lie in mesh number i. */
  holds(i: number) { return this.objectPieces.has(i); }

  /** Only explicit wall selections can receive a wall edit; mixed object selections need their own tools. */
  wallIds(ids: string[]) {
    const data = this.host.data();
    return ids.every(id => {
      const [tile, number] = id.split("#");
      return ["retaining wall", "parapet"].includes(data?.objects[tile]?.kinds[Number(number)] ?? "");
    }) ? ids : [];
  }

  /** The listed objects' pieces in mesh number i, by their first triangle. */
  piecesIn(i: number) { return this.objectPieces.get(i); }

  /** The id of the listed object face of mesh number i belongs to, null for none. */
  objectAt(i: number, face: number) { return objectAt(this.objectPieces.get(i), face); }

  /** Whether the listed object id is of a FIXED kind. */
  fixed(id: string) {
    const at = id.lastIndexOf("#"), list = this.host.data()?.objects?.[id.slice(0, at)];
    return !!list && FIXED.has(list.kinds[Number(id.slice(at + 1))]);
  }

  /** The listed object at the top of what id belongs to (a house for its sign and door); id itself when it is not listed. */
  rootOf(id: string) {
    const at = id.lastIndexOf("#"), list = this.host.data()?.objects?.[id.slice(0, at)];
    let k = Number(id.slice(at + 1));
    while (list && list.parents[k] >= 0) k = list.parents[k];
    return list ? `${id.slice(0, at)}#${k}` : id;
  }

  /** Generated house owning the picked facade, sign or door. Pure. */
  houseOf(id: string) {
    const root = this.rootOf(id), [tile, k] = root.split("#");
    return !tile.startsWith("instance_") && this.host.data()?.objects[tile]?.kinds[Number(k)] === "house" ? root : null;
  }

  /** A mesh just loaded leaves out what the draft leaves out of it. */
  hideIn(mesh: THREE.Mesh) {
    const info = mesh.userData.info as MeshInfo;
    for (const piece of this.listedOut.get(info.i) ?? []) this.leaveOutIn(mesh, piece, true);
    for (const [from, count] of this.surfacesOut.get(info.name) ?? []) this.leaveOutIn(mesh, {mesh: info.i, from, end: from + count}, true);
    for (const [i, from, count] of this.wallHidden) if (i === info.i) this.leaveOutIn(mesh, {mesh: i, from, end: from + count}, true);
  }

  /** Edited wall meshes replace their original face ranges. Undo restores them before applying other deletions. */
  setWallHidden(pieces: [number, number, number][]) {
    for (const [i, from, count] of this.wallHidden) {
      const mesh = this.host.mesh(i);
      if (mesh) this.leaveOutIn(mesh, {mesh: i, from, end: from + count}, false);
    }
    this.wallHidden = pieces;
    for (const mesh of this.host.loaded()) this.hideIn(mesh);
    this.host.changed();
  }

  /** Another track: all forgotten. What is left out stays named until the draft says otherwise. */
  clear() {
    this.wallHidden = [];
    this.objectPieces = new Map();
    this.belonging = new Map();
    this.countsChanged();
  }

  /** The objects with these ids ("<mesh as built>#<number>", "trees#<number>") and those of objectSorts (a listed sort or a tree's
      model) are left out from now on, those not named come back. What goes is what any of them takes along: a span two poles share
      stays out while one does. */
  setRemoved(ids: string[], objectSorts: string[] = []) {
    this.named = {ids, objectSorts: new Set(objectSorts)};
    const wanted = this.wanted();
    let back = false;
    for (const id of this.removedIds) {
      if (!wanted.has(id)) {
        this.leaveOut(id, false);
        back = true;
      }
    }
    // (what came back may have held a part of what stays out: a house back, its sign deleted by itself)
    for (const id of wanted) if (back || !this.removedIds.has(id)) this.leaveOut(id, true);
    this.removedIds = wanted;
    this.noteListedOut();
    this.host.removedChanged();
  }

  /** The road verge's triangles the draft leaves out (surfaceCuts), each mesh's as it loads too; those no longer named come back.
      A verge mesh holds no objects, so its triangles are only ever left out this way. */
  setRemovedSurfaces(cuts: SurfaceCut[]) {
    const before = this.surfacesOut;
    this.surfacesOut = new Map(cuts.filter(cut => !cut.material).map(cut => [cut.mesh, cut.faces]));
    for (const mesh of this.host.loaded()) {
      const info = mesh.userData.info as MeshInfo;
      if (!before.has(info.name) && !this.surfacesOut.has(info.name)) continue;
      for (const [from, count] of before.get(info.name) ?? []) this.leaveOutIn(mesh, {mesh: info.i, from, end: from + count}, false);
      for (const [from, count] of this.surfacesOut.get(info.name) ?? []) this.leaveOutIn(mesh, {mesh: info.i, from, end: from + count}, true);
    }
    this.host.changed();
  }

  /** A selection's triangles as cuts of the draft, null unless all of it is road verge. */
  surfaceCuts(meshes: {mesh: number; faces: number[]}[], road = false) {
    const infos = this.host.data()?.meshes ?? [];
    const liveStitches = new Set(road ? infos.filter(m => m.stitch_surface).map(m => m.i) : []);
    const sourceMeshes = meshes.filter(m => !liveStitches.has(m.mesh));
    if (meshes.length && !sourceMeshes.length) return [];
    const strips = new Set(road ? infos.filter(m => m.approach_strip).map(m => m.name) : []);
    const cuts = cutsOf(sourceMeshes, new Map(infos.map(m => [m.i, m.name])), road ? name => isRoadTop(name) || strips.has(name) : isVerge);
    if (!cuts) return null;
    const sources = new Map(infos.map(m => [m.name, m.verge_source]));
    return joinedCuts([], cuts.map(cut => {
      const source = sources.get(cut.mesh);
      if (!source) return cut;
      const faces: [number, number][] = [];
      let local = 0, index = 0;
      for (const [first, count] of source.faces) {
        while (index < cut.faces.length) {
          const [a, n] = cut.faces[index];
          const start = Math.max(a, local), end = Math.min(a + n, local + count);
          if (end > start) faces.push([first + start - local, end - start]);
          if (a + n > local + count) break;
          index++;
        }
        local += count;
      }
      return {mesh: source.mesh, faces};
    }));
  }

  /** The ids to leave out: those named, and the listed objects of the sorts named. */
  private wanted(named = this.named) {
    const data = this.host.data();
    return new Set([...named.ids, ...(data?.model_replacements ?? []), ...idsOfSorts(data?.objects ?? {}, named.objectSorts)]);
  }

  /** listedOut for what is left out now: a whole sort of a long track is thousands of objects, too many to look through for each
      mesh that loads. */
  private noteListedOut() {
    this.listedOut = new Map();
    for (const id of this.removedIds) {
      for (const piece of this.piecesOf(id)) {
        if (!this.listedOut.has(piece.mesh)) this.listedOut.set(piece.mesh, []);
        this.listedOut.get(piece.mesh)!.push(piece);
      }
    }
  }

  /** How many objects of a listed sort or trees of a model the track still shows, over all of it, with these edits (the page's, as
      it renders: the view takes them only after): what the button to delete them all says. */
  countOfListed(sort: string, ids: string[], objectSorts: string[]) {
    const data = this.host.data();
    if (!data) return 0;
    return countOfSort(data.objects, sort, takenAlong(this.wanted({ids, objectSorts: new Set(objectSorts)}), this.belonging))
      + this.host.trees().countOf(sort, new Set(ids), new Set(objectSorts));
  }

  /** Editable parked vehicles, including named pack variants, according to the same face ownership as Save. */
  countCars(ids: string[], objectSorts: string[]) {
    const data = this.host.data();
    if (!data) return 0;
    const removed = takenAlong(this.wanted({ids, objectSorts: new Set(objectSorts)}), this.belonging);
    let count = 0;
    for (const [tile, list] of Object.entries(data.objects)) {
      list.kinds.forEach((kind, i) => {
        if (kind === "car" && list.parents[i] < 0 && list.faces[i].length && !removed.has(`${tile}#${i}`)) count++;
      });
    }
    return count;
  }

  /** Current tree stock, independent of camera distance or loaded meshes. Count imported roots only once. */
  countTrees(ids: string[], objectSorts: string[]) {
    const data = this.host.data();
    if (!data) return 0;
    const sorts = new Set(objectSorts), removed = takenAlong(this.wanted({ids, objectSorts: sorts}), this.belonging);
    let count = this.host.trees().countTrees(removed, sorts);
    for (const [tile, list] of Object.entries(data.objects)) {
      for (let k = 0; k < list.kinds.length; k++) {
        if (list.kinds[k] === 'tree' && list.parents[k] < 0 && !removed.has(`${tile}#${k}`)) count++;
      }
    }
    return count;
  }

  /** All triangles of a listed object and what belongs to it; none for another (a TreeFX tree has none). */
  piecesOf(id: string, withChildren: boolean | "owned" = true): Piece[] {
    const at = id.lastIndexOf("#"), base = id.slice(0, at), number = Number(id.slice(at + 1));
    const list = this.host.data()?.objects?.[base];
    const listed = list?.faces[number];
    if (!listed) return [];
    const pieces = listed.map(([mesh, from, count]) => ({mesh, from, end: from + count}));
    if (withChildren) for (const child of this.belonging.get(id) ?? []) {
      // A linked wire moves with its pole, but has its own frame and selection tint.
      if (withChildren === "owned" && list.with?.[number]?.includes(child)) continue;
      pieces.push(...this.piecesOf(child, withChildren));
    }
    return pieces;
  }

  /** An object left out of, or back in the meshes loaded. */
  leaveOut(id: string, out: boolean) {
    for (const piece of this.piecesOf(id)) {
      const mesh = this.host.mesh(piece.mesh);
      if (mesh) this.leaveOutIn(mesh, piece, out);
    }
  }

  /** A piece of an object left out of, or back in its mesh. The first change of a mesh keeps a copy of its indices. */
  private leaveOutIn(mesh: THREE.Mesh, {from, end}: Piece, out: boolean) {
    const index = mesh.geometry.getIndex()!, array = index.array as Uint16Array;
    if (!mesh.userData.indices) {
      mesh.userData.indices = array.slice();
      this.host.take(array.byteLength);
    }
    if (out) array.fill(0, from * 3, end * 3);
    else array.set((mesh.userData.indices as Uint16Array).subarray(from * 3, end * 3), from * 3);
    index.needsUpdate = true;
    // (a ground's ray tree refit while these were out, as a height change's mesh does, holds no room for them: the mouse would go
    // through the road a Stitch's Undo brings back. Left out, a tree too large only costs a look)
    if (!out) mesh.geometry.boundsTree?.refit();
  }

  /** Members of a marked sort, including native tree placements. */
  idsOfSort(sort: string) {
    return idsOfSorts(this.host.data()!.objects, new Set([sort])).concat(this.treesOfModel(sort));
  }

  /** Apply the same selection to listed face ranges and the renderers' instance slots. */
  tintSelected(ids: Set<string>) {
    this.host.tintInstances(ids);
    const pieces: Piece[] = [];
    for (const id of ids) if (!id.startsWith(TREES) && !this.removedIds.has(id)) {
      for (const piece of this.piecesOf(id, "owned")) pieces.push(piece);
    }
    this.tint.set(pieces, this.host.mesh);
  }

  /** The corner frame of the object's visible parts, in their current pose. */
  frameOf(id: string) {
    const fit = new FrameFit(), bounds = this.shownObjectBounds(id, fit);
    return bounds && !bounds.isEmpty() ? fit.matrix(bounds) : null;
  }

  /** The TreeFX trees of a model shown now (Replace takes them). */
  treesOfModel(model: string) { return this.host.trees().idsOf(model); }

  /** Loaded object bounds, evaluated once when a selection rectangle is released. */
  *selectableBounds() {
    const data = this.host.data();
    if (!data) return;
    for (const [base, list] of Object.entries(data.objects)) {
      for (let k = 0; k < list.kinds.length; k++) {
        if (!list.faces[k]?.length) continue;
        const id = `${base}#${k}`, bounds = this.shownObjectBounds(id);
        if (bounds) yield {id, bounds};
      }
    }
    for (const id of this.host.trees().idsOf()) {
      const bounds = this.shownObjectBounds(id);
      if (bounds) yield {id, bounds};
    }
  }

  /** The room an object takes that is shown now, null when it is left out or not loaded. */
  shownObjectBounds(id: string, fit?: FrameFit) {
    if (this.removedIds.has(id)) return null;
    if (id.startsWith(TREES)) return this.host.trees().bounds(id, true, fit);
    return this.host.modelBounds(id.split("#")[0], fit) ?? this.shownBounds(this.piecesOf(id, "owned"), fit);
  }

  /** The room the pieces take that are loaded and not left out, or null. */
  shownBounds(pieces: Piece[], fit?: FrameFit) {
    const box = new THREE.Box3(), corner = new THREE.Vector3();
    for (const {mesh, from, end} of pieces) {
      const part = this.host.mesh(mesh);
      const now = part?.geometry.getIndex()!.array as Uint16Array | undefined;
      if (!part || !now) continue;
      const position = part.geometry.getAttribute("position"), seen = fit && new Set<number>();
      for (let k = from * 3; k < end * 3; k += 3) {
        if (now[k] === now[k + 1] || now[k] === now[k + 2] || now[k + 1] === now[k + 2]) continue;
        for (let c = k; c < k + 3; c++) {
          const index = now[c];
          if (seen?.has(index)) continue;
          seen?.add(index);
          corner.fromBufferAttribute(position, index);
          box.expandByPoint(corner);
          fit?.add(corner);
        }
      }
    }
    return box.isEmpty() ? null : box;
  }

  /** The room an object takes, over all its triangles that are loaded. */
  boundsOf(id: string) {
    if (id.startsWith(TREES)) return this.host.trees().bounds(id) ?? new THREE.Box3();
    const model = this.host.modelBounds(id.split("#")[0]);
    if (model) return model;
    const bounds = new THREE.Box3(), corner = new THREE.Vector3();
    for (const {mesh, from, end} of this.piecesOf(id)) {
      const part = this.host.mesh(mesh);
      if (!part) continue;
      const position = part.geometry.getAttribute("position");
      const indices = (part.userData.indices ?? part.geometry.getIndex()!.array) as Uint16Array;
      for (let k = from * 3; k < end * 3; k++) bounds.expandByPoint(corner.fromBufferAttribute(position, indices[k]));
    }
    return bounds;
  }
}
