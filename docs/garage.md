# Garage

The Garage reads the locally installed Assetto Corsa cars. Original cars can be painted independently
of tuning support. Only the original `bmw_m3_e30` has mounting points and a tuning profile.
Each new kit needs its own measurements, supported data layout and in-game check.
Map2Lap ships the four original add-ons below. The base car, textures, sounds and physics stay local.
The Showroom uses the same assembled overview and exploded inspector for every car.
Customize groups painted panels under Body and the wheel assemblies under Wheels. The Body panels
and Part selectors share their selection with the 3D picker in both assembled and exploded views.
A click opens the corresponding body, wheel, brake or suspension controls. The largest panels stay
individually selectable alongside an expandable group of small pieces. Suspension groups setup controls by axle.
Each component can expose donor choices and fixed values. An entire suspension kit sets both
axles. Colour appears only for models with recognised paintable hardware. Tuning and vehicle
analysis require a tuning profile.

## Stock suspension

[garagesuspension.py](../src/app/garagesuspension.py) reads each axle from `suspensions.ini`.
The expandable table under Stance describes the original car, including when a draft changes the wheel offset.
It reports nominal suspension geometry. Rod length affects ride height and the toe offset is a
steering linkage length. Neither determines the corresponding loaded measurement by itself.
The optional central heave spring and damper have independent values and controls.

Setup indicators require a matching section in `setup.ini` with increasing limits and a positive
step. Camber, toe, springs and dampers can have separate left and right controls. Anti-roll bars
and central heave controls apply per axle. A missing indicator means no matching numeric setup
range was found. The table shows a dash for missing or ambiguous values.

### Stance

The per-car draft stores front and rear deltas independently of the livery. Positive height raises the
body, negative camber moves the top of the wheel inwards and positive toe moves the leading edge
outwards. The angles are per wheel. A solid axle offers height only. The limits of 80 mm, 6° of
camber and 1.5° of toe bound the static preview. Actual suspension travel and setup ranges depend
on the car.

[garageStance.ts](../ui/src/editor/scene/garageStance.ts) applies a rigid transform about each hub
after the spin transform. The caliper follows alignment without spinning. The showroom rests each
axle on the lowest tyre shoulder and samples body vertices in the transformed tyre frame to warn
about possible overlaps. This check can miss broad triangles, steering lock and suspension movement.

Both export modes set the static KN5 wheel and upright frames. AC animates the wheels from the
suspension during a session, so Visuals only retains stock alignment and ride height while driving.
Visuals and physics also writes the changes to the copy's `suspensions.ini`. Height changes
`ROD_LENGTH` for the load-bearing springs, including the central spring when fitted. Camber changes
`STATIC_CAMBER`. Toe changes `TOE_OUT` by the difference in steering link lengths after rotating
the outer joint about the projected steering axis at its height. This is a geometric approximation.
The adjustment leaves `setup.ini` intact. Loads, travel and steering geometry affect the resulting angles.

### Suspension kits and individual components

[garagerates.py](../src/app/garagerates.py) reads the installed suspension rates and symmetric
setup steps on demand. A saved axle choice identifies a local source and an optional zero-based
step. Omitting the step retains the source’s factory rate, including rates between setup clicks.
The server recalculates both the preview and the physics export from the local data.

