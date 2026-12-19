# Garage

The Garage reads the locally installed Assetto Corsa cars. Original cars can be painted independently
of tuning support. Only the original `bmw_m3_e30` has mounting points and a tuning profile.
Each new kit needs its own measurements, supported data layout and in-game check.
Map2Lap ships the four original add-ons below. The base car, textures, sounds and physics stay local.
The Showroom uses the same assembled overview and exploded inspector for every car.
Customize offers the tuning controls and vehicle analysis when the model declares a tuning profile.

## Finding assemblies

[racecarassets.py](../src/app/racecarassets.py) reads the high-detail model in its static pose. AC's
visibility conventions select the sharp rims and detailed interior and exclude blurred and inactive
duplicates. The showroom keeps the original origin, with the nose along −Z, left along −X and up along +Y.
The spectator keeps its smaller geometry format and its own LOD and ground alignment.

An assembly is a suggested group of pieces such as the rear wing. A piece is one connected region in a
visible source mesh. [garageassemblies.py](../src/app/garageassemblies.py) joins faces across coincident
edges, including edges split by UV or normal seams. A single shared point keeps the pieces separate.
Each visible triangle belongs to exactly one piece. A continuous welded panel stays in one piece.

The classifier compares relative positions and proportions across the entire model. It finds tyres
at the four ground contacts and looks for concentric rim barrels and brake discs inside them. A high,
shallow rear blade can take its separate stays and endplates with it. For example, the E30's factory
spoiler and boot lid share a paint mesh but have separate edges. Node, parent and material names supply
additional clues for ambiguous pieces such as interior door trim. They never define the cuts.

[garageLayout.ts](../ui/src/editor/scene/garageLayout.ts) moves and picks the current build.
It shares the showroom vertices and paint materials. A paint boundary may split a draw while
both sides retain one piece ID. Tread and sidewall triangles follow the source tyre islands.
Centre caps and fitted body parts use their mounted transforms before the assemblies separate.
Switching views animates the offsets and camera together.
The spacing slider, isolated parts and reduced-motion preference use immediate positioning.
The inspector measures each selection along the car's
original axes in millimetres. [garageElevation.ts](../ui/src/editor/scene/garageElevation.ts) uses
the same indices in the original position, so the side view locates an isolated part on the car.

[garageHover.ts](../ui/src/editor/scene/garageHover.ts) tints the triangles a click would select in
Customize or the exploded view. It shares the original vertex positions and keeps a separate index buffer per hovered
mesh. The tint follows the exploded offset and stays out of the paint draft and export.
Hover meshes and assembly slices detach shared vertex attributes before disposal. Freeing a shared
buffer leaves the original tyre drawing an old size after a rim swap.

[GarageParts.tsx](../ui/src/components/GarageParts.tsx)
keeps manual assignments in this browser by car, geometry revision and partition version.
Inspector rows map back to original piece IDs so replacing a wheel cannot move a saved correction
onto another part. Temporary fitted pieces support selection and hiding without saved reassignments.
Change the partition version when source piece ordering or boundaries change. Visibility and spacing are transient.
Toggling individual pieces keeps an isolated assembly and its camera, even with every piece hidden.
Inspection leaves the export, physical properties, lower detail meshes and source car unchanged.

Run `python tools/garage_scan.py --json out/garage/parts.json` to compare all installed models or pass
car IDs to scan a subset. The scan switches classification hints off and on after visibility filtering.
It checks identical buffers and piece boundaries, and compares detected tyre centres against AC's
hub pivots in side view. Assembly counts describe candidate coverage. Confirm the fit, mounting points,
clearance and physics separately before turning a candidate into a replacement.

## Paint

[garagepaint.py](../src/app/garagepaint.py) identifies candidate paint materials from shader bindings,
texture names and material labels. Regions refer to index ranges in the same piece order as the inspector.
Geometry can distinguish a roof within a welded shell or a painted mirror cap on a door. These are
estimates and the available regions depend on the car. Whole body excludes rims and tyres.
The showroom manifest gives each batch its first region ID in `paintStart`. Tyre IDs follow the original body
and rim IDs. Additional rim labels such as Cerchione follow the tyre IDs to keep existing drafts valid.

