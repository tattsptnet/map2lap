# Alpine: a photorealistic summer mountain pass for song tracks

## Intent

The eight song designs (Space, City, Lava, Alien, Desert, Jungle, Ocean, Ice) are stylised worlds with neon
roads and a night sky. The user wants a ninth design that is the opposite: a real Alpine pass road in summer, which
should look like a photograph. The user wants:

- big slopes and mountains beside the road, with grass on the open ground;
- rock walls that are actually modelled, not flat textures;
- a few rustic houses beside the road, perhaps a farm;
- detailed models built in Blender, with high-quality textures;
- its own sky, also made in Blender.

## Goals

- A design key `alpine`, selectable on the Music page for Route and Circuit. Route, the point-to-point mountain
  road, is the main case.
- Realistic daytime look: grey asphalt road with white markings, meadows, scree, rock and spruce/larch forest,
  rustic Alpine farm buildings and a summer sky with clouds and distant snowy peaks.
- Photo textures (ambientCG and Poly Haven, CC0) with normal maps, at 2K, on terrain and models.
- Models are scripted in Blender (`tools/data/music/build_alpine_*.py`) and exported to `assets/music/alpine*.glb`,
  as the other worlds are.
- Driving stays as it is: road, timing, lanes, AI line and collision come from the layout. The design only changes
  the surroundings and how the road looks.

## Non-goals

- Live drives (Radio and playlists) and online release of an Alpine track. Live keeps its own design list.
- Weather, snow or night looks for Alpine.
- Restyling the pit building, grid boards or start lights. They stay as the shared song furniture.

## Anti-goals

- Moving existing songs: `songmars.planet()` must keep picking from the original six landscapes in the same
  order, so an auto-design song never becomes Alpine.
- Neon, glow, planets, asteroids or the star box in Alpine. Any of these breaks the photograph.
- Frame-rate collapse: dense meshes stay per-instance small and use the KN5 limit of 65,535 vertices per mesh.
  Grass and trees use CSP's own instanced systems (GrassFX, TreeFX).

## Constraints (from the code)

- `songmars.LANDSCAPES[world](x, z, y, clearance, seed, material)` sculpts the shared terrain grid in place and
  returns paint, images and props. Routes already get `_mountainside` from both road edges.
- Barriers (`songbarriers.KINDS`) and runoff props (`songrunoff`) are per world from `barriers.glb` and
  `runoff.glb`. A Route world without entries there must be skipped, not crash.
- Terrain only reaches 600 m from the road, inside a sky box 750 m beyond. Distant mountains must come from the sky
  panorama, with near ridges rising at the grid edge to hide its border.
- AC's lighting comes from CSP WeatherFX and the time of day. The sky dome only replaces what is drawn behind the
  scene.

## Approaches considered

1. **Reuse the planet pipeline with new art** (chosen). Add `alpine` as a landscape beside the six. It gets its own
   terrain sculpt and multilayer ground, Blender libraries for rocks, houses and props, TreeFX trees, GrassFX grass
   and a Blender-rendered sky panorama. Switches in `songtrack`/`songscenery` turn off the neon and space parts for
   this world. Pro: it uses the tested road, pit, AI and barrier machinery. Con: many small `world == "alpine"`
   switches.
2. **A separate "realistic" track path that leaves out the song scenery entirely.** Pro: clean. Con: it duplicates
   pit, grid, AI, timing and lane code that song tracks need.
3. **Real map data (an actual Alpine pass from OSM and elevation).** Rejected: a song track's road comes from the
   melody, not a map.

## Decisions

- **Sky:** rendered in Blender (Cycles): a physical sky with volumetric cumulus clouds and a modelled distant
  Alpine range with snow, as an equirectangular panorama. A Lua script draws it on the sky box from the view
  direction (like the Space nebula) and turns it so its sun lies at AC's sun azimuth. Alpine songs default to an
  afternoon hour.
- **Ground:** `ksMultilayer_objsp_nm4` with a baked mask over the grid. R: meadow grass, G: rock, B: scree and
  earth, A: dark forest floor. Each layer has an ambientCG colour and normal map. The diffuse map is a baked macro
  colour from slope, height and noise, so the far view is not uniform. GrassFX grows 3D grass on the meadow channel.
- **Terrain:** Alpine relief. Steep mid-slopes with rock bands above about 38 degrees, meadow terraces near the
  road and ridges at the grid border.
- **Rock walls:** the terrain itself carries the rock structure (no placed cliff modules). The grid is refined to
  2.5 m, and each region weathers in one of four styles: cliff bands, Dolomite walls, dipping slabs or gneiss crags,
  each with its own rock scan. One baked map colours all faces and joins them to the ground without a visible border.
- **Pit village, grandstand and gates:** own Blender models. Four farmhouses with five boxes each, a clock turret, a
  stone pit wall, a roofed larch grandstand and log-built start and finish gates with AC's start lights.
- **Buildings:** Blender farmhouse (Bauernhaus: stone and plaster base, log upper storey, balcony with flower
  boxes, wide-eaved roof, chimney, shutters), hay barn (Stadel), stable, chapel and small props: fences,
  woodpiles, a fountain, hay bales and benches. They are placed in groups on flat meadow ground near the road,
  clear of the collision lines.
- **Road:** real asphalt (ambientCG) with white edge lines and lane lines in the same panel atlas layout, so lane
  changes keep working. No emissive.
- **Trees:** TreeFX trees made from Poly Haven scans: broad old trees alone on the pastures; tall firs in forest patches on mid slopes with young ones along the edge, sparse near farms, none on rock bands.
  Alpenrose shrubs on high ground.
- **Barriers and props (Route):** steel guardrail on posts and a dry-stone wall as the two barrier kinds, if
  `build_barriers.py` allows it. Otherwise no visual barriers for Alpine in the first version. Runoff: meadow
  up to a pasture fence on the collision line, Austrian marker posts, snow poles on the upper part and Glockner stones
  along the outside of tight bends.
- **Tunnels:** a rock tunnel portal and avalanche gallery (later phase). Until then, Alpine uses the generic vault.

## Phases

1. Wiring and look of the open road: design key, terrain, ground material, road, no space parts, trees, grass and
   a test fixture `alpine_test` with cameras. AC screenshots.
2. Blender sky panorama and its Lua dome.
3. Blender rock walls and their placement.
4. Blender farm buildings and props and their placement.
5. Barriers, runoff props and tunnel portals.

## Left to the builder

Texture choices within ambientCG, exact thresholds (tuned against AC screenshots), module counts and placement
densities.
