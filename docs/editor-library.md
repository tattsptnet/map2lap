# Editor library and imports

Start with [editor.md](editor.md). Ground application: [editor-ground.md](editor-ground.md); native helper builds:
[rust.md](rust.md). Paths are relative to `src/` or `ui/src/editor/`.

## Ownership

| Data | Owner and lifetime |
|---|---|
| `library/materials`, `library/objects`, `library/groups` | the user's; out of Git, releases and updates |
| `assets/library` | shipped; replaced by updates, merged with the user's by `app/libraryfolders.py` |
| `library/<kind>/hidden.json` | hides shipped entries without removing files |
| `cache/materials`, `cache/models`, `cache/builtin-objects` | disposable preparations |
| Track paint/model bundles | frozen applied inputs, independent of later library changes |

## Where things are

| What | Where |
|---|---|
| Material packages (colour, normal, roughness) | `app/materiallibrary.py` |
| Model packages (canonical `original/model.glb`) | `app/objectlibrary.py` |
| Import of GLB/FBX/OBJ/ZIP, conversion, simplification | `app/modelimport.py`, `native/modelconvert` ([rust.md](rust.md#model-converter)) |
| GLB validation | `app/modeldata.py` |
| Track cost of a model | `modelmesh.track_cost` |
| Applying models to a track, snapshots | `app/trackmodels.py` → `data/map2lap_models` |
| Drawing and picking instances | `scene/modelDraw.ts` |
| Built-in objects | `assets/builtin-objects.json`, `app/builtinobjects.py`, `scenery/catalogue.py` |
| Parked cars, paints | `assets/parked-cars`, `scenery/parkedcars.py`, `app/parkedmodels.py` |
| TreeFX library trees | `app/modeltrees.py`, `assets/deciduous-trees` |
| House windows and doors (one CSP bank) | `app/housewindowbank.py` → `extension/map2lap_windows` |
| Traffic signs by country | `scenery/trafficsigns.py`, `assets/traffic-signs` |
| Town signs | `data/map2lap_settlements.json` |
| Object groups and the brush | `library/groups/<id>.json`, `tools/scatter.worker.ts` |

## How objects are stored in a track

| Card label | Shared | Per placement |
|---|---|---|
| **TreeFX** | a CSP tree model with LODs | a row in `extension/trees/trees.txt` |
| **CSP parked car** | one model per vehicle and paint in `extension/map2lap_cars/models.kn5` | a transform in `extension/map2lap_parked_cars.lua`, optional collision box in the main KN5 |
| **CSP window/door** | one mesh per shape in `extension/map2lap_windows/models.kn5` | a transform in `extension/map2lap_windows.lua` |
| **Track KN5** | materials and textures | the geometry in the main KN5, faces named in the object list |

## Rules and traps

- Packages are immutable and published atomically; an own package wins over a shipped one with the same id. A library
  import alone changes no track.
- Only the canonical GLB is kept, not the uploaded FBX/OBJ/ZIP.
- Unsupported content (animation, skinning, external resources, extra UV sets) is refused, not silently dropped.
- **Native export writes base colour only**, not GLB normal/roughness/metallic shading, though the browser shows them.
- Collision `none` writes `nocol_`, `mesh` adds invisible double-sided `1WALL_`. Pieces stay under 65,535 vertices;
  BLEND parts stay in smaller chunks because AC sorts a whole transparent mesh.
- MASK textures keep binary coverage at each mip so distant leaves do not dither away.
- Lamp glass carries `m2lLamp` and gets the generator's light rule (`scenery/lamps.py`).
- Frame rate and memory need a measurement in AC; the cost figure is a size budget only.
