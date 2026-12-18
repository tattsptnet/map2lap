# Assetto Corsa rules

What AC requires of a track, where Map2Lap does it, and the traps found by testing. BeamNG.Earth's world is the base;
where AC differs (surfaces by mesh name, collision only through meshes, no terrain with holes, other shaders) we
deviate on purpose, with the reason in a comment at that place. Song tracks: [music.md](music.md).

## Object names decide the physics

| Prefix | Use | `surfaces.ini` |
|---|---|---|
| `1ROAD_` | terrain under asphalt/cobbles (`1ROAD_ground_…`), bridge and tunnel road (`1ROAD_deck_…`) | ROAD |
| `1GRAVEL_` | terrain with gravel/dust/rock, music Circuit sand | GRAVEL |
| `1GRASS_` | other terrain | GRASS |
| `1KERB_` | invisible pavement collision (`walkcol`), Editor racing kerbs, music kerbs | KERB |
| `1WALL_` | bridges, tunnels, retaining walls, invisible `bldcol`/`guardrailcol`/`fencecol`; double-sided | stays undefined |
| `nocol_` | everything only seen: markings, houses, rails, trees, water, distant view | – |

- AC takes the one surface whose `KEY` occurs anywhere in the upper-cased name, `WALL` included. A name with two keys gets
  none and loses wall collision: song tracks define `PIT`, so no `1WALL_` mesh there may contain `pit`.
- Prefix per terrain cell: `make_obj.collision_prefix`. Visible/collision pairs (`walk`/`walkcol`, `bld`/`bldcol`,
  `rail`/`railcol`) come from BeamNG.Earth's mod; the collision copy is invisible (kn5 `renderable = 0`).

## How the ground is built

| What | Where |
|---|---|
| Terrain mesh, levelled under roads, surfaces per sample | `blockworker._roads_tile`, `grading.Grader.apply`, `surface.classify`, `surface.paint_roads` |
| Ground OBJ per tile, collision prefixes | `src/scenery/ground.py`, `src/track/make_obj.py` |
| Road curves shared by grading, paint, decks, floors | `roads.levels._curve_part`, `earthfast.road_curve` |
| Terrain cut at bridges and tunnels, portal openings | `native/earthfast` `structurecut.rs`, `roadmesh.portal_outline` |
| Draped markings over steps and tubes | `earthfast.follow_tris`, `roadmesh.off_level`, `roadmesh.ends_at_row` |
| Walls between two roads | `scenery/wallcut.py` |
| Tile image, guard ring, world phase | `ground.phased`, `ground.GUARD_PX`, `textures.ring_indices` |
| Ground material (CSP `ksMultilayer_objsp_nm4`), its slots | `track/groundmaterial.py` (`classic`, `NM4_SLOTS`, `dual_layer`, `world_colour`) |
| HD detail layers | `track/groundquality.py` |
| DDS of tile images (BC7 on road tiles, BC1 elsewhere) | `obj_to_kn5.dds_texture`; the Editor draws BC7 in `ui/src/editor/scene/texture.ts` |
| Editor ground paint, weight masks | `app/tracknative.py`, `textures.bc7_weights`, `textures.browser_weights` |
| Guardrails, raceway barriers, tyre stacks | `propsmesh.rails`, `scenery/fences.py` |
| Shared tunnel bores | `engine/roads/sharedtube.py`, `roads.levels._twin_fronts`, `grading.tunnels.front_slope` |

Rules and traps:

- **Leave roads painted into the terrain** (`roads.ROADS_IN_GROUND`). As a separate mesh, asphalt gets walls, zigzags
  and holes at seams.
- **One cut, both sides:** where a structure cuts a terrain triangle, both faces sharing the edge use the same
  subdivision and heights, or KN5 rounding opens cracks. At a tile edge the worker cuts the neighbour's face as input
  but exports only its own.
- **Under a bridge, lay the ground on the slab's underside rather than removing it.** Removing it leaves holes and sky
  beside hillside slabs.
- **Nothing of the ground may stand in a tunnel opening**, and asphalt paint and marks end on the structure's end row.
- **The tile image repeats in AC:** without the guard ring each tile edge mixes in the opposite edge (a thin line across
  roads). Tracks built before the world-phase layout are rebuilt before painting.
- **Ground shader inputs belong in the kn5 material.** Binding embedded images through `[SHADER_REPLACEMENT]` failed in
  AC. Painted ground needs CSP.
- **Editor weight masks stay lossless** (RGBA8 in the Editor, BC7 on Save): BC3 quantizes colour and alpha separately
  and breaks the weights' sum.
- **Smoother than BeamNG.Earth** where AC's hard tyres need it (junction ends, abutments, deck joins). Each rule's reason
  is at its place.
- Check: `measure.py --holes`, `--roof-holes`, `--profile`, `--walls`, `portal.py`, `measure_tunnels.py`
  ([tool catalogue](../tools/README.md)).

## Coordinates

