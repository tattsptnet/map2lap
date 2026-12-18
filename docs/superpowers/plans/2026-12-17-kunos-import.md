# Kunos Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An Import button in the Editor's Kunos tab turns one stock Kunos layout into a new track under Built that the
existing Editor moves, deletes, inserts into, saves and plays.

**Architecture:** A server-side import merges the layout's KN5 files into one world-frame `<name>.kn5`
(`track/kunosmerge.py`), derives `data/map2lap_objects.json` from its meshes (`track/kunosobjects.py`) and stages a
complete track folder (`app/kunosimport.py`). Everything after the import is the existing Editor. Texture and material
swapping on Kunos objects is a second plan.

**Tech Stack:** Python 3.14 (`src/`), numpy, React/TypeScript (`ui/`), unittest in `engine/tests/`.

**Spec:** `docs/superpowers/specs/2026-12-17-kunos-import-design.md`

## Global Constraints

- No new editor: Editor changes are limited to the Import button, and hiding map-data tools for imported tracks.
- The Kunos folder and CSP's `extension/config/tracks` are only read.
- Only folder/layout pairs in `kunostracks.LAYOUTS`.
- Node names stay unchanged (`AC_*`, physics prefixes, every mesh name).
- At most 65,535 vertices per mesh (meshes are not merged, so this holds by construction).
- Imported tracks are never hostable and never offered a Rebuild.
- Tests: `.venv/bin/python tools/check.py <test file>`; only the change's own test file,
  no full suites.
- UI: edit `ui/`, build `src/web`, commit both ([ui/AGENTS.md](../../../ui/AGENTS.md)).

## Review Focus

- A layout whose files repeat a texture name with different bytes (two `grass.dds`): both must survive, renamed.
- A mesh under a nested, non-identity frame (the `models_*.ini` POSITION/ROTATION or an FBX parent): it must appear
  where AC shows it, in the Editor and in the written KN5.
- `AC_POBJECT_*` / `AC_CREW_*` parents with children: kept as subtrees with their world matrix, never listed as objects.
- A wall overlapping no visible object: stays track geometry (the track must drive as before).
- Import while AC runs, or with too little disk: refused with a plain message, nothing half-written in `content/tracks`.

---

### Task 1: Merge a layout's KN5 files into one world-frame KN5

**Files:**
- Create: `src/track/kunosmerge.py`
- Test: `engine/tests/test_kunosmerge.py`

**Interfaces:**
- Produces: `merge(models: list[tuple[str, np.ndarray | None]], out: str) -> list[dict]` — `models`: source KN5 paths
  in manifest order with their outer placement (`kunosview._placement(position, rotation)`, None for identity).
  Writes `out` (KN5 version 6). Returns, per mesh of the written file in scan order,
  `{"name", "lo": [x, y, z], "hi": [x, y, z], "ac": bool}` (world AABB; `ac` = inside an `AC_*` subtree).

- [ ] **Step 1: Write the failing tests** (build fixtures with `kn5.write` and `kn5.Node` as `test_trackview.py` does)

```python
def test_bakes_nested_frames_into_world_vertices(self):
    # file A: root -> dummy "fbx" (translate 10,0,0) -> mesh "wall_a" with a vertex at (1,2,3); placement translate (0,0,5)
    boxes = kunosmerge.merge([(a, translate(0, 0, 5))], out)
    s = kn5.scan(out)
    self.assertEqual([m["name"] for m in s["meshes"]], ["wall_a"])
    v = vertices_of(out, "wall_a")
    np.testing.assert_allclose(v["pos"][0], [11, 2, 8], atol=1e-5)
    np.testing.assert_allclose(boxes[0]["lo"], [11, 2, 8], atol=1e-5)

def test_keeps_ac_subtrees_with_world_matrix(self):
    # "AC_POBJECT_1" (translate 3,0,0) under "fbx" (translate 10,0,0) with child mesh "cone"
    kunosmerge.merge([(a, None)], out)
    node = find(kn5.read(out)["root"], "AC_POBJECT_1")
    self.assertEqual(node.matrix[12:15], (13.0, 0.0, 0.0))
    self.assertEqual([c.name for c in node.children], ["cone"])
    self.assertTrue(boxes_by_name["cone"]["ac"])

def test_points_keep_world_matrix(self):         # AC_START_0 without children under a translated parent
    self.assertEqual(kn5.scan(out)["points"]["AC_START_0"][12:15], (10.0, 0.0, 0.0))

def test_clashing_texture_names_are_renamed(self):
    # A and B both carry "grass.dds" with different bytes; equal "sky.dds" bytes in both
    k = kn5.read(out)
    names = [t[0] for t in k["textures"]]
    self.assertEqual(names.count("sky.dds"), 1)
    self.assertIn("grass.dds", names); self.assertIn("grass~1.dds", names)
    # B's material now points at "grass~1.dds"; B's meshes point at B's materials (offset by len(A's materials))

def test_reads_ends_exactly(self):
    self.assertEqual(kn5.read(out)["end"], os.path.getsize(out))
```

