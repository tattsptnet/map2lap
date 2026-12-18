# How a build runs

Map2Lap runs BeamNG.Earth's server code (`engine/`, developed further here) without the game and writes the result with
its own kn5 writer: no Blender, no ksEditor.

```
server.py (generator page) ─► generator.py (its own process per build)
   Route or Circuit → corridor_tiles, Area bounds → area_tiles
   → blockworker._roads_tile per tile (build_tiles.py)
   → make_obj.py: terrain (ground.py, water.py, groundcover.py) and tile meshes (trees.py, rocks.py, propsmesh.py)
     → one part OBJ per tile (obj/parts/t_<tx>_<ty>.obj), materials in obj/track.mtl
   → gates.py (start/finish gantries), farview.py (distant view, kn5 only)
   → make_track_folder.py: surfaces.ini, ext_config.ini, map.png, ui
   → obj_to_kn5.py: part OBJs → .kn5 in the track folder
   → data/map2lap.json (settings for "Rebuild"), the AI line, tidy the cache (mapcache.py)
```

A command-line build keeps its work folder (`out/tracks/<name>`); `src\generator.py --help` lists the options.
Single steps run as modules from `src\`, e.g. `-m track.kn5 <file.kn5>`.

## Where things are

| What | Where |
|---|---|
| Circuits: routing on raceways, lap checks | `app/raceway.py`, `app/circuitlap.py` |
| Country rules (left-hand traffic, mph, markings, lamps) | `generator.road_rules` |
| Gondolas from the shipped OSM snapshot | `scenery/cableways.py`, `assets/cableways` |
| Toll stations | `engine/buildings/toll.py`, `engine/tollsource.py` |
| Benches, picnic tables, information boards | `engine/pois.py`, `scenery/seating.py`, `scenery/informationsigns.py` |
| Parked cars and stalls | `engine/parking.py`, `track/buildscenery.py`, `track/make_obj.py` |
| Build options (spacing, parked cars, ground quality, Auto-Stitch, AI line) | `app/buildoptions.py` |
| Auto-Stitch | `app/autostitch.py`, `app/trackstitch.py`, `kn5.without_faces`; check with `tools/auto_stitch.py` |
| HD ground | `track/groundquality.py` |
| Terrain lattice spacing | `engine/acgrid.py` |
| Overture release choice | recorded in `data/map2lap.json`, shown in the build log |

## Generator page, server and Editor

- The page is React/TypeScript in `ui/` ([ui/AGENTS.md](../ui/AGENTS.md)), built into the committed `src/web`.
- `server.py` serves it and dispatches `/api/`; Editor reads are in `server_editor.py`, library endpoints in
  `server_library.py`, road tools in `server_roadtools.py`.
- Editor loading, drafts, Save and tools: [editor.md](editor.md). Ground shader: [ac-rules.md](ac-rules.md#how-the-ground-is-built).
- My tracks: `app/mytracks.py` (Built), `app/musictrack.py` (Songs), `app/official.py` (Map2Lap tracks), `app/kunostracks.py`
  (Kunos). The page side: `ui/src/components/MyTracksPane.tsx`, `StatusCard.tsx`, `ui/src/hooks/useOfficial.ts`.

### Map2Lap tracks

Finished tracks the author published, installed from releases of `zabooz/map2lap-tracks`; the list comes from the site's
`GET /api/tracks` (design: [superpowers/specs/2026-12-07-official-tracks-design.md](superpowers/specs/2026-12-07-official-tracks-design.md)).

- `app/official.py`: `parse_catalog`, `listing`, `install` (download, check each part and zip path, unpack into a hidden
  folder, swap in). It never replaces a folder without that track's `official` mark.
- They are finished as published: no Editor (`trackview.kn5_path` treats them as not ours), no Rebuild.
- Publishing is a developer step: `tools/publish_track.py`.

## Parallel builds (`track/parallel.py`)

- Tiles, scenery, minimap and kn5 meshes run in a process pool: BeamNG.Earth's state (`blockworker._s`) is global, so every
  process builds it in its initializer. The pool is capped by cores (`parallel.SHARE`), free RAM and Windows' limit.
- Workers share their plans (`plancache.one_run`). Builds of the same code that differ: `tools/build_trace.py`,
  round after round: `tools/stability.py`.
- OBJ faces use relative (negative) indices so part files concatenate without renumbering.
- kn5: each process writes its mesh nodes as bytes, the main process writes header, textures and materials
  (`kn5.write_streamed`).
- Scenery runs only as many tiles as free RAM holds (`parallel.budgeted`) and retries with fewer on `MemoryError` or a
  killed worker. A tile takes its name only when complete.
- Windows locks a cache file briefly while another process replaces it: `parallel.retry_locked`.
- Processes are not recycled: with `max_tasks_per_child` the pool hung under Python 3.12 on Windows; 3.14 is untried.
- On Windows the processes run as `Map2Lap Worker.exe`, `Map2Lap Build.exe`, `Map2Lap Server.exe` (`app/named.py`).
- Editor work uses bounded pools too: `track/surfaceindex.py`, `app/trackdetail.prepare_views`, `app/tracknative.prepare`.

## Imports

`server.py` and `generator.py` find the packages in `src\` because Python puts a script's folder on its path; tools add
`src\` themselves; the Windows release's Python has it in `python314._pth`.

## Build switches

Environment switches are read on the Python side and enter the cache key. The page passes them per build.

| Switch | Effect |
|---|---|
| `BNE_AC_GRID_M=1` | 1 m terrain lattice instead of 2 m |
| `BNE_GROUND_QUALITY=hd` | finer baked ground colour; geometry and physics unchanged |
| `BNE_AUTO_STITCH=1` | Auto-Stitch after the converter |
| `BNE_PARKED_CARS=0` | stalls without cars |
| `BNE_TREE_SPACING_M` | thin generated trees after scenery (not restorable later) |
| `BNE_INFER_SIDEWALKS=0` | sidewalks only where mapped |
| `M2L_GENERATE_AI_LINE=0` | leave the AI line to the Editor |
| `BNE_COLD=<new value>`, `BNE_REVISIT=off` | bypass the revisit cache |

## Build caches and comparisons

- **Plan run:** `generator.build` sets `BNGE_PLAN_RUN`; the first process to plan a map cell writes it to
  `cache/plans/<name>`, the others read it, the folder goes after the build. **Set by hand, the same name after a code
  change gives the old plans.** The server drops a failed run's plans (`plancache.drop_runs`).
- **Revisit cache:** keyed by `revisit.code_key` (engine code, `engine/buildings/styles.json`, the native module,
  Python/numpy versions, `BNE_*` switches). A plan made while something failed marks its readers `revisit.fault`.
- Roads layers built while OSM tags could not be read (`osmtags.py`) stay out of the map data cache.
- **Cache ownership:** Settings' map-data limit and Clear own only the build cache; the Editor's folders
  (`app/mapcache.py`, `EDITOR`) are never evicted by it.
- `tools/measure.py` builds leave a trace in `out/trace/<track>` (`buildtrace.py`).
- To prove a refactoring changes nothing: `tools\compare_parts.py save before`, the change,
  `tools\measure.py --all --build`, `tools\compare_parts.py compare before`.
