import {expect, test} from "bun:test";
import * as THREE from "three";
import {TrackView} from "./view";
import {ghostOf, objectsOf, selectionOf} from "./view.fixture";
import {plainTextures} from "./trackTextures.fixture";
import {Navigation} from "./navigation";
import {GeometryPreview} from "./geometryPreview";
import type {LoadingDraw} from "./loadingDraw";
import {inlinePreparation} from "./meshPrepare.fixture";
import {KerbHighlight} from "./kerbHighlight";

test("opening limits arrival redraws until success or failure, and always shows the final frame", async () => {
  for (const fail of [false, true]) {
    let release!: () => void;
    const gate = new Promise<void>(r => { release = r; });
    const view = Object.create(TrackView.prototype) as {open: TrackView["open"]; redraw: LoadingDraw};
    Object.assign(view, {token: 0, loading: new AbortController(), clear: () => {}, onViewFailed: () => {}, onHover: () => {},
      selection: {unpick: () => {}}, onIndexed: () => {}, textures: {setLoaded: () => {}},
      load: async () => { await gate; if (fail) throw new Error("changed"); }});
    const opening = view.open("alpha", () => {});
    view.redraw.changed();
    expect(view.redraw.due(0, false)).toBe(true);
    view.redraw.changed();
    expect(view.redraw.due(16, false)).toBe(false);
    release();
    await opening;
    expect(view.redraw.due(17, false)).toBe(true);
    view.redraw.changed();
    expect(view.redraw.due(18, false)).toBe(true);
  }
});

/** Use real scene modules for loading integration; only the WebGL renderer stays outside these tests. */
function sceneModules(view: TrackView) {
  const state = view as unknown as {camera: THREE.PerspectiveCamera; scene: THREE.Scene; byNumber: Map<number, THREE.Mesh>};
  Object.assign(view, {
    meshPreparer: inlinePreparation,
    navigation: new Navigation(state.camera, () => undefined, () => {}),
    geometryPreview: new GeometryPreview(i => state.byNumber.get(i), () => {}),
    kerbHighlight: new KerbHighlight(state.scene, () => {}),
  });
}

const info = (i: number, vertices: number, copy = false) => ({i, vertices, indices: vertices, copy, name: `nocol_props_${i}`,
  material: 0, lod_in: 0, lod_out: 10000, center: copy ? [1000, 0, 0] : [0, 0, 0], radius: 1, base: null, first_face: null});
const bytes = (vertices: number) => {
  const b = new ArrayBuffer(vertices * 44 + 4 + vertices * 2), data = new DataView(b);
  data.setUint32(vertices * 44, vertices, true);
  for (let k = 0; k < vertices; k++) data.setUint16(vertices * 44 + 4 + k * 2, k, true);
  return b;
};

