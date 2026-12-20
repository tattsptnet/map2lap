# Song tracks

A song becomes a Route (point-to-point mountain road) or a Circuit (lap), each in a design
(the world around it). Layout decides timing, lanes and road geometry; design decides surroundings, runoff, tunnels and
effects. The audio helpers are in [rust.md](rust.md#csp-music-helper).

## Where things are

| What | Where |
|---|---|
| Build a song track: steps, shared racing deck, lanes, design choice | `src/track/songtrack.py` (`build_song`, `BUILD_STEPS`, `DEFAULT_LANES`, `resolve_design`) |
| Install, marker, listing, energy windows for the preview | `src/app/musictrack.py`, marker `data/map2lap_music.json` |
| Melody notes of an import | `app/songnotes.py` → `notes.json` |
| Route: melody steers the bends, elevation profiles | `track/songroute.py` |
| Circuit: apexes on musical accents, closing the lap | `track/songrace.py` |
| Shared timing, banking and lane changes | `track/songcourse.py` |
| Presets and playback of older installs | `track/songpresets.py` (`PRESETS`, `PLAYBACK`) |
| Space | `track/songspace.py` (shipyard, asteroid belt and solar observatory), `map2lap_orbital.lua` (bearings, running lights and mirror) |
| Sky, planets, orbit debris | `track/songsky.py`, `track/songorbit.py`, `src/track/map2lap_moon.lua`; textures baked by `tools/planet_textures.py` |
| Worlds (terrain per design) | `track/songmars.py` (`planet`, `LANDSCAPES`, kerbs), `songice`, `songlava`, `songjungle`, `songocean`, `songalien`, `songpolar`, `songlandscape`, `songcanopy`, `songaquarium`, `songground` |
| Ocean | `songocean.py` (reef, schools, passages), `songaquarium.py` (tube, backdrop and sand), `map2lap_swim.lua`, `map2lap_ocean.lua` and `map2lap_ocean.hlsl` |
| Desert | `track/songdesert.py` (dunes, salt pans, verge, pump pivots and modular oil works), `map2lap_desert.lua` (pump drive, wind and flares) |
| Alpine | `track/songalpine.py` (massifs, rock styles, photo ground, GrassFX, trees), `songalpinepit.py` (pit village, grandstand, gates), `songalpinepaving.py` (the pit lane's painted floor), `songalpinevillage.py` (village, inn, cable car, flyers), `songalpinefarm.py` (farms, chapels, herds, flowers, boulders, pasture fence, marker posts) + `map2lap_alpine.lua` (instances), `map2lap_alpineair.lua` (moving cabins, gliders, balloons, birds), `map2lap_alpinesky.lua` (panorama) |
| City | `track/songfrontages.py`, `songcity.py`, `songskyline.py`, `songoverhead.py`, `songunderpass.py`, `map2lap_neoncity.lua`, `map2lap_shops.hlsl` |
| Tunnels, portals, fans | `track/songstructures.py` (`tunnel_layout`, `_vault`), `songportal.py`, `songglacier.py`, `songlavatube.py` |
| Installed Route barriers | `track/songbarriers.py` (models and placements), `map2lap_barriers.lua` (CSP rendering) |
| Installed Route runoff props | `track/songrunoff.py` (placements), `songlandscape.write_library` (shared with barriers), `map2lap_runoff.lua` (streaming and impacts) |
| Pit, grandstand, displays, rails | `track/songpit.py`, `songjet.py` + `map2lap_jet.lua`, `songrails.py`, `map2lap_pitwall.lua` |
| Road wear, wet look, cassettes | `track/songwear.py` + `map2lap_roadwear.lua`, `songwet.py` + `map2lap_wet.hlsl`, `songcassette.py` |
| Scenery placement, clearances | `track/songscenery.py` |
| Traffic: lanes, upgrade at launch, the CSP traffic mode | `track/songtraffic.py`, `src/acapp/map2lap-traffic/` (`mode`, `bends`, `merge`, `lamps`, `incidents`) |
| AI line on song tracks | `track/songline.py`; generic AI line: [ac-rules.md](ac-rules.md#ai-line) |
| Soundtrack, Shuffle | `src/track/map2lap_soundtrack.lua`, staging in `app/musictrack.py`, `extension/map2lap_shuffle` |
| Live drives (Radio, local plans) | `track/songlive.py`, `songliveworld.py`, `songradio.py`, `src/track/map2lap_live.lua`, session files in `app/multiplayer.py` |
| Bundled song | `assets/music/songs/Jupiter` contains the Vorbis recording and its saved analysis. Local imports live in `library/music`. |
| Scenery models | `assets/music/*.glb`. Blender projects in `tools/data/music/` stay local. See the [export commands](../tools/README.md). |
| Compare Circuits with Kunos layouts | `tools/circuit_reference.py` |
| The page | `ui/src/components/MusicPane.tsx` |

## Rules and traps

- `songcourse.lane_split` places the double line, traffic and merge rails together. Magenta is on the
  left, cyan on the right. With oncoming traffic the extra lane on an odd-width road goes forward.
  A third lane opens on the right, a fourth on the left. A direct change between two and four opens
  both outside lanes together. Keep the two solid strokes on the same atlas seam through each taper.
  `songDivider` in the traffic plan counts panels left of the pair on the widest possible road.
  Only older plans without it need the sideways path correction when enabling oncoming traffic.
- Curviness leaves the target length fixed. Route changes the melody smoothing and steering response.
  Circuit selects fewer bar accents or extra beat peaks and scales the heading changes before closing the lap.
  Keep the radius and clearance checks for every setting. At 100% use the original plan and omit the field
  from the export so identical rebuilds keep their AC folder.
- Only Route and Circuit can be generated. Installed Highway loops still have lap timing and playback in My tracks.
- City buildings start at full height. `songskyline.py` combines distant walls, roofs and luminous panels
  into one mesh per block of streets. Close and distant views use the same positions and colours.
  The renderer switches a whole block only when every building is more than 500 m away.
- Wet roads look up nearby lamps at the reflected point on the road. `songwet.py` packs positions and
  colours into a texture. The shader fades reflections between 300 and 400 m. Play and official
  packaging generate missing lookup and skyline files for earlier builds.
- Playback Off applies to installed songs. It skips the soundtrack player and restores full game volume for the
  session. The saved balance is independent of playback mode and also drives Radio.
- Song playback and Radio start at 21:00 unless the driver selects another hour. The lunar date sets
  the moon phase independently. The moon disc and one soft light on the nearby road follow WeatherFX's
  moon direction. Only on song tracks, Stage Mix lifts HDR brightness by 15% at night
  and reduces it in daylight. The song sky stays visible
  through the day with two-hour transitions at dawn and dusk, and yields to the water shell in Ocean.
- Space shuffles the three open passages over the clear spans. The force field remains the collision boundary.
  Only live playlist transitions use the common transfer tunnel. Both installed and live mirrors reflect the eye
  in local Z = 0 (Blender Y = 0). The nearest visible mirror shares one CSP GeometryShot across all its facets.
  Keep the bevels open behind the glass. Recessed gold plates compete with the reflection for depth at a distance.
  On installed tracks the orbital script removes those plates from older mirrors in memory when it binds them.
  The freighter's plasma core and blue ring share one textured surface. Rebuild the packed library and the
  matching `map2lap_plasma.png` together so older freighters can pick up the same artwork on Play.
  The live script drops the bearing and face references when their road piece retires.
- Alpine is daylight: `songalpine.daylight` replaces the neon deck's self-lit materials by name, so a new glowing
  material on the shared deck needs an entry in `DAYLIGHT`. Alpine is only chosen, never drawn by a song's hash, and
  live drives fall back to another design. Play starts it at 13:00.
- Alpine's mountains get their look from shape and one baked map, not from photos: `songalpine.furrows` cuts branching
  erosion gullies down the slopes, `_macro` bakes beds, stains, debris and shade over the whole terrain, and `GRADE`
  flattens each photo so its repeat never shows across the valley. A rock style must not let a direction vary with the
  place and multiply it by a coordinate: far from the origin its steps crowd into a comb.
- Alpine's cliffs are a mesh of their own, and its border with the ground zigzags along the grid's triangles. Both sides
  must show the same there: `_faces` paints a map and a layer mask for all cliffs that start at the border with the
  ground's own pixels. Never colour the cliff material on its own. The terrain casts shadows only at a low sun
  (`CONFIG`), and photos go in as DDS with calmer mip levels (`mipped`), or far rock flickers.
- Alpine's Blender models hold geometry, UVs in metres and material names. `songalpinepit.SURFACES` maps the names to
  photos in `assets/textures`. Buildings, fence bays and posts are stored once in `map2lap_alpine.kn5`; add a model
  there and placement rows, never baked copies. The pasture fence stands on the invisible collision line.
- Alpine's village is founded before the farms: `songalpinevillage.settle` levels a plot under each building, so whatever
  follows reads the returned ground, never the one before. The cable car is a search for a line that clears ground, road
  and pit; a mountain without one gets none, and a track holds its own ropes as the model `cable`.
- Alpine's pit floor is one picture four boxes long. `songalpinepaving.lay` maps it onto the shared pit lane, so its
  paint and wear line up with the boxes only as long as `songpit.BAY` and the working lines stay what they are.
- The Alpine panorama is turned once, at the start, to AC's sun. Its mountains keep their place when the sun moves on.
- Desert assemblies use the same local pivots on the installed and live roads. Live prepends the Desert script
  to its own so a retired road piece releases all its particle sources and bearings. The portal sign and old
  collision lining stay fixed when the seed selects different side equipment, crossings and portal crowns.
- **Planet and Ocean shaders do AC's colour work themselves** (decode sRGB, scale by `gWhiteRefPoint`), or night exposure turns
  them white. Give the water shell and projected caustics distinct HLSL source strings. CSP can reuse the
  shell program for both passes when only the defines differ.
- Ocean surrounds the continuous glass with wreck, coral, habitat and vent modules from `oceanpass.glb`.
  Fit each vertex with `songaquarium._fit` on the two wall lines. The reference glass spans 42 m with
  vertical sides up to 6 m. Use only clear runs outside the pit and keep the generic vaults and signs out.
- A complete rest pose lives in the KN5. One integer U tile per fish survives CSP vertex reordering.
  Within that tile the eight octopus arms occupy successive eighths of U. The sunfish projects its
  18 m vertical span onto V so the fins can scull without bending the body.
  Swimmers start moving at 840 m from the camera and reach full pace at 600 m.
  Beyond 420 m, limit mesh uploads to 30 Hz so distant schools cost less on long straights.
  The first five pose fields are X, Z, heading, scale and roll. Lua supplies pace and beat multipliers
  for older installs. Keep the two lower reef quarters aligned from frond tip to buried foot for sway.
  Live pieces own the swim and plant buffers and the caustic draw calls. Drop them with the visual meshes
  before the deferred collision retirement. The Ice flurry volume switches to slow marine particles underwater.
- Monolith runes use the bevels up close. As the rotating face narrows below a pixel per bevel,
  `map2lap_moon.lua` projects the markings onto a single plane and filters the mask by projected size.
  Keep the 512 × 1024 rune mask and its mip levels in sync with the shader.
- Installed Jungle, Desert, Ice, Lava and Alien Routes alternate two types of visual barrier every 300–1000 m.
  Share change stations across the road, clear of the pit mouths. Fit whole 6 m bays to each wall's own
  length, following intermediate rows even in one-metre steps around hairpins. Mirror the incoming cap
  along the wall on either side. The two caps stay within the gallery spacing of 1.4 m each.
  Store each model once in `extension/map2lap_barriers.kn5` and wall samples in `map2lap_barriers.json`.
  CSP loads bays within 500 m of the camera and releases them beyond 600 m. Straight bays share
  the model buffers. Only curves and reflected caps need their own vertices. The invisible boundary
  stays in the main KN5 and runs through passages regardless of camera position. Live draws its own barriers.
- Installed Routes in all six landscapes load `extension/map2lap_runoff.kn5` from placements in
  `map2lap_runoff.json`. Ocean keeps its glass and protection rail and uses its own runoff atlas.
  The Blender export carries the class and rotation rules from `build_runoff.py` on each material.
  Pair body and glow by role, including models made entirely of glow. Place flat props in the middle of
  the gravel, wall props in the last metre and flying props between them. Skip narrow gaps and pit access.
  Use the local gravel slope as up so thin patches follow changes in bank. Local −Z faces the road
  on manufactured objects. All meshes are `nocol_`. Only flying props have a radius and height in the plan.
  Lua tests them against moving cars for animation alone. They return when the camera reloads the stretch.
- **`LANDSCAPES` order and size pick the planet by hash**: changing the table moves existing songs to other planets.
- Alien uses `mycelium.glb` because `alien.glb` is the pit crew. `songalien.passages` shuffles reef, fossil and
  ruin assemblies over the clear tunnel spans. The Blender sockets at ±20 m fit the two outer barriers, leaving
  the gravel open. `songalien.sites` spreads the shoals across both banks and the gaps between passages.
  Only playlist transitions still use the common transfer tunnel.
- Keep the integer U offsets of the three jellyfish in `medusa`. `map2lap_medusa.lua` uses them to recover each
  bell and its filaments after vertex reordering. Live owns the animation buffers on each streamed piece.
- **No `1WALL_` mesh name may contain `pit`**: song tracks define the `PIT` surface ([ac-rules.md](ac-rules.md)).
- **Keep six separate `KS_START_LIGHT_0`…`5` meshes** and `data/startinglights.ini`, so AC drives them with the HUD lamps.
- **AI points lie between deck rows**: on a transverse triangle join AC's `AISpline::calculateNormals` can crash at load.
- **A changed road takes a new folder number**: AC keeps personal bests by folder name.
- Keep `rocks` in `map2lap_orbit.json` paired with the textured meshes; older installs read hull colours from the UVs.
- Live drives: CSP commits collision in the background, so keep retired buffers alive an extra frame. On Proton with
  many CPUs CSP can crash committing streamed collision; Play limits Wine's CPUs ([release.md](release.md#linux)).
- Turning a neon divider off in the wear texture was tried and dropped: the line clips at full brightness.
- Damage and fuel switches go through `cfg/assists.ini`; the session watcher restores the driver's assists afterwards.
