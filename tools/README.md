# Tools

Before writing a probe, look here first: a question below has its tool in `tools/`, and each tool's `--help` has its commands. A new tool gets its
line here (`engine/tests/test_tools.py`).

| The question | The tool |
|---|---|
| Compare song Circuits with installed Kunos layouts | `circuit_reference.py --songs --json out/circuit/reference.json` reports medians per group and saves bend radii, angles, apex spacing, straights, height, bank, speed, braking and thirds of each lap. Omit `--songs` for Kunos alone. `--ac` overrides the configured installation. The comparison model in `circuitstats.py` accelerates at 5 m/s², brakes at 10 m/s² and corners at up to 12 m/s², capped at 260 km/h. A 60 km/h swing counts as a braking event. An approach from at least 200 to below 120 counts as a potential passing zone. |
| Build a music stage for AC | `song_track.py "<song folder>/track.json"` uses the recorded ride with its bank, loops and varying width. An audio file runs a fresh analysis with ffmpeg. Use `--ride-project` for the checkout containing `src/game/ride_loader.ts` with its Bun dependencies installed. The Content Manager zip goes to `out/music/tracks/`. |
| Preview visual rain/snow, native fog and wind on Heiligenblut in public CSP, with reversible launch and live reload | `weather_preview/run.py [--mode auto\|rain\|snow\|off]`, `weather_preview/update.py [--check]`; see `weather_preview/README.md` |
| Try Rust snow geometry in an owned running AC preview, with automatic Lua fallback | `weather_preview/snow_rust.py [--stop]`; switch with `weather_preview/run.py --mode snowrust\|snowlua` |
| Build/start the archived Rust rain-bead experiment in the owned AC preview (inactive: front-glass rain is the GPU simulation) | `weather_preview/rain_rust.py [--stop]` |
| Record glass depth/scene frames from the owned AC preview and decode them for review | `weather_preview/capture_motion.py`, `weather_preview/view_motion.py` |
| Bake the Space song sky’s planets, rings, moon and clouds | `blender -b -P planet_textures.py [-- --only <kind> ...]` writes `src/track/map2lap_planet_*.png`, `map2lap_moon.png` and `map2lap_clouds.png` |
| Export Circuit scenery from the project root | `blender -b tools/data/music/song-mars.blend -P tools/data/music/export_mars.py` writes `assets/music/mars.glb`. The same script accepts `song-ice.blend`, `song-glacier.blend` (cave, lamps and jet fan), `song-polar.blend` (Ice landmarks), `song-lava.blend`, `song-ejecta.blend` (lava tunnel shell and orbital fragments), `song-jungle.blend`, `song-rainforest.blend` (roadside forest and stilt village), `song-ocean.blend`, `song-alien.blend` (writes `mycelium.glb`), `song-canyon.blend`, `song-aquarium.blend` and `song-canopy.blend`. Mark meshes with `module`, preserve material names and pack the images. Canyon, glacier, aquarium and canopy pieces keep their shared assembly origin. Other modules export at their own origins. |
| Rebuild the Route barriers | `blender -b -P tools/data/music/build_barriers.py` creates the packed source. Export with `blender -b tools/data/music/song-barriers.blend -P tools/data/music/export_mars.py` to `assets/music/barriers.glb`. Only objects marked with `module` belong in the export. |
| Rebuild the Route runoff props | `blender -b -P tools/data/music/build_runoff.py` creates the packed source with linked barriers in the gallery. `runoff_ocean.py` supplies the marine models and their atlas. Export with `blender -b tools/data/music/song-runoff.blend -P tools/data/music/export_mars.py` to `assets/music/runoff.glb`. Keep the material properties `runoff` and `made` on body and glow meshes. |
| Rebuild the Space library | `blender -b -P tools/data/music/build_orbital.py` creates the packed source. Export with `blender -b tools/data/music/song-orbital.blend -P tools/data/music/export_mars.py` to `assets/music/orbital.glb`. Keep the gold faces at local Y = 0 and move the gallery groups by translation only. |
| Build the Ocean comparison Circuit | `measure.py ocean_test --install` builds directly to KN5 and prints the installed name for `rendering_preview.py start --track <name> --clock 21`. The camera stations in `test_tracks.json` are in metres. Song fixtures have no OBJ tiles and are excluded from bulk map comparisons. |
| Rebuild the Ocean passages | `blender -b -P tools/data/music/build_ocean.py` creates the packed source. Export with `blender -b tools/data/music/song-oceanpass.blend -P tools/data/music/export_mars.py`. The separate `song-ocean.blend` holds the reef, roadside fittings and animals. |
| Rebuild the Alien library | `blender -b -P tools/data/music/build_mycelium.py` regenerates the packed source with the jellyfish preview. Export edited modules with `blender -b tools/data/music/song-alien.blend -P tools/data/music/export_mars.py`. The shape keys stay in Blender. |
| Rebuild the Desert library | `blender -b -P tools/data/music/build_wasteland.py` regenerates the packed source. Export edits with `blender -b tools/data/music/song-wasteland.blend -P tools/data/music/export_mars.py`. Layout translations separate modules in Blender. Model vertices hold socket offsets for an 18 m bay. |
| Export the Circuit tunnels and turbines | `blender -b tools/data/music/song-vaults.blend -P tools/data/music/export_vaults.py` writes one `assets/music/vault_<world>.glb` per collection. The collection offset is the portal origin. Keep the `<world>.` prefix on material names and the `module` property on meshes. The desert collection contains its turbine alone. Desert uses the oil works from `song-wasteland.blend`. |
| Export the floating Circuit lights from the project root | `blender -b tools/data/music/song-lights.blend -P tools/data/music/export_lights.py` writes `lamp_wing.glb` and `lamp_twin.glb` in `assets/music/`. Both are standalone models. The generator leaves them out of the tracks. |
| Export the City frontages from the project root | `blender -b tools/data/music/song-shophouses.blend -P tools/data/music/export_shophouses.py` writes `assets/music/shophouses.glb` with one mesh per shop. Substitute `song-tenements.blend` for the second library, `tenements.glb`, and the amber street lamp in `sodium.glb`. Use `song-towers.blend` for the four high-rises in `towers.glb`. Each concrete core sets the curb origin. With `song-overpass.blend` the exporter writes three gateways and three roof bays at their first rib to `overpass.glb`. Use `song-overhead.blend` for two cable runs and two covered footbridges in `overhead.glb`, centred on the road below their midpoint. The preview street, cameras and lighting stay in Blender. |
| Pass/fail checks: unit tests and a short kn5 build | `check.py [--fast | <test file>]` |
| Does every installed Kunos layout import into an Editor track: time, size, objects, walls with an object or of their own, the start place | `kunos_import_check.py [<Kunos folder> ...] [--keep]` (a scratch AC folder under `out/`; the real one is only read) |
| Compare legacy parked cars, baked pack geometry and CSP-shared pack models at identical stalls | `parked_car_gallery.py [--copies 3] [--ac-root <AC folder>]` (three synthetic tracks, staged under `out/` by default). Recreate the shipped model variants with `prepare_parked_cars.py <directory-with-three-source-GLBs>`. |
| Compare roof forms, materials, building parts, equipment and residential/commercial/industrial classes in House without map downloads | `building_gallery.py [--ac-root <AC folder>]` (synthetic labelled Editor/AC gallery; default stages under `out/`) |
| Compare generated trees/bushes, regional palettes and all terrain/road surfaces (including pavements, verges and ballast) in Vegetation | `vegetation_gallery.py [--ac-root <AC folder>]` (labelled production TreeFX models and surface samples; default stages under `out/`) |
| Compare TreeFX default and dimmed crown shading and isolate individual lighting inputs | `rendering_gallery.py [--ac-root <AC folder>]` (labelled variants, grey cards and production ground swatches; default stages under `out/`) |
| Repeat an AC lighting comparison on Windows or Proton with fixed cameras, renderer screenshots and recoverable settings | `rendering_preview.py start\|capture\|stop\|restore\|status`; [workflow](rendering_preview.md), camera bridge `rendering_camera.lua`, optional DXBC reader `rendering_disassemble.c` |
| Measure an unattended offline race on the installed AI line, archive telemetry and restore settings | `ai_race.py start <track> [--opponents 18 --laps 3 --car bmw_m3_e30_dtm --strength 95 --aggression 50]`, or e.g. `--opponents 3 --strengths 95,90,85` for individual strengths. Add `--rollover-ai 5` to turn opponent 5 onto its roof once after green. `--caution 0.5,1,2,4` sets CSP AI caution per opponent (one value sets all). `--side`, `--pass`, `--per-car`, `--target`, `--apex` install `map2lap.dll` and change the AI's spacing (stock 3.0, 2.5, 0.2, 1.5, 200 m; see `native/acplugin/spacing.h`); without them the race is stock, also after a Play race (Play uses 2.2, –, 0.05, 1.3, 80). `--dll-probe` installs `map2lap.dll` and logs AI hook bytes and per-car `AIDriver` values to `logs/map2lap_probe.txt`, archived with the run. `status`, `stop`, `restore`, `report` (`out/ai-race/<session>/report.json`) |
| A mark or a recorded drive from AC: what did the car feel, on what, where, on which side of the line? | `mark.py [track]`, then `docs/ac-reports.md` |
| All the data about a spot at once: map picture, roads and tags, heights, plans, decks, walls, surface, vegetation | `spot.py <track> --route <m>` |
| What grows at a spot and why it looks so: climate zone, land cover, ground painted, the map's areas, trees and bushes by sprite, the tile's cap | `plants.py <track> --route <m>` |
| The part of a long track that holds a bug, built into AC to drive it, a test track's not to be taken for | `debug_stretch.py <track> <from m> <to m>` |
| Which collision meshes protrude into the car-height space over either lane? | The default report of `measure.py <track>` (`road_obstacles.py`), also with `--installed` |
| How much area under each exported tunnel vault lacks wheel support? | `measure.py <track> --roof-holes` (`roof_holes.py` samples the retained OBJ triangles) |
| Drives like grass: which physics (1ROAD, 1GRASS) lies under the line? | `measure.py <track> --surface --from <m> --to <m>` |
| Why is the ground at a spot road or grass: the map's roads there, each painting step | `ground_paint.py <track> <AC x> <AC z>` |
| Why does the ground lie at that height: elevation, grading, water, each plan's share, the decks | `heights.py <track> --from <m> --to <m> [--plans] [--decks]` |
| Why does this one ground point lie at that height: each plan's height there, who gives way, the point without each plan | `heights.py <track> --at <AC x>,<AC z>` |
| How did a road's heights come about: elevation, its pins, each step of the planner | `heights.py <track> --from <m> --to <m> --road <name or id> --steps` |
| What does the spot look like: carriageways, names, drawn asphalt, the plans' widths (look first) | `map_spot.py <track> --route <m>`, then Read the PNG |
| Which surface is that bump: deck, junction pad or ground? At the lanes you ask for? | `measure.py <track> --profile --from <m> --to <m> [--across -8,-4,0,4,8]` |
| Which bridge and tunnel ends would the Auto-Stitch build option stitch on an installed track, and why is one skipped? | `auto_stitch.py <track> <its retained build folder> <report.json>` |
| Which bridge part is here: does it tilt or lie level and why, what meets at its ends, is a pad paved there and why? | `heights.py <track> --from <m> --to <m> --decks` |
| A spot's G, steps, ground over a deck, against the reference | `measure.py <track> [--from <m> --to <m>]` |
| Rebuild and compare all test routes | `measure.py --all --long --build`. Use `--install` to drive them in AC. Add `--reference` only to replace the stored comparison values. |
| Holes in the ground, in the whole built area | `measure.py <track> --holes`, `check_drive.py` |
| Why does a wall between two roads stand there or not: each test per segment; does ground stand in front of its cut line? | `heights.py <track> --from <m> --to <m> --walls`, `measure.py <track> --walls` |
| A road beside the route: its profile, the ground across it, what it lies on | `heights.py <track> --from <m> --to <m> --road <name or id>` |
| Does the land away from the roads lie where the elevation and the map say: hillsides gone, water on land, water walls, a map area that is no water? | `surroundings.py <track>`, then Read the PNG |
| A tunnel portal's heights | `portal.py <track> <AC x> <AC z>` |
| Does a retained build have tunnel-portal holes, exposed or proud tubes, blocked mouths, bad internal joins, upper-road conflicts or dropped markings? | `measure_tunnels.py <track> [--json <file>]` (reads `out/tracks/<track>`; reports AC and map coordinates) |
| Rebuild the route or area recorded in a Track Debug session | `from_debug.py <session folder>`. [Inputs used for reproduction](../docs/ac-reports.md#finding-the-cause) |
| A stretch built again fast, with its profile | `stretch.py` |
| Did a change leave the tracks as they were, and if not, what moved and where (AC x, z, route metre)? | `compare_parts.py` (all a build leaves up to the OBJ), `compare_kn5.py` (kn5) |
| Why is a build slow: which step, what are the workers doing? | `watch_build.py`, then start the build |
| Why did this build differ from another: which worker built a tile after which, each cell's plan, each fault? | `build_trace.py <track> [--tile x,y]` |
| Which build switches do the test tracks get, so a build compares with the same code key? | `testbuild.py` (used by `measure.py` and `compare_parts.py`) |
| Refresh the worldwide OSM sidewalk tags for offline builds | `data/build_sidewalk_tags.py <TSV export folder> <planet date>` (the QLever queries are in the tool) |
| Refresh the worldwide OpenStreetMap four-seat gondola snapshot for offline builds | `data/build_cableways.py --query`, then `data/build_cableways.py <export.json>` |
| Refresh the worldwide OpenStreetMap tyre-barrier snapshot that ships with the builder | `data/build_tyre_barriers.py --query`, then `data/build_tyre_barriers.py <export.json>` |
| Does the same code build the same, round after round (minutes a round: before a merge or a release)? | `stability.py` |
| Which code does a build really run (before deleting code)? | `coverage.py` |
| What did a build make: shapes per tile, a kn5's materials | `inspect_tiles.py`, `read_kn5.py` |
| What does a track take of the Editor's memory limit: meshes by kind, textures, how far each limit reaches | `editor_memory.py <track>` |
| Can ground render regions retain every material at soft junctions and with filtering, and what textures/draws do they need? | `ground_regions.py [--size 2048] [--materials 12] [--gpu] [--hardware]` (CPU and WebGL prototypes; actual backend reported, no AC/FPS verdict) |
| A native crash (an access violation without a stack) | `crash.py` |
| Build the Rust module, read a DLL's imports | `build_native.py`, `pe_imports.py` |
| Build the Editor's portable Rust geometry kernel for browser workers | `build_editor_geometry.py` |
| Build the shipped CSP weather helper for Windows and Linux/Proton | `build_weather_worker.py` |
| Build the shipped Shuffle audio player for Windows and Linux/Proton | `build_music_worker.py` |
| Build the shipped native AC timing DLL and its hash receipt | `build_acplugin.py` |
| Install or remove the native AC timing DLL with the game closed | `ac_plugin.py install\|remove [--ac <AC folder>]` |
| Make a release, test its update | `make_release.py`, `test_update.py` |
| Publish an installed track as a Map2Lap track (My tracks → Map2Lap): pack it, check it, upload after a yes | `publish_track.py <track> --id <id> [--title T --version N --description D] [--upload]` |
| The CC0 textures a clone lacks | `get_textures.py` |
| The Editor's shipped library (`assets/library`, packed by `make_release.py`): every shown CC0 object of `library/` simplified, textures as they are | `build_library.py [--level 25]` |
| Painted ground materials for `library/`: every look the build draws (land covers, roads, verge, streams, rock faces) and snow/rock/scree/grass mixtures, in the build's colours, with normal and roughness maps | `painted_ground.py --out <folder> [--import] [--only <names>]` |
| Build the bundled FBX/OBJ import converter for Windows and Linux | `build_modelconvert.py` |