The Wheels selector groups rim and tyre regions by the model's wheel or upright corner, independent
of piece order and count. Rims includes Caps and Rubber includes Tread and Sidewall. Switching between
surfaces retains the selected corner. Tread frames the exposed shoulder from the nearer bumper.
Availability is tracked per surface so a missing sidewall cannot redirect an edit to the rubber or
to all wheels. Unassigned regions remain selectable under Other when there are also
known wheels. Picking a stock rim piece in 3D selects that piece alone. [garageSpray.ts](../ui/src/editor/scene/garageSpray.ts)
estimates its label from its extent and distance to the hub in side view.

[GarageSource](../ui/src/components/GarageSource.tsx) keeps rim and tread previews separate from the
saved donor choices. Confirming a source commits the rim paint reset or default compound once.
[WheelSpin](../ui/src/editor/scene/garageSpin.ts) turns wheel meshes and their paint, tread, sidewall
and hover copies about the shared hub. Uprights stay fixed. The preview angle lives only in the scene
and resets when leaving wheel editing.

The camera frames the whole tyre from the hub pivot and rolling radius even for a single bolt. A group
spanning several wheels frames the nearest matching wheel. Painting and restoring still use all selected
region IDs. Wheel close-ups allow panning and orbiting below hub height. The lower orbit limit follows
the target height and zoom distance to keep the camera above the showroom floor.

The Garage uses the `ksTyres` shader to identify rubber. Picking a tread or sidewall selects all the rubber
on that wheel. Colour edits use a matte finish that retains texture shading. Saved paints supply only
the colour for rubber. Export colours both `txDiffuse` and `txBlur` where present and keeps
the original normal and dirt bindings. Models without a dedicated
tyre material at a given detail level keep their original rubber there. Tyre physics are unchanged.

Reset paint clears colours, sidewall artwork and custom caps while retaining rim models, axle sizes,
treads, compound and tuning. Reset car also restores stock wheels and tuning on the current livery. Both leave
saved colour presets, other cars and installed variants alone.

### Tread and compound

[garagetread.py](../src/app/garagetread.py) follows connected rolling faces around the shoulders
to the texture seam. It unwraps one turn of the matching donor wheel from the locally installed
model's UVs and original maps. The preview draws over the recipient's rolling faces. Export replaces
them under the same animated parent with separate diffuse, normal and spin maps. The sidewall keeps
its own UVs and artwork. A painted tyre tints the new tread with the same shading rule as the rest of
the rubber. Distant models without a distinct rolling band keep their original texture.

Changing the tread source selects that car's default compound. Each wheel can have its own visual
source, while the last chosen compound applies to both axles. Compound names can be shared across
cars with different grip, wear and temperature data. The selection identifies the source car and
the pair index. Index zero selects the unsuffixed front and rear sections.

[garagesize.py](../src/app/garagesize.py) appends a donor pair and its thermal sections in the exported
copy's `tyres.ini`. It copies the referenced curves under new local names and preserves the recipient's
width, radii and rotational inertia for each axle. The original options remain available.
`COMPOUND_DEFAULT.INDEX` selects the requested pair. The size readout and E30 gearing estimate use
the selected nominal dimensions.

For imported compounds with a reference force, each axle keeps the donor's ratio of `FZ0` to
vehicle weight. Export multiplies each donor `FZ0` by the finished car's `TOTALMASS` divided by
the donor's `TOTALMASS`. This includes any installed kit in the exported mass. AC still computes
instantaneous wheel loads. This mass normalization preserves the donor's grip coefficients, load
exponents, stiffness and thermal data. It does not calibrate handling for the receiving suspension
or weight distribution. Width edits apply separately to local and imported compounds.

### Wheel size

[garagesize.py](../src/app/garagesize.py) reads nominal tyre dimensions from the default compound.
AC's Kunos flange diameter includes an extra inch. The size label uses the nominal bead diameter
and rounds the calculated aspect ratio to the nearest percent. Each axle stores its own changes from
stock. Changing the rim diameter leaves the rolling diameter alone. Width scales the tyre and rim
barrel about the tyre midplane. Positive offset moves them inboard. Both edits keep the rim centre,
bolts and cap at the hub. The spokes blend into the displaced barrel outside the brake area.
Hardware inside the barrel sets the protected radius, limited to 50–85% of the lip radius to
cover the bolt circle and leave space for the transition. Large offsets can visibly bend short spokes.