- [ ] **Step 2: Run and see them fail**

Run: `.venv/bin/python tools/check.py test_kunosmerge`
Expected: FAIL (`No module named 'track.kunosmerge'`)

- [ ] **Step 3: Implement `merge` in `src/track/kunosmerge.py`**

Two passes, one source file in memory at a time: pass 1 `kn5.scan` every file to build the merged texture table
(equal name and bytes share one entry; a clash becomes `<stem>~<n><ext>`) and material table (materials appended per
file, texture references renamed); write the header with texture bytes copied from the sources. Pass 2 `kn5.read` each
file and write a root dummy (identity) whose children are: every mesh outside `AC_*` subtrees, its vertices'
`pos` transformed by the accumulated frame, `normal`/`tangent` by its 3×3 part, bounding sphere recomputed, material
index offset; every `AC_*` node with children, its matrix replaced by its world matrix, its subtree unchanged but for
material offsets; every childless dummy (point) with its world matrix. Row-vector convention as `kn5.scan`
(`local @ frame`). The root's child count is known only after pass 2: write the children to a temporary file and use
`kn5.write_streamed`-style appending, or count them in pass 1.

- [ ] **Step 4: Run the tests and see them pass** (same command, expect OK)

- [ ] **Step 5: Commit** `git add src/track/kunosmerge.py engine/tests/test_kunosmerge.py` — "Merge a Kunos layout's KN5 files into one world-frame KN5"

---

### Task 2: Object list from the merged meshes, walls with their objects

**Files:**
- Create: `src/track/kunosobjects.py`
- Modify: `src/track/objectlist.py` (add `"kunos"` to `LISTED` and the physics words to `TRACK` only if `well_formed`
  or the Editor reads them; check with the test)
- Test: `engine/tests/test_kunosobjects.py`

**Interfaces:**
- Consumes: Task 1's boxes and `kn5.scan(out)["meshes"]` (same order).
- Produces: `objects_of(meshes: list[dict], boxes: list[dict]) -> dict` — `{"kunos": entry}` with `entry` passing
  `objectlist.well_formed`: per object `kinds="kunos"`, `sorts=<material name>`, `at=<AABB centre>`, `parents=-1`,
  `faces=[[mesh, 0, indices // 3]]`, `details={"mesh": name}`; owned walls as `kinds="kunos_wall"` objects whose
  `parents` entry is the owner's number.

Rules (spec, Objects and collision):
- Object: renderable mesh, not `ac`, not a physics surface. Physics surface = name matches
  `^\d+(ROAD|KERB|GRASS|SAND|GRAVEL)` (Kunos digit prefix) or `^1?(ROAD|KERB|GRASS|SAND|GRAVEL)_`.
- Wall: name matches `^\d*WALL`. Listed as its own object (`kinds="kunos_wall"`, `parents=` the owner) when an owner is
  found, so `faces_left_out` and placement take it along through `parents`.
- Owner: the object whose AABB, expanded by 0.5 m (a wall stands beside or inside its fence/barrier, not exactly on it),
  overlaps the wall's expanded AABB with the largest intersection volume, ignoring objects whose AABB volume exceeds
  1000× the wall's (terrain and backdrops would win every wall). No overlap: the wall is not listed (track geometry).

- [ ] **Step 1: Write the failing tests**