- BeamNG.Earth: a local ENU frame around the anchor (x east, y north, z up), anchor = middle of the route or area.
- Two kinds of height: elevation, grading and plans are geodetic; bridge/tunnel profiles and meshes use the frame's up,
  which drifts off the ellipsoid with distance. Compare only one kind (the frame's `geodetic_to_enu`, `engine/geodesy.py`). Mixing them once dug
  pits before portals far from the anchor.
- OBJ and kn5: Y up, `(x, z_enu, -y_enu)`. kn5 stores UV v negated (like ksEditor).

## AI line

| What | Where |
|---|---|
| Generating `ai/fast_lane.ai` on the finished collision road | `src/track/fastlane.py`, `aicorridor.py`, `airacing.py`, `aibends.py` |
| Editor corrections, Redraw, margins | `track/aicorrections.py`, `airedraw.py`, `aimargins.py` |
| Fingerprint for reuse, line state | `data/map2lap_ai.json`, `track/ailinestate.py` |
| Danger zones and speed hints → `data/ai_hints.ini` | `track/aihints.py`; the Editor side: [editor-tools.md](editor-tools.md#where-each-tool-lives) |
| Background jobs | `app/ailanejobs.py` |

- The line needs a continuous `1ROAD_`/`1GRAVEL_` strip on the driving level. A failure is logged with the route metre;
  the track stays drivable solo.
- AC brakes at the end of an open line as for a wall. On a Map2Lap Route, `map2lap.dll` lets the AI race through the
  finish ([ac-plugins.md](ac-plugins.md)).
- In side-by-side racing AC subtracts a danger hint's `LEFT`/`RIGHT` from the side widths at the steering target.

## Timing, grid and driving sessions

| What | Where |
|---|---|
| Start points, gates, sectors, Hotlap spawn | `src/track/obj_to_kn5.py`, `track/route_race.py` |
| Grid slots on the measured road | `track/startgrid.py` |
| Retired opponents | `src/track/retired_cars.lua` |
| Native race plugin | [ac-plugins.md](ac-plugins.md) |

- AC drives along **+Z** of the start point (`obj_to_kn5.empty`).
- Point-to-point routes get `AC_AB_START_L/R` and `AC_AB_FINISH_L/R` and `"run": "point-to-point"` in `ui_track.json`;
  circuits and areas keep the lap line `AC_TIME_0_L/R`. Sector lines are `AC_TIME_1/2_L/R`.
- Hotlap uses `SPAWN_SET=HOTLAP_START` with a flying start.
- Use `isRetired`, not `isInPit`: an opponent passing its grid slot at speed can report `isInPit`.
- `surfaces.ini` enables CSP extended physics (script access, no random spawn shift): **AC crashes loading these
  tracks without CSP** ([CSP extended physics](https://cup.acstuff.club/docs/csp/tracks/enabling-extended-physics)).

## Traps

- `WALL` stays undefined in `surfaces.ini`: defined, every wall turns into ground and you drive through it. Walls are
  double-sided because BeamNG winds them inconsistently.
- BeamNG/Torque winds triangles clockwise: flip them (`shape_parts`), or houses turn black.
- `.cdae`: read only the finest level of detail per object (two on top of each other flicker).
- Set material values yourself: ksEditor's defaults give white ground and black shadows.
- Scale textures down to the target resolution before sampling, and keep an empty margin per atlas image (else
  neighbours bleed in at small mips).
- Unknown BeamNG materials fall back to wall/concrete (`FALLBACK`); the build reports them: add them to `SURFACE`.
- AC has no vertex colours: building colours become textures (`make_obj.BLD_KINDS`, `bld_split`).
- Road sign lettering is flipped because the sign meshes' v runs the other way.
- Terrain shadows only at a low sun (`CAST_SHADOWS = TERRAIN` in `ext_config.ini`); all day it shadows itself in rings.
- Street lamps: each head's glass has its own material (`lamp_glass`), one `LIGHT_SERIES` lights all glass
  (`scenery/lamps.py`). CSP reads the geometry at load, so Editor moves need nothing more. No shadows of their own.
- Night windows: masks per look and level from `facades.window_glow`; each window takes its bay by chance
  (`looks.BAND_*`), otherwise whole columns light up.
- Realistic water: `[Material_Water] Materials = water, Type = LAKE` in `ext_config.ini`.

## TreeFX

- Generated trees and bushes are CSP TreeFX models (`scenery/treefx.py`); authored bushes are the GLBs in
  `assets/bushes`. Seasons swap atlases, not geometry.
- CSP caches TreeFX models and atlases by filename: runtime names carry species, season and a content hash
  (`trees_seasonal.txt` changes, `trees.txt` stays).
- Placements per runtime filename are capped; further groups get renamed copies. CSP 0.2.11 otherwise draws leaves at
  a previous tree's position on dense slopes.
- Keep spruce and larch needle triangles unsplit at wood height bands: splitting draws horizontal lighting lines in CSP
  (cause unresolved). Compare with `tools/rendering_gallery.py` and [the rendering workflow](../tools/rendering_preview.md).

## Limits

- 65,535 vertices per mesh (16-bit indices): objects are split (`_<k>`).
- AC loads the whole track at start; nothing streams. Far from the anchor float32 gets coarse.
- A denser terrain mesh does not smooth a road's centre line or height profile.

## kn5 format

`src/track/kn5.py` reads and writes it (header `sc6969`, textures, materials, node tree of matrices and meshes).
CSP's Lua docs for the installed version: `assettocorsa\extension\internal\lua-sdk\<script type>\README.md`.
