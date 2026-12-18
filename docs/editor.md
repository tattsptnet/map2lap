# Editor

The Editor reads installed KN5 tracks and keeps edits as a draft until Save; it never rebuilds from map data.
Start here for data ownership, then read only the topic you need:

| Task | Reference |
|---|---|
| Selection, movement, copies, road tools, kerbs, trees, walls, AI line | [editor-tools.md](editor-tools.md) |
| Library, model/material import, Groups | [editor-library.md](editor-library.md) |
| Ground selection, paint layers, native export | [editor-ground.md](editor-ground.md) |
| Clock, seasons, weather, wind | [editor-weather.md](editor-weather.md) |
| UI rules and browser tests | [ui/AGENTS.md](../ui/AGENTS.md) |
| KN5 shaders, collision, coordinates | [ac-rules.md](ac-rules.md) |

## Source map

Browser side, relative to `ui/src/editor/`:

| Owner | Responsibility |
|---|---|
| `EditorScene.tsx`, `EditTools.tsx`, `types.ts` | scene lifetime, tool wiring, shared contracts |
| `tools/toolDefs.ts`, `tools/toolHost.ts`, `tools/useSelection.ts` | tool definitions and keys, input routing, selection |
| `scene/view.ts` | scene coordination, mesh loading queue |
| `scene/trackTextures.ts`, `scene/trackObjects.ts` | textures/materials; object ownership and visibility (`FIXED`) |
| `scene/selection.ts`, `scene/pointing.ts`, `scene/brush.ts`, `scene/ghost.ts`, `scene/mover.ts` | highlights, picking, strokes, pending copies, transform preview |
| `scene/navigation.ts`, `scene/roadMarkers.ts`, `scene/geometryPreview.ts` | camera, road pins, temporary deformation |
| `scene/regionsKernel.ts` | the Rust/WASM geometry kernel in browser workers ([rust.md](rust.md#browser-geometry-kernel)) |
| `library/`, `inspector/`, `state/` | assets/imports, properties, history/draft/Save |

Server side: `server.py` dispatches, `server_editor.py` holds the Editor read endpoints.

| What | Where |
|---|---|
| Scanning a KN5 without loading it, serving meshes/images by revision | `app/trackview.py` (`kn5_path`, `served`) |
| Draft storage, Undo/Redo | `app/draftstore.py` → `out/edits/<track>.sqlite3` |
| Retained pre-Save source | `app/tracksource.py` → `out/sources/<name>_<state>` |
| Save: stage, apply draft to source, validate, swap | `app/trackcopy.py` |
| Object details for the Inspector | `app/trackinspect.py` |
| Read-only views: Multiplayer, Kunos, songs | `app/raceview.py`, `app/kunosview.py`, `app/musictrack.py` |
| Kunos import as an editable track | `app/kunosimport.py`, `track/kunosobjects.py` |
| Memory a track needs | `tools/editor_memory.py` |

## Track data

| File | Meaning |
|---|---|
| `data/map2lap_objects.json` | object triangle ownership/parents, TreeFX section |
| `data/map2lap.json`, `edits` | recipe: source, applied operations, written KN5 |
| `data/map2lap_editor`, `data/map2lap_paints`, `data/map2lap_models` | portable build facts and applied asset inputs |
| `data/map2lap_music.json` | song track marker |

## Rules and traps

- **Save starts from the retained source and reapplies the draft**; it never edits the last output in place.
  Placement precedes height changes, so repeated Saves never add a deformation twice.
- Save, build and track deletion exclude each other (`trackcopy` and server locks); updates wait for Save.
- **An Edited track cannot be rebuilt in place** (server, `generator.build` and `finish_obj` enforce it).
- Published Map2Lap tracks are not opened at all: `trackview.kn5_path` treats them as not ours.
- Mesh/image requests carry the scan's revision; a changed or half-written file answers HTTP 409.
- Meshes stay loaded until the track changes; the memory limit stops further loading, the camera never evicts.
- A draft patch must match source and draft revision; after an unanswered request the browser resends the whole intended
  state, because the request may already be on disk.
- Kunos imports: visible ground on the physics is `kunos_ground`, never moved or deleted, because its physics stays.
  A layout imported before a rule change must be imported again.
- Old tracks without selection/object metadata need one rebuild.
- `map2lapLoading()` in the browser console reports active transfers.