```python
def test_visible_mesh_is_one_object(self):
    o = kunosobjects.objects_of([mesh("bushes_small031", 300, material=4)], [box("bushes_small031", (0,0,0), (5,2,5))])
    e = o["kunos"]
    self.assertEqual((e["kinds"], e["faces"], e["sorts"]), (["kunos"], [[[0, 0, 100]]], ["mat4"]))
    self.assertTrue(objectlist.well_formed(o))

def test_ac_nodes_and_surfaces_are_not_objects(self):   # "cone" ac=True, "01ROAD", "02KERB003", "1GRASS_x": no objects

def test_wall_goes_with_overlapping_object(self):
    # fence AABB (0,0,0)-(10,1,0.2), "05WALL010" (0,0,0.3)-(10,1.2,0.3), terrain (-500,..)-(500,..)
    e = o["kunos"]
    w = e["kinds"].index("kunos_wall")
    self.assertEqual(e["parents"][w], e["details"].index({"mesh": "fence"}))

def test_wall_without_neighbour_stays_track(self):   # no object near: "kunos_wall" absent
```

- [ ] **Step 2: Run, see them fail** — `tools/check.py test_kunosobjects`
- [ ] **Step 3: Implement `objects_of`** as specified above.
- [ ] **Step 4: Run, see them pass**
- [ ] **Step 5: Commit** — "List Kunos meshes as Editor objects with their walls"

---

### Task 3: Import a layout into a new track folder

**Files:**
- Create: `src/app/kunosimport.py`
- Test: `engine/tests/test_kunosimport.py`

**Interfaces:**
- Consumes: `kunostracks.entry(ac, folder, layout)`, `kunostracks.layout_models(folder_path, layout)`,
  `kunosview._placement`, Task 1 `merge`, Task 2 `objects_of`, `objectlist.write(kn5_path, objects)`,
  `mytracks.free_name(ac, name)`, `mytracks.save(root, info)`.
- Produces: `run(ac: str, folder: str, layout: str) -> dict` → `{"name", "title"}`; raises
  `kunosimport.Refused(message)`.

Behaviour:
- Refuse: not in `kunostracks.LAYOUTS` / not installed ("This Kunos layout is not installed."); AC running (the check
  `trackcopy.save` uses); free disk < `trackcopy.ROOM_FACTOR` × sum of the layout's KN5 sizes.
- Name: `mytracks.free_name(ac, f"{folder}_{layout}" if layout else folder)`; title `"<Kunos title> (Map2Lap)"`
  (Kunos title from `kunostracks.entry`).
- Stage in `content/tracks/.map2lap_new_<name>` (`trackcopy.TEMPORARY`), rename into place last; on any error remove
  the stage.
- Files: `<name>.kn5` (merge), `data/map2lap_objects.json`, the layout folder's `data/` and `ai/` (or the track root's
  for `layout == ""`), `map.png`, `ui/<layout>/` → `ui/`, `skins/` if present. CSP: when
  `<ac>/extension/config/tracks/<folder>.ini` exists, copy it to `extension/ext_config.ini` and copy every
  `<folder>__*.kn5` beside it into `extension/`.
- `data/map2lap.json`: `{"title", "kind": "circuit" when the layout has pits (ui_track.json "pitboxes" > 0) else
  "route", "kunos": {"folder", "layout", "models": [[file, mtime_ns, size], ...]}, "version", "track_version", "built"}`
  (current values from `src/app/version.py`).

- [ ] **Step 1: Write the failing tests** — a fake AC folder in a temp dir with `content/tracks/ks_fake/` holding two
  tiny KN5 (Task 1 fixtures), `models_club.ini`, `club/data/surfaces.ini`, `club/ai/fast_lane.ai` (bytes), `ui/club/ui_track.json`,
  and `extension/config/tracks/ks_fake.ini`; patch `kunostracks.LAYOUTS` to `{"ks_fake": ("club",)}`.

```python
def test_writes_an_editor_track(self):
    r = kunosimport.run(ac, "ks_fake", "club")
    d = Path(ac, "content/tracks", r["name"])
    self.assertEqual(r["name"], "ks_fake_club")
    for f in (f"{r['name']}.kn5", "data/map2lap_objects.json", "data/surfaces.ini", "ai/fast_lane.ai",
              "ui/ui_track.json", "extension/ext_config.ini"):
        self.assertTrue((d / f).is_file(), f)
    self.assertEqual(mytracks.load(d)["kunos"]["layout"], "club")
    self.assertIsNotNone(trackview.list_of(str(d / f"{r['name']}.kn5")))

def test_original_untouched(self):     # snapshot (path, mtime_ns, size) of ks_fake before == after
def test_second_import_gets_a_free_name(self):   # "ks_fake_club" then a different free name
def test_unknown_layout_refused(self):            # Refused, nothing in content/tracks
def test_failure_leaves_no_folder(self):          # merge patched to raise: no ks_fake_club, no .map2lap_new_*
```