[garageSize.ts](../ui/src/editor/scene/garageSize.ts) and export use the same measured lip, shoulder
and width in model space. Mesh measurements and nominal physics dimensions can differ, so both
receive the same dimensional changes relative to their own originals. The transform runs after
rim fitting and includes the caps and sidewall prints. Lower detail models without separable wheels
retain their original geometry. A missing pair on the main model disables sizing for that axle.

Static clearance uses the closer side of the axle. It samples nearby body and upright vertices
against a tyre envelope and checks the radius of recognised brake discs. The estimate can miss
a large triangle, a spoke or a caliper and can overstate contact at a rounded shoulder. It excludes
steering and suspension movement. A warning leaves export available.

Export applies changes to `WIDTH`, `RADIUS` and `RIM_RADIUS` across the selected axle's compounds
in the copy's `tyres.ini`. The E30 gearing estimate follows the rear radius. Size and rim edits
leave reference grip coefficients, thermal coefficients, hub mass and rotational inertia alone.

### Width and load sensitivity

For V10 Street, Semislick, Semislicks and Hypercar road, the Garage estimates the change in
load response separately for each edited axle. It uses the receiving car's original width for
the compound, including when a donor supplies the load curve. The donor mass adjustment then
scales the resulting reference force once. Zero width change skips the estimate entirely.
Other compounds retain their load response. In particular the estimate worsened predictions for
slick tyres compared at the same axle position across cars.