test("obsolete model mesh descriptors never start a download or a retry", async () => {
  const before = globalThis.fetch, errors: string[] = [], urls: string[] = [];
  let indexes = 0;
  globalThis.fetch = (async input => {
    const url = String(input); urls.push(url);
    if (url.endsWith("/index")) {
      indexes++;
      return Response.json({revision: "source", draft: indexes, models: [], objects: {},
        meshes: indexes === 1 ? [{...info(0, 3), model: {instance: "old", asset: "tree"}}] : []});
    }
    return Response.json({error: "The models changed"}, {status: 409});
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype) as {reloadModels: () => Promise<number | null>};
  Object.assign(view, {token: 1, modelTransformVersion: 0, loading: new AbortController(), trackName: "alpha", usedBytes: 0,
    settings: {memoryGb: 1}, meshes: [], objects: objectsOf(view), selection: selectionOf(view), ghost: ghostOf(view),
    modelDraw: {sync: async () => {}}, detachModelMeshes: () => {},
    onViewFailed: (message: string | null) => { if (message) errors.push(message); }});
  try {
    expect(await view.reloadModels()).toBe(0);
    expect(indexes).toBe(1);
    expect(urls.filter(url => url.includes("/mesh/"))).toEqual([]);
    expect(errors).toEqual([]);
  } finally { globalThis.fetch = before; }
});

async function loadParts(meshes: ReturnType<typeof info>[], materials: {name: string; shader: string}[] = [], spectator: boolean | "kunos" = false,
                         objects: Record<string, unknown> = {}) {
  const before = globalThis.fetch, requests: string[] = [], attached: ReturnType<typeof info>[] = [];
  globalThis.fetch = (async input => {
    const url = String(input); requests.push(url);
    if (url.endsWith("/index")) return Response.json({revision: "source", mesh_batch: 16,
      meshes, objects, materials, textures: [], route: [], start: null});
    const ids = /\/mesh(?:es)?\/([0-9,]+)/.exec(url);
    return new Response(new Blob(ids![1].split(",").map(i => bytes(meshes[Number(i)].vertices))));
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype);
  Object.assign(view, {spectator, token: 1, trackName: "alpha", loading: new AbortController(), camera: new THREE.PerspectiveCamera(), scene: new THREE.Scene(),
    renderer: {domElement: {focus() {}}}, applyLight() {}, settings: {memoryGb: 8}, usedBytes: 0,
    heightsVersion: 0, byNumber: new Map(), objects: objectsOf(view), textures: plainTextures(), onIndexed() {},
    addMesh(_name: string, _data: unknown, part: ReturnType<typeof info>, geometry: {buffer: ArrayBuffer}) {
      expect(new Uint8Array(geometry.buffer)).toEqual(new Uint8Array(bytes(part.vertices)));
      attached.push(part);
    }});
  sceneModules(view);
  const statuses: string[] = [];
  try {
    await view.load("alpha", 1, view.loading.signal, (s: string) => statuses.push(s));
    return {attached: attached.sort((a, b) => a.i - b.i), status: statuses.at(-1), requests};
  } finally { globalThis.fetch = before; }
}

test("opening a track batches nearby source parts and attaches every complete buffer before reporting ready", async () => {
  const meshes = Array.from({length: 48}, (_, i) => info(i, 3 * (1 + i % 4)));
  const {attached, status, requests} = await loadParts(meshes);
  expect(attached.map(m => m.i)).toEqual(meshes.map(m => m.i));
  expect(status).toBe("48 parts loaded");
  expect(requests.length).toBeLessThan(20);
});

test("the Kunos overview keeps a single terrain and road layer beyond the last LOD, retaining prop ranges", async () => {
  const materials = [{name: "base", shader: "ksMultilayer_fresnel_nm"}, {name: "road2", shader: "ksPerPixelMultiMap_NMDetail"},
    {name: "road_signs", shader: "ksPerPixelReflection"}];
  const meshes = materials.flatMap((_, material) => [
    {...info(material * 2, 3), material, name: "EnvHI_044", lod_out: 650},
    {...info(material * 2 + 1, 3), material, name: "EnvLOW_044_nosh16", lod_in: 630, lod_out: 2000},
  ]);
  const {attached, status} = await loadParts(meshes, materials, "kunos");
  expect(attached.map(m => [m.i, m.lod_in, m.lod_out])).toEqual([[0, 0, 0], [2, 0, 0], [4, 0, 650], [5, 630, 2000]]);
  expect(status).toBe("4 parts loaded");
  expect((await loadParts(meshes, materials, true)).attached).toEqual(meshes);
});

test("an imported Kunos layout keeps its ground at any distance and its objects' LODs", async () => {
  // (Barcelona: the asphalt ends at 30 m and its far copy at 200 m, so a view from above showed the sky through the track)
  const meshes = [
    {...info(0, 3), name: "Object75870_SUB9", material: 0, lod_out: 30},
    {...info(1, 3), name: "Object75870_SUB9_LOD", material: 0, lod_in: 28, lod_out: 200},
    {...info(2, 3), name: "backdrop", material: 1, lod_in: 500, lod_out: 5000},
    {...info(3, 3), name: "GSTAND_BASE_LODA_004", material: 2, lod_out: 120},
  ];
  const kunos = {kinds: ["kunos_ground", "kunos_ground", "kunos_ground", "kunos"], at: [[0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]],
    parents: [-1, -1, -1, -1], faces: [[[0, 0, 1]], [[1, 0, 1]], [[2, 0, 1]], [[3, 0, 1]]]};
  const {attached} = await loadParts(meshes, [], false, {kunos});
  expect(attached.map(m => [m.i, m.lod_in, m.lod_out])).toEqual([[0, 0, 0], [2, 500, 0], [3, 0, 120]]);
});

test("the distant rock faces stay over their terrain shadows without extending the denser rock models", async () => {
  const meshes = [
    {...info(0, 3), name: "ROCKS_HI_75", lod_out: 150},
    {...info(1, 3), name: "ROCKS_MID_75", lod_in: 145, lod_out: 300},
    {...info(2, 3), name: "ROCKS_LOW_75", lod_in: 295, lod_out: 2000},
  ];
  const {attached} = await loadParts(meshes, [{name: "rocks_big", shader: "ksPerPixelMultiMap_NMDetail"}], "kunos");
  expect(attached.map(m => [m.lod_in, m.lod_out])).toEqual([[0, 150], [145, 300], [295, 0]]);
});

test("a held library GLB lets the camera and first road appear while loading remains pending", async () => {
  let release!: () => void;
  const gate = new Promise<void>(r => { release = r; });
  const original = globalThis.fetch;
  const requests: string[] = [];
  globalThis.fetch = (async input => {
    requests.push(String(input));
    if (!String(input).endsWith("/index")) return new Response(bytes(3));
    return Response.json({revision: "source", copy_revision: "saved", meshes: [info(0, 3), info(1, 3, true)],
      objects: {}, materials: [], textures: [], route: [], start: null, models: [{id: "plant", asset: "deferred"}]});
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype);
  let attached = false, indexed = false, done = false, copies = 0, syncs = 0;
  const statuses: string[] = [];
  Object.assign(view, {token: 1, trackName: "alpha", loading: new AbortController(), camera: new THREE.PerspectiveCamera(), scene: new THREE.Scene(),
    renderer: {domElement: {focus() {}}}, applyLight() {}, ensureModelLight() {}, modelDraw: {sync: () => { syncs++; return gate; }},
    applyCopies() { copies++; }, copyVersion: 0, modelTransformVersion: 0, onViewFailed() {},
    settings: {memoryGb: 8}, usedBytes: 0, heightsVersion: 0, meshes: [], grounds: [], byNumber: new Map(),
    objects: objectsOf(view), textures: plainTextures(), onIndexed() { indexed = true; }, addMesh() { attached = true; }});
  sceneModules(view);
  try {
    const loading = view.load("alpha", 1, view.loading.signal, (s: string) => statuses.push(s)).then(() => { done = true; });
    await view.whenFirstPart(AbortSignal.timeout(1500), "alpha");
    expect(indexed).toBe(true);
    expect(attached).toBe(true);
    expect(done).toBe(false);
    expect(statuses.at(-1)).not.toMatch(/^\d+ parts loaded$/);
    release(); await loading;
    expect(requests.filter(url => url.endsWith("/index"))).toHaveLength(1);
    expect(requests[1]).toContain("mesh/0");
    expect(copies).toBe(1); expect(syncs).toBe(1);
    expect(statuses.at(-1)).toMatch(/^\d+ parts loaded$/);
  } finally { release(); globalThis.fetch = original; }
});

test("first terrain can be awaited before open, after attachment, on another track, or until abort", async () => {
  const view = Object.create(TrackView.prototype), initial = new AbortController();
  const first = view.whenFirstPart(initial.signal, "alpha");
  view.trackName = "alpha"; view.markFirstPart();
  await first;
  await view.whenFirstPart(initial.signal, "alpha");
  const abort = new AbortController();
  let another = false;
  const later = view.whenFirstPart(abort.signal, "beta").then(() => { another = true; });
  await Promise.resolve();
  expect(another).toBe(false);
  abort.abort(); await later;
});

test("parts are ready only after the loaded ground's selection index is prepared; late preparation cannot change another track", async () => {
  let release!: () => void, arrived!: () => void;
  const gate = new Promise<void>(r => { release = r; }), preparing = new Promise<void>(r => { arrived = r; });
  const before = globalThis.fetch;
  const statuses: string[] = [];
  const progress: (number | null | undefined)[] = [];
  let phase!: () => void;
  const phaseReady = new Promise<void>(r => { phase = r; });
  globalThis.fetch = (async input => {
    const url = String(input);
    if (url.endsWith("/index")) return Response.json({revision: "source", meshes: [{...info(0, 3), name: "1ROAD_ground_0_0"}],
      surface_tiles: ["0_0"], objects: {}, materials: [], textures: [], route: [], start: null});
    if (url.includes("/surface/prepare?")) { arrived(); await gate; return Response.json({prepared: 1}); }
    return new Response(bytes(3));
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype) as {load: (name: string, token: number, signal: AbortSignal, say: (s: string) => void) => Promise<void>; token: number};
  Object.assign(view, {token: 1, loading: new AbortController(), trackName: "alpha", camera: new THREE.PerspectiveCamera(), scene: new THREE.Scene(), applyLight: () => {},
    renderer: {domElement: {focus: () => {}}}, settings: {memoryGb: 8}, usedBytes: 0, heightsVersion: 0, copyVersion: 0, meshes: [], grounds: [],
    byNumber: new Map(), objects: objectsOf(view), selection: selectionOf(view), ghost: ghostOf(view), textures: plainTextures(),
    materialAreas: new Map(), onIndexed: () => {},
    nightGlow: {bind: () => {}}, onViewFailed: () => {}});
  sceneModules(view as unknown as TrackView);
  try {
    const pending = view.load("alpha", 1, new AbortController().signal, (s: string, value?: number | null) => { statuses.push(s); progress.push(value); if (s.includes("Preparing selection")) phase(); });
    await Promise.race([preparing, pending.then(() => { throw new Error("parts reported ready without preparing selection"); })]);
    await phaseReady;
    expect(statuses.some(s => /^\d+ parts loaded$/.test(s))).toBe(false);
    expect(statuses.at(-1)).toContain("Preparing selection");
    expect(progress.at(-1)).toBeNumber();
    expect(progress.at(-1)).toBeGreaterThan(0);
    expect(progress.at(-1)).toBeLessThan(1);
    view.token = 2;
    const count = statuses.length;
    release(); await pending;
    expect(statuses).toHaveLength(count);
  } finally { release(); globalThis.fetch = before; }
});

test("ground loaded while a tile's selection is being prepared goes in the next request together", async () => {
  let release!: () => void, arrived!: () => void;
  const gate = new Promise<void>(r => { release = r; }), first = new Promise<void>(r => { arrived = r; });
  const before = globalThis.fetch, prepares: string[] = [];
  let meshesFetched = 0, allFetched!: () => void;
  const fetchedAll = new Promise<void>(r => { allFetched = r; });
  globalThis.fetch = (async input => {
    const url = String(input);
    if (url.endsWith("/index")) return Response.json({revision: "source", meshes: [0, 1, 2].map(k => ({...info(k, 3), name: `1ROAD_ground_${k}_0`})),
      surface_tiles: ["0_0", "1_0", "2_0"], objects: {}, materials: [], textures: [], route: [], start: null});
    if (url.includes("/surface/prepare?")) {
      prepares.push(url);
      if (prepares.length === 1) { arrived(); await gate; }
      return Response.json({prepared: 1});
    }
    if (++meshesFetched === 3) allFetched();
    return new Response(bytes(3));
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype) as {load: (name: string, token: number, signal: AbortSignal, say: (s: string) => void) => Promise<void>; token: number};
  Object.assign(view, {token: 1, loading: new AbortController(), trackName: "alpha", camera: new THREE.PerspectiveCamera(), scene: new THREE.Scene(), applyLight: () => {},
    renderer: {domElement: {focus: () => {}}}, settings: {memoryGb: 8}, usedBytes: 0, heightsVersion: 0, copyVersion: 0, meshes: [], grounds: [],
    byNumber: new Map(), objects: objectsOf(view), selection: selectionOf(view), ghost: ghostOf(view), textures: plainTextures(),
    materialAreas: new Map(), onIndexed: () => {},
    nightGlow: {bind: () => {}}, onViewFailed: () => {}});
  sceneModules(view as unknown as TrackView);
  try {
    const pending = view.load("alpha", 1, new AbortController().signal, () => {});
    await first; await fetchedAll;
    release(); await pending;
    const meshes = prepares.map(url => new URL(url, "http://x").searchParams.getAll("mesh").map(Number).sort());
    expect(meshes).toHaveLength(2);         // (one tile first; the two loaded meanwhile in one request after it)
    expect(meshes[1]).toHaveLength(2);
    expect(meshes.flat().sort()).toEqual([0, 1, 2]);
  } finally { release(); globalThis.fetch = before; }
});

for (const undo of [false, true]) test(`copy ${undo ? "undo" : "growth"} during initial loading cannot re-add obsolete queued geometry`, async () => {
  const original = Array.from({length: 6}, (_, k) => info(k, 3));
  const data = (changed: boolean) => ({revision: "source", draft: changed ? 2 : 1, copy_revision: changed ? "b" : "a",
    meshes: [...original, ...(changed && undo ? [] : [info(6, changed ? 6 : 3, true)])],
    objects: {}, materials: [], textures: [], route: [], start: null});
  let release!: () => void, ready!: () => void, indexes = 0, originals = 0;
  const gate = new Promise<void>(r => { release = r; }), started = new Promise<void>(r => { ready = r; });
  const fetchBefore = globalThis.fetch;
  globalThis.fetch = (async input => {
    const url = String(input);
    if (url.endsWith("/index")) return Response.json(data(indexes++ > 0));
    if (url.endsWith("/copies")) return Response.json(data(true));
    const n = Number(/\/mesh\/(\d+)/.exec(url)![1]);
    if (n < 6) { if (++originals === 6) ready(); await gate; }
    if (n === 6 && undo && !url.includes("c=a")) return Response.json({error: "No mesh"}, {status: 404});
    return new Response(bytes(n === 6 && !url.includes("c=a") ? 6 : 3));
  }) as typeof fetch;
  const view = Object.create(TrackView.prototype) as {
    load: (name: string, token: number, signal: AbortSignal, say: (s: string) => void) => Promise<void>;
    syncCopies: () => Promise<void>; draft: number; meshes: THREE.Mesh[]; loading: AbortController;
  };
  Object.assign(view, {token: 1, loading: new AbortController(), trackName: "alpha", camera: new THREE.PerspectiveCamera(), scene: new THREE.Scene(), applyLight: () => {},
    renderer: {domElement: {focus: () => {}}}, settings: {memoryGb: 8}, usedBytes: 0, heightsVersion: 0, copyVersion: 0, meshes: [], grounds: [],
    byNumber: new Map(), objects: objectsOf(view), selection: selectionOf(view), ghost: ghostOf(view), textures: plainTextures(),
    onIndexed: () => {},
    nightGlow: {bind: () => {}}, onViewFailed: (s: string | null) => { if (s) throw new Error(s); }});
  sceneModules(view as unknown as TrackView);
  try {
    const loading = view.load("alpha", 1, view.loading.signal, () => {});
    await started;
    view.draft = 2;
    await view.syncCopies();
    release();
    await loading;
    const copies = view.meshes.filter(m => m.userData.info.copy);
    expect(copies).toHaveLength(undo ? 0 : 1);
    if (!undo) expect(copies[0].userData.info.vertices).toBe(6);
  } finally {
    release(); globalThis.fetch = fetchBefore;
    for (const mesh of view.meshes) { mesh.geometry.dispose(); (mesh.material as THREE.Material).dispose(); }
  }
});