- [ ] **Step 2: Run, see them fail** — `tools/check.py test_kunosimport`
- [ ] **Step 3: Implement `run`**
- [ ] **Step 4: Run, see them pass**
- [ ] **Step 5: Commit** — "Import a Kunos layout as a new Map2Lap track"

---

### Task 4: Listing and lobbies treat imports as edited, never outdated

**Files:**
- Modify: `src/app/mytracks.py:154-198` (`listing`)
- Test: `engine/tests/test_kunosimport.py` (add to it)

- [ ] **Step 1: Failing test** — after `run`, `mytracks.listing(ac)` has the track with `edited: True`,
  `outdated: False`, `current_copy: None`, no `KeyError` for missing `points`; `lobbyfresh.hostable(info, ui, now,
  current)` returns `"Saved in the Editor: only fresh builds can be hosted"`.
- [ ] **Step 2: Run, see it fail**
- [ ] **Step 3: Implement** — `edited = bool(recipe source) or bool(info.get("kunos"))`.
- [ ] **Step 4: Run, see it pass**
- [ ] **Step 5: Commit** — "List imported Kunos tracks as edited tracks"

---

### Task 5: Server route

**Files:**
- Modify: `src/server.py` (POST handler next to `SAVE_PATH`, ~line 1652)
- Test: `engine/tests/test_kunosimport.py` (server test as `test_trackview.py` starts `server` on a thread)

**Interfaces:**
- Produces: `POST /api/kunos/import` body `{"track": str, "layout": str}` → 200 `{"name", "title"}`;
  409 `{"error": message}` on `Refused`. Synchronous like Save; holds `trackcopy._making` so it never runs beside a Save.

- [ ] **Step 1: Failing test** — POST against the fake AC folder returns the name; an unknown layout returns 409.
- [ ] **Step 2: Run, see it fail**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run, see it pass**
- [ ] **Step 5: Commit** — "Serve the Kunos import"

---

### Task 6: Import button and opening the result; map-data tools hidden

**Files:**
- Modify: `ui/src/components/MyTracksPane.tsx` (Kunos rows), the Editor's Kunos read-only view header where the
  selected layout is shown, `ui/src/hooks/useTracks.ts` (refresh Built after import),
  `ui/src/editor/EditTools.tsx` / `ToolPanel` (hide the `road` group, tree spacing, parked-car density and Rebuild
  when the track's info has `kunos`)
- Modify: `src/app/trackview.py:index` — add `"kunos": True` when `track_info(root)` has `kunos`
- Test: `ui/e2e/editor.e2e.ts` (one workflow), unit test for the tool filter beside `toolDefs.test.ts`

Behaviour: the Kunos tab shows **Import** for the picked layout. Click: the shared loading status ("Importing …"),
POST `/api/kunos/import` with the request helper Save uses (no 30 s header timeout); success: switch the source to
Built and open the returned name; 409: the message in a toast; the button is disabled while running.

- [ ] **Step 1: Failing tests** — tool filter: with `kunos`, no tool of group `road` and no `ai` recalculation is
  offered; e2e: pick a Kunos layout (served by `ui/e2e/server.py` fixture), Import, the Editor opens the new name under
  Built.
- [ ] **Step 2: Run, see them fail** (commands in `ui/AGENTS.md`)
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run, see them pass; build `src/web`**
- [ ] **Step 5: Commit** `ui/` and `src/web` — "Import Kunos layouts from the Editor"

---

### Task 7: Probe every installed stock layout, then drive one

**Files:**
- Create: `tools/kunos_import_check.py` (entry in `tools/README.md`)

- [ ] **Step 1:** The probe imports every installed `LAYOUTS` pair into a temporary AC-like folder (`content/tracks`
  only; the real AC folder untouched), and reports per layout: seconds, KN5 bytes, objects, walls with an owner, walls
  left to the track, errors.
- [ ] **Step 2:** Run it on this machine; every layout imports without error. Fix causes in Tasks 1–3, with a test each.
- [ ] **Step 3:** Import Magione and Vallelunga Club for real, open them in the Editor, move and delete one object with
  a wall, Save, `measure.py`-free check in AC by the user: start, pits, timing, walls, CSP lights (Magione).
- [ ] **Step 4: Commit** — "Check the Kunos import on every installed layout"