The estimate uses the [AC load formula](https://www.scribd.com/document/697530032/Assetto-Corsa-Modding-Manual-3-0-0-33revd).
At wheel load Fz the lateral coefficient is `DY_REF × (Fz / FZ0)^(LS_EXPY − 1)`, with X for
longitudinal grip. At a different load the same width edit can have a different effect.

To reproduce the coefficients, pair narrow and wide axles of the same original car and compound
with matching names, short names, temperature and wear curves, DX_REF and DY_REF. Count each
pair of (width, FZ0, LS_EXPX, LS_EXPY) tuples once. For the 62 road pairs, divide the change
in each of ln(FZ0), LS_EXPX and LS_EXPY by ln(wide width / narrow width) and take the three
medians. Multiply these slopes by ln(edited width / stock width), limited in magnitude to the
median log width ratio. For tyres more load sensitive than the sample median, scale the ln(FZ0)
change by the median of (1 − LS_EXPY) over both axles divided by the tyre's own (1 − LS_EXPY).
This bounds the contribution of the reference load on unusual tyres. Size shows when the estimate
reaches its limit. The actual WIDTH field and mesh continue to follow the slider.

These are associations between axles. In every calibration pair the wider tyre was at the rear,
so the estimate can include differences in axle tuning. It cannot isolate width experimentally.

### Offset

Each millimetre of positive offset reduces the axle's nominal `TRACK` in `suspensions.ini` by
two millimetres. Actual contact patch spacing can vary with suspension travel and camber.
On DWB and STRUT suspensions the link coordinates are relative to the moving wheel centre, so
their inward X coordinates decrease by the offset to preserve the mounts. AXLE links use the axle
centre and stay unchanged. `GRAPHICS_OFFSETS` compensates for AC moving the wheel and suspension
parents so the KN5 displacement applies once and the brake and hub stay together.

### Rim swaps

[garagerims.py](../src/app/garagerims.py) fits a locally installed original car’s rim at the same
corner. The two outer lips of the stock rim define the opening and width at the tyre. In car space
the donor gets one radial scale about the hub and an independent axial scale between the lips.
The front and rear measurements stay separate even with the same donor on all wheels. Tyre meshes,
sidewall markings, brakes, hub transforms and physics stay with the receiving car.

The detector uses the rotating wheel and rim parents as anchors. It checks the radius, axial span
and angular coverage of separate sleeves against the tread and rim face. Small fittings near the lip
can share brake materials. A full brake disc inside the rim group blocks replacement. When a tyre
and an inner barrel share a shader, the showroom splits the draw at the original mesh boundary,
preserving paint and piece IDs. Only the rubber receives the sidewall overlay.

The showroom requests the fitted meshes alone and hides the matching stock batches. Exploded view
uses the fitted rims, including separate hardware without paint ranges. Compare stock restores
the original wheels. Each fitted rim initially inherits the first stock rim
region’s finish. Painting a fitted piece saves the wheel’s own layers in `rimPaint`, keyed by
corner, donor revision and local piece index. Changing another wheel can reorder the scene
without moving the paint. Restoring a stock rim restores its original piece assignments.
The speed-blur mesh takes a uniform finish when all pieces match and otherwise keeps its donor
material. Export keeps the rotating parents,
including their blur state, and uses isolated texture names for the donor’s embedded and common maps.
A lower detail model without safely separable rims keeps its stock representation. A main model with
a missing barrel or inseparable brakes cannot be fitted. Fit checks cover the tyre seat only.
Check spoke and caliper clearance visually.

### Centre caps

[garagecaps.py](../src/app/garagecaps.py) seats a round cap on the current wheel axis. A centred
decal quad supplies the printed diameter. Otherwise, edges at a common radius must cover the
full circle so groups of fasteners cannot set the cap size. A smooth face gets a size based on
the rim radius. A manual diameter overrides the estimate for unusual hubs. The depth between
the centre and the outer seat determines the curvature. The showroom and exported car copy
share the profile, normals and artwork. The cap rotates with the wheel and covers factory artwork
wherever it overlaps. Removing it reveals the original surface.

Each cap follows the finish of the smallest paintable region spanning the axle on that wheel.
Unpainted rims use the material's sampled colour and the showroom's stock metal finish.
A custom cap colour overrides only the base colour. Selecting Match rim restores colour
tracking. Logos scale to fit their furthest visible corner inside the circular face.

The decal library reads one `ui/badge.png` per brand from the original cars installed locally.
Like personal uploads, selected badges are embedded in the draft. Cap colour and symbol tint
are independent. For original alpha-tested decals with a zero cutoff, the showroom discards
transparent pixels so the rectangular backing stays invisible.

### Brake sets

[garagebrakes.py](../src/app/garagebrakes.py) looks for rotating discs and stationary calipers
at each hub. It separates concentric hub geometry that shares the caliper material and rejects
assemblies that extend too far inboard. Each detected solid surface can be coloured per wheel.
The option to hide rims affects only the preview.

A swap uses one original car for all four wheels. Both main models need separate discs and
calipers at every corner. The donor set aligns with the receiving disc centre and caliper angle.
The disc radius and caliper envelope limit its size. Check clearance with the current spokes
and barrel in the showroom, especially after changing rims or offset. Distant models keep
their stock geometry at corners without a measurable mounting position.

Only an explicit physics export copies `MAX_TORQUE` and `FRONT_SHARE` from the donor's
`brakes.ini`. Both temperature sections transfer together when both performance curves
are inline. Otherwise the recipient keeps its temperature settings. Handbrake, ABS and disc
glow bindings stay with the recipient. The visual fit does not rescale torque or estimate mass.

### Sidewall graphics

[garagesidewall.py](../src/app/garagesidewall.py) measures the outer rubber at each rotating hub.
The draft stores a design by corner independently of paint layers. It can contain just the markings.
In the showroom [garageSidewall.ts](../ui/src/editor/scene/garageSidewall.ts) projects a cutout onto the
outboard triangles. Export attaches matching `ksPerPixelAT` meshes under the original rotating parents.
The sign of the horizontal texture coordinate changes between left and right for readable text on
both sides. A lower detail model without separate tyres gets no markings.

Preview and export use the same circular artwork. Text starts at twelve o'clock and repeats at equal
angles. An emblem goes halfway between text runs or starts at twelve when used alone. The stripe width
is a percentage of the measured sidewall height. Letter height scales the automatically fitted size.
Letter spacing adds a gap between characters as a percentage of their ink height. Long runs compress
along the arc to leave room for the emblem and neighbouring repeats.
The design covers existing artwork only under the printed pixels. It has no separate speed-blur shader.

The [offline decal catalogue](../assets/garage/decals.zip) contains a JSON index and WebP images
rendered from [Game Icons](https://github.com/game-icons/icons) and
[flag-icons](https://github.com/lipis/flag-icons). Stable IDs link drafts to the artwork. Game Icons
use a one-bit silhouette for the cutout shader. Flags keep their colours. Exports using catalogue
images include [the artists and licences](../assets/garage/decals.txt).

[garageDecals.ts](../ui/src/editor/garageDecals.ts) stores personal originals in this browser's
IndexedDB. It decodes SVG, PNG and WebP in an isolated image and sends only a PNG up to 320 pixels
on its longest edge to the local renderer. Drafts embed the print so removing a library entry
leaves applied graphics intact. Custom colour uses the image alpha as a stencil. For a solid
rectangular background, the whole rectangle takes the colour.

The design references are [Coker's classic sidewall styles](https://cokertire.com/tires/styles/bias-ply-tires.html),
[BFGoodrich's white lettering](https://www.bfgoodrichtires.com/auto/tires/bfgoodrich-radial-t-a)
and [Pirelli's racing stripes](https://press.pirelli.com/whats-new-with-pirellis-2019-formula-1-tyres).
The Garage draws its own markings with the bundled Archivo Black font.

### Draft and export

[GaragePaint.tsx](../ui/src/components/GaragePaint.tsx) keeps one Custom draft per car and geometry
revision in this browser. The draft includes its base skin. Choosing a stock skin hides the draft.
Choosing Custom restores it with its own skin. Painting a different skin starts a new draft in its place.
Saved finishes are shared across cars. The initial colour samples the skin's underlying texture.
A finish change keeps different panel colours. [garageSpray.ts](../ui/src/editor/scene/garageSpray.ts)
shares the original vertices and groups painted triangles by finish for the preview.

[garagepaintwrite.py](../src/app/garagepaintwrite.py) splits the selected rigid triangles under their
original parents and projects colours to simpler models by nearest triangle centre of the same surface
type. A merged panel on a distant car can have a different boundary. [garagecoats.py](../src/app/garagecoats.py)
writes DDS textures and AC shader parameters. New rim finishes cover the original texture by default
so opaque bolt and trim artwork cannot hide their colour. Body paint keeps decals by default.
An opaque racing livery can hide the paint until the driver chooses to cover it. Single-map materials
retain the original shading when the texture is kept. The showroom and AC use different lighting and reflection models.

## What goes into a build

- [Garage.tsx](../ui/src/components/Garage.tsx) keeps the selection in this browser. Comparing with stock
  switches both the fitted parts and the figures. Test drive hands the selected ID and skin to Play.
- [garage.py](../src/app/garage.py) serves the high-detail KN5 and resolves the chosen skin over shared
  and embedded textures. [garage.ts](../ui/src/editor/scene/garage.ts) loads the model once per car
  and swaps materials in place. The GLBs and KN5 use metres, Y up, +Z forward. Apply the same half-turn
  around Y to both in the viewer. The showroom approximates AC materials under its own lights.
- [garageparts.py](../src/app/garageparts.py) appends the same GLB geometry to every visual LOD named
  in `lods.ini`. Original animated nodes, skinned meshes and the collision hull stay intact. The wings
  mount above the factory spoiler. No automatic fit or collision extension is assumed.
- [garagephysics.py](../src/app/garagephysics.py) calculates preview and export from the same stock data.
  Changing a part replaces the previous selection. It never compounds an earlier modification.

## Physics reference

The dry mass includes the driver. Each bolt-on has a design mass and a centre in model coordinates.
The offset to the new centre of gravity is the mass-weighted sum of part positions relative to the original
centre, divided by the new total mass. Its longitudinal component divided by the wheelbase updates
`CG_LOCATION`, the static fraction measured from the rear axle. Wheel loads also depend on fuel, suspension
and attitude. The inertia box uses the parallel-axis theorem with thin plates for the parts. The original
graphics offset, suspension heights and aero coordinates move with the changed reference frame.

At 150 km/h in still air of density 1.2 kg/m³ each added surface contributes
`0.5 × density × speed² × span × chord × coefficient` newtons, with speed in m/s.
The same span, exposed chord and constant CL/CD tables go into AC's v3 wings. These are engineering
estimates at neutral pitch. They have no wind-tunnel calibration, stall, ground-effect or damage curves.

| Part | Mass (kg) | Span × exposed chord (m) | CL | CD |
|---|---:|---:|---:|---:|
| Club | 2.4 | 1.64 × 0.07 | 0.49 | 0.09 |
| Race | 3.2 | 1.74 × 0.14 | 0.65 | 0.14 |
| Sport | 4.0 | 1.38 × 0.20 | 0.52 | 0.12 |
| GT | 5.8 | 1.54 × 0.26 | 0.82 | 0.18 |

For example, Race + GT adds 9.0 kg, 506.9 N of downforce and 110.6 N of drag under those conditions.
CSP's `ac.getCarPhysics(0).wings` on the rolling car reports area-weighted CL/CD values of
0.158340/0.034104 and 0.328328/0.072072 for those surfaces. The predicted forces use the reference
air density above. They vary with weather in AC.
The stock E30 reports 1,275 kg in AC and the fitted car reports 1,284 kg.

The ideal gear limit in km/h is `rpm × 2π × rear radius × 0.06 / (gear × final drive)`.
The displayed AC estimate scales it by 0.991, calibrated against CSP's `ac.getCarMaxSpeedWithGear`
on the original E30 tyres with the 3.15 and 3.73 ratios and checked separately with the 2.93 ratio.
Power, drag and tyre slip affect achievable speed. The engine and gear set are unchanged.

## Local export

Wheel sizing, compound selection, brake swaps and tuning offer a choice at export. Each dialog starts with
**Visuals only**. The server validates the visual edits and writes the same KN5 meshes and textures
with the original car's complete physics data and specification card values. Visual tyre dimensions
and offset can therefore differ from the simulated contact points. The recipe records `visualOnly`
and omits the compound and any change to the final drive. The draft keeps all selections.

**Visuals and physics** also applies the experimental adjustments described above. Requests from
older clients without `exportMode` retain the existing physics behavior and variant IDs. Changes
with no effect on physics, such as a new paint colour or rim design, export directly.

Export requires AC to be closed. The server validates the selections, copies the original car and one
skin into a temporary directory, remaps FMOD events, writes and re-reads the physics, then publishes
the car by renaming the completed directory. Packed cars use [acd.py](https://github.com/philippkosarev/acd.py).
Paint alone keeps the original physics data. The ID is `m2l_e30_<digest>` for the E30 or
`m2l_paint_<digest>` for other cars and depends on the source, parts, paint, skin, physics and assets.
An identical export reuses a matching copy. A changed or unrelated destination is left untouched.
The `map2lap_garage.json` receipt separates installed variants under Edited from the cars under Original.
Each tab remembers its last car. Export switches to Edited and selects the installed car.
Deleting a copy requires confirmation and AC to be closed. The server checks its folder, receipt,
content fingerprint and skin list before removing it. The original car and its draft stay in place.

## Blender sources

Run `blender -b -t 4 --python-exit-code 1 --python tools/garage_parts.py` from the project root.
The [source script](../tools/garage_parts.py) writes the four GLBs, then spaces their collections
apart for viewing in the local `assets/garage/E30.blend`. Clear the display translations before
exporting edits from Blender. Width, height and depth here include stays, fasteners and endplates.

| Game asset | Width × height × depth (m) | Triangles | Bytes |
|---|---:|---:|---:|
| [Club splitter](../assets/garage/club.glb) | 1.640 × 0.019 × 0.454 | 432 | 26,068 |
| [Race splitter](../assets/garage/race.glb) | 1.740 × 0.227 × 0.524 | 1,104 | 67,136 |
| [Sport wing](../assets/garage/sport.glb) | 1.392 × 0.304 × 0.270 | 1,828 | 107,552 |
| [GT wing](../assets/garage/gt.glb) | 1.552 × 0.443 × 0.356 | 1,796 | 107,028 |

The contours follow the installed E30. The finishes, dimensions and fittings are original design choices.
The [E30/E36 splitter](https://mtuning.pl/product-eng-3636-Splitter-BMW-E36-E30-Front.html) and
[APR wing for a WRX](https://shop.aprperformance.com/products/subaru-wrx-60-5-gtc-200-wing-2022-2023)
give visual and scale references only. Neither manufacturer supplies the simulated coefficients.
