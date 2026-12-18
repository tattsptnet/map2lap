# Lava redesign: a living lava planet

## Intent

The Lava design of the track songs looks boring next to City. City lives: its buildings rise as the car
approaches, and their light follows the song. Lava is fixed at build time: one baked JPEG ground, four static Blender
rocks (caldera, basalt, ridge, scoria), the lava tube mantle from `ejecta.glb` and the neon-like `vault_lava` tunnel.

The user wants a large graphical update:

- **living, flowing lava** that moves a little with the music;
- **more variance along the track**;
- **things one would find on a lava planet**;
- **a reworked tunnel**;
- **Blender for models and animation**, and **much better textures**.

Success: driving a Lava song feels like crossing an active volcanic planet whose look changes with the parts of the
song, in a quality level comparable to City.

## Goals

1. Lava flows visibly: glow moves downhill through cracks, crust plates drift on lava lakes and rivers.
2. The music moves it gently: the song's **energy** (not single beats) raises heat, flow speed and glow.
3. Three zones along the track, chosen from the song's parts (see Zones).
4. New lava-planet props in Blender (see Catalogue).
5. A new tunnel: a lava tube in Blender, replacing `vault_lava` and the current mantle look.
6. New textures baked in Blender: diffuse, normal and heat/emission maps, plus flow maps where lava moves.

## Non-goals

- Beat-synced effects: **nothing spurts, flashes or erupts on the beat** (user decision). Movement follows the slow
  energy curve only.
- Changes to the driving surface, road physics, collision or AI lines.
- Other designs (Ice glacier work in progress is separate and stays untouched).

## Anti-goals

- A track that is harder to read: the road and its edges stay calm and readable; bright lava never sits on the
  driving line (today `shoulder` keeps the ground near the road cold; keep that rule).
- Frame-rate loss that makes the track worse to drive. Frame rate is the track's job (AGENTS.md).
- Cartoon look: today's caldera is mostly yellow-white. The new look keeps dark crust dominant, with hot colour
  in cracks, rivers and lakes.

## Constraints (checked in the code)

- AC cannot play Blender animations directly; this project has no animation export. All motion in song tracks is
  CSP Lua plus custom pixel shaders: `map2lap_neoncity.lua` (City rise and music light), `map2lap_frost.lua`
  (redraws existing KN5 meshes with `transform='original'` and a custom shader with `gTime`),
  `map2lap_flurry.lua` (camera particles). Therefore "animation from Blender" means: Blender bakes the data
  (flow maps, flipbook sprite sheets, noise/heat maps, and optional keyframed rigid motion exported as curves), and
  Lua/shaders play it in AC.
- Music levels already reach Lua through the `M2LCanyonSongTime2` clock and the `energy` curves
  (`map2lap_neoncity.lua: songLevels`), including Shuffle songs (`map2lap_shuffle/<n>.json`).
- Song parts with energy and metre positions exist: `analysis["sections"]` or `songnotes.sections`, ranked into three
  steps by `songroute._lane_changes` (Mixed lanes).
- Today's materials are `ksPerPixel` diffuse with a constant `ksEmissive` (`songscenery._light_material`); no normal
  maps on music scenery. A Lua redraw shader may sample extra textures (frost passes `txBase`; City passes a mask).
- Lava is used by Circuit and open Routes (`songmars.scenery` → `songlava.landscape`, `songlava.mantle`) and by Live
  streamed worlds (`songliveworld.LANDMARKS["lava"]`, poolable assemblies). The tunnel vault comes from
  `vault_lava.glb`, the mantle from `ejecta.glb`.
- At most 65,535 vertices per mesh; `nocol_` prefixes for visual-only meshes; Blender exports via
  `tools/data/music/export_mars.py` / `export_vaults.py` with `module` properties and preserved material names.
- Rust snow was measured ~20 fps faster than Lua (memory). If particle counts get large, consider the Rust helper path.

## Approaches

- **A) Shader only on what exists.** A magma redraw shader (frost technique) on ground, rocks and tunnel. Cheap, but
  lava only moves inside cracks; no real rivers. Too subtle for "living" on its own.
- **B) Only new lava geometry.** Rivers, falls and lakes with flowing UVs. Most striking, but the rest of the
  landscape stays static, and placement must fit every terrain and layout.
- **C) A as the base, plus B at strong places.** **Chosen** (the user handed the how to the builder; this was the
  recommendation). Built in two steps: shader first, checked in AC, then rivers, lakes and falls.

## Zones (user agreed)

The song's parts are ranked into three steps exactly as Mixed lanes ranks them; each part's metre range gets a zone.
A song that is loud throughout still gets all three steps (ranking, not absolute level).

| Song part | Zone |
|---|---|
| quiet | **Cooled field**: black obsidian, grey ash, sulfur fumaroles with yellow crust, rising steam |
| middle | **Basalt land**: columnar basalt (exists), ropy pahoehoe, glowing cracks, lava tubes |
| loud | **Active**: lava lakes with drifting crust plates, lava falls, large cones, glowing rivers |

Zones blend over a transition length rather than switching at a line (builder sets the length).

## Catalogue of lava-planet things (user agreed)

- Ember sparks and ash flakes in the air (particles like Ice flurry); density follows energy gently.
- Smoke columns from craters; a glowing horizon/sky tint.
- Obsidian spires, sulfur crystals, volcanic bombs (exist in `ejecta.glb`), lava lakes with crust plates.
- Lightning in the smoke clouds: allowed only as a slow, energy-driven, rare event, never on the beat.

## Music coupling (user decision: gentle, no beat effects)

Drive only from the smoothed song energy: flow speed, heat brightness, glow of cracks and ember density rise with
energy and ease back slowly. No `gBeat`-style pulses.

## Tunnel

Replace the neon-like `vault_lava` look with a lava tube modelled in Blender, in the manner of `songglacier.py` /
`song-glacier.blend` for Ice: rock walls with flowing glow, fitted to the barrier lines; gate, sign, lights and
collision rules of the vault stay as the vault defines them today.

## Textures

Bake in Blender at high resolution: diffuse, normal map and a heat/emission mask for every new module; flow maps for
moving lava. The ground replaces today's uniform numpy crack network with Blender-baked detail tiles per zone,
blended over the existing basin heightfield.

## Left to the builder

Shader structure, transition lengths, particle counts, texture resolutions within memory budget, how zones are
stored for Lua, placement rules for rivers/lakes/falls (must hold on every terrain and layout, per "Think
worldwide"), and the order of the work inside the two steps.