Wheel rate and progressive rate scale by the ratio of recipient to donor sprung axle mass.
This approximates the same stiffness per kg at equal deflection. The dry calculation uses
`TOTALMASS` less the unsprung masses, then splits that result by `CG_LOCATION`.
The [AC physics reference](https://www.scribd.com/document/840676582/Assetto-Corsa-Physics-Pipeline-0-1)
describes the hub mass conventions. DWB uses each hub, STRUT assigns 80% of each hub to
unsprung mass and AXLE specifies the complete beam. A central spring replaces the wheel
spring only on an axle with zero wheel rate. Where the axle has both, Heave controls the parallel central spring and
damper independently. The recipient retains its suspension layout and attachment points.

Dampers and anti-roll bars each have their own source per axle. Their rates use the same
sprung mass ratio as the springs. This preserves force per sprung kg at equal suspension speed
or bar deflection. It does not match damping ratios for mixed spring and damper sources or
compensate for differences in roll geometry. Normal and fast bump and rebound retain their
individual setup steps. The damper switch speeds transfer in m/s without scaling. A zero bar
rate disables the bar, including where a donor setup explicitly allows zero as a step.

Travel takes the packer range in millimetres and the bump stop rate in N/mm. The packer
range transfers as a length, while the rate follows the sprung mass ratio. Mechanical travel
limits stay with the recipient. Ambiguous source values are omitted individually.

A kit sets both axles from the same donor, using the components that both cars support.
It replaces earlier component choices and leaves unmatched components at stock. Individual
choices can then override the kit. Stance and colours remain independent of the kit.
Only the settings transfer. The recipient keeps its own meshes.

The physics copy uses the selected rates in `suspensions.ini`. It omits only the corresponding
controls in `setup.ini` so the original car’s range cannot override the fitted rates.
The user selects steps in the Garage. Weight, spring progression and available travel affect
the resulting loaded height in AC. The static showroom does not simulate spring compression.

### Suspension colours

[garagepaint.py](../src/app/garagepaint.py) identifies rigid spring, damper, anti-roll bar,
arm and hub meshes from the KN5 hierarchy and materials. The selection follows connected
pieces of the original model. A single spring assembly can include a separate damper rod.
An upright supplies the axle directly. Other pieces use their position along the car.
The inspector can isolate the selected pieces even when they are hidden behind a wheel.
On dedicated suspension materials without hardware labels, lateral pieces on one side of one axle
can also identify wishbones. Skinned meshes and brakes stay outside this selection.

Suspension regions follow the existing paint IDs to preserve saved liveries. Both export modes
apply the colours. Lower detail models receive colour only on matching component categories.
For springs represented by an alpha-tested shell, the diffuse alpha preserves the gaps between
windings in the preview and in the exported DDS.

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
The assembled showroom uses the same inspector at zero spread. Each view keeps its own selection,
isolation and hidden parts. Assignments are shared. Opening Customize from a picked piece carries
the hit triangle's paint region across, even on a welded shell with a separate roof region.
It shares the showroom vertices and paint materials. A paint boundary may split a draw while
both sides retain one piece ID. Tread and sidewall triangles follow the source tyre islands.
Centre caps and fitted body parts use their mounted transforms before the assemblies separate.
Switching views animates the offsets and camera together.
The spacing slider, isolated parts and reduced-motion preference use immediate positioning.
The inspector measures each selection along the car's
original axes in millimetres. [garageElevation.ts](../ui/src/editor/scene/garageElevation.ts) uses
the same indices in the original position, so the side view locates an isolated part on the car.

[garageHover.ts](../ui/src/editor/scene/garageHover.ts) tints the triangles a click would select in
Customize and both showroom views. It shares the original vertex positions and keeps a separate index buffer per hovered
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
estimates and the available regions depend on the car. Whole body excludes wheels, suspension, grille inserts and separate carbon parts.
The showroom manifest gives each batch its first region ID in `paintStart`. Tyre IDs follow the original body
and rim IDs. Additional rim labels such as Cerchione follow the tyre IDs, then named suspension,
inferred suspension links, dedicated exterior carbon surfaces and grille pieces. This order keeps existing drafts valid.

Every remaining connected piece outside the brake controls receives a colour region in `details`.
Its `detailStart` follows all existing IDs, including on shared draws split into wheel and hub sections.
These regions stay out of Whole body. They tint diffuse RGB while keeping the original shader,
alpha and normal maps. On the BMW Z4, front and rear grids share a material and four
textured spring sleeves share a mesh with the suspension arms. Each can take its own colour.
Picking skips holes in alpha-tested RGBA8, DXT3 and DXT5 maps using the hit triangle's UV.

For trim and painted brake sets, the showroom and the KN5 writer lift baked shadows and
use the repeating detail texture for grain. Its mean sRGB brightness (`detailMid`) separates
the texture contrast from the dark factory pigment. For example, the Miata dashboard,
handbrake and shift knob all use the same dark leather. The original detail UV scale and
specular mask stay in place. The Garage supplies missing mip levels for repeating detail maps.
For example, the Miata seat repeats its leather texture 70 times. Filtering across the pixel
footprint keeps those pores from flickering at a distance. The tint version in the export recipe distinguishes older copies
with the same colour choices.

Grille inserts come from named rigid meshes or the proportions of opaque plastic and chrome inserts
in the front bumper. The node selection keeps other parts on the same material, such as a cockpit,
out of the paint group. Each connected piece is selectable. Tall narrow bars also form a set of slats.
A grille printed on one surface has no separately selectable bars.

Carbon uses the original weave in the active detail or diffuse map. Preview and export map the mean
thread brightness to the selected colour, preserving highlights, dark gaps, alpha and UV scale.
The diffuse layer above a detail weave retains its decals and shading. On a shared painted shell
such as the F138 skin, the colour selection targets the dominant opaque pigment and preserves
exposed fibres beneath it. Only separate carbon surfaces have their own region IDs.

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

Body selections and colour changes keep the current camera. Selecting a wheel centres the whole tyre
using the hub pivot, rolling radius and current exploded offset, even for a single bolt. A group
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

[garagepaintwrite.py](../src/app/garagepaintwrite.py) splits the selected triangles under their
original parents and projects colours to simpler models by nearest triangle centre of the same surface
type. Extra regions require matching material, shader, diffuse texture and moving assembly.
Skinned pieces keep the bone table and the weights for each retained vertex. When a lamp is split,
the staged copy duplicates its LIGHT and BRAKE bindings in `lights.ini` for the additional names.
A merged panel on a distant car can have a different boundary. [garagecoats.py](../src/app/garagecoats.py)
writes DDS textures and AC shader parameters. New rim finishes cover the original texture by default
so opaque bolt and trim artwork cannot hide their colour. Body paint keeps decals by default.
For solid factory panels such as the Z4 E89 roof, the Garage samples the embedded diffuse map at
the selected triangles’ UVs. If a single opaque colour hides the detail paint, the controls show that
colour and default to painting over it. A replacement skin mask invalidates this detection. An explicit
opt-out in a saved draft remains in effect.
An opaque racing livery can hide the paint until the driver chooses to cover it. Single-map materials
retain the original shading when the texture is kept. The showroom and AC use different lighting and reflection models.

## What goes into a build

- [Garage.tsx](../ui/src/components/Garage.tsx) keeps the selection in this browser. Comparing with stock
  switches both the fitted parts and the figures. Play uses the installed car ID and skin. The
  Garage's track selector in the Play dialog updates the session modes and opponent limit.
  An unsaved draft stays in the browser until Save or Export writes the changes to AC.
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
Power, drag and tyre slip affect achievable speed. A final drive change keeps the engine and
gear set intact. The gearing preview uses the selected engine's rev limit.

## Engines

[garageengine.py](../src/app/garageengine.py) reads local combustion engine maps on demand.
The physics plot uses the positive-speed portion of `power.lut`. At the plotted samples,
metric horsepower equals torque in Nm times angular velocity in radians per second divided
by 735.49875. The line ends at the rev limiter or the end of the data, whichever comes first.
These are base values. Turbo controllers, hybrid assistance and drivetrain losses affect
the car on track. The separate Factory plot reads the original display curves in
`ui/ui_car.json` where available. Neither plot is a dynamometer measurement.

An engine selection stores a local source ID and optional torque percentages, RPM limit,
wastegate percentage and clutch choice. Percentages apply to the source. A point override
replaces the global scale at that RPM. The zero and negative RPM rows keep their original
values. The editor allows 50–150% torque and bounds the rev limit by the original curve and
damage threshold, always retaining the manufacturer's limiter as an option. A single
wastegate scale preserves the relative settings of multiple turbo sections and respects
their individual maximum boost values. The controller files remain active.

A swap transfers the selected `engine.ini`, base map, throttle and coast tables and turbo
controllers. Sound, meshes, mass, gear ratios and hybrid hardware stay with the recipient.
The recipient's clutch capacity stays unless the donor capacity is explicitly selected.
The clutch warning compares the peak base map value to `CLUTCH.MAX_TORQUE`, so additional
boost or electrical torque can cause slip even in the absence of a warning.

Changing the rev limit scales the recipient's automatic shift thresholds by the ratio of
rev limits. This is an experimental adaptation. A swap or a changed limit removes the
recipient's engine limiter setup override from the copy. Engine edits also clear stale
factory performance claims and display curves in the exported car's UI card.

## Local export

Wheel sizing, compound selection, brake swaps, suspension changes, engine changes and tuning offer a choice at export.
Export and Save as start with **Visuals only**. Save asks for an explicit choice because restoring
factory physics can remove a previous engine swap. In visual mode the server validates the visual edits and writes the same KN5 meshes and textures
with the original car's complete physics data and specification card values. Visual tyre dimensions
and offset can therefore differ from the simulated contact points. The recipe records `visualOnly`
and omits the compound, final drive changes, engine edits and suspension rates. The original
car's browser draft keeps all selections.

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

Customize on an installed variant reads the saved settings from its receipt. Paint region IDs
refer to the original geometry. The server checks the original car and selected skin against
the recorded fingerprint before replaying edits on that model. This also applies wheel and
physics changes once, even when a build has been through several exports. Settings omitted by a
visual-only export are unavailable when reopening that copy.

Each variant has its own browser draft. Showroom displays the installed version and Customize
resumes the draft. Save keeps the selected car ID so packed physics and sound events still match
its folder name. The server verifies the receipt revision and installed files before writing and
again before publishing. It stages the replacement in full, moves the previous folder aside and
restores it on a failed rename. If a normal export needs an ID now occupied by an updated build,
it tries a second deterministic ID. Save as always installs a separate copy with a fresh ID.
A successful save clears the variant's browser draft and selects the result. The original car
and its own browser draft stay intact.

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
