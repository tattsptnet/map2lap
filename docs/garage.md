# Garage

The Garage reads the locally installed Assetto Corsa cars. Original cars can be painted independently
of tuning support. Only the original `bmw_m3_e30` has mounting points and a tuning profile.
Each new kit needs its own measurements, supported data layout and in-game check.
Map2Lap ships the four original add-ons below. The base car, textures, sounds and physics stay local.
The Showroom uses the same assembled overview and exploded inspector for every car.
Customize groups painted panels under Body and the wheel assemblies under Wheels. The Body panels
and Part selectors share their selection with the 3D picker in both assembled and exploded views.
A click opens the corresponding body, wheel or brake controls. Suspension hardware opens in Body. The largest panels stay
individually selectable alongside an expandable group of small pieces. Suspension groups setup controls by axle.
Each component can expose donor choices and fixed values. The suspension source in Stance
sets both axles and preserves alignment, ride height adjustments and colours. Tuning and vehicle
analysis require a tuning profile.

## Stock suspension

[garagesuspension.py](../src/app/garagesuspension.py) reads each axle from `suspensions.ini`.
The original car supplies the nominal suspension geometry. Rod length affects ride height and the toe offset is a
steering linkage length. Neither determines the corresponding loaded measurement by itself.
The optional central heave spring and damper have independent values and controls.

Adjustable settings require a matching section in `setup.ini` with increasing limits and a positive
step. Camber, toe, springs and dampers can have separate left and right controls. Anti-roll bars
and central heave controls apply per axle.

### Stance

Each axle has its own ride height change (±80 mm) and estimated resting angles per wheel.
Positive height raises the body. Negative camber tilts the top inwards. Positive toe turns the
leading edge outwards. A solid axle offers height only. Independent suspensions with complete
geometry offer camber targets up to ±30° and toe targets up to ±5°. These bounds describe
the editor range. Available travel, clearance and useful angles depend on the car.

[GarageRates.tsx](../ui/src/components/GarageRates.tsx) estimates static compression from the dry
sprung mass, selected springs, packers and stops. Subtracting the edited rod length gives the
hub's vertical displacement from the design position. [suspensionGeometry.ts](../ui/src/components/suspensionGeometry.ts)
solves for its other two coordinates and the orientation of the upright. A double wishbone
keeps five link lengths fixed. A strut keeps the two lower links and tie rod at fixed lengths
and lets the tower slide along the strut axis. Wheel offset moves the hub relative to the mounts.

The draft stores selected resting angles under each axle's `target`. Changing height, offset
or spring settings solves the steering linkage again for the chosen toe, then compensates
for the resulting camber. Selecting zero fixes that target too. Align to stock selects both
calculated factory angles. Reset clears the targets and the height change. Other fields,
including edits in older drafts without targets, keep their original relative corrections.
The physical corrections can be larger than the requested angles. For example, a raised axle
at +12° needs a −42° correction to reach −30°. The solver rejects folded or singular linkages.
An unresolved target displays a dash and blocks export and draft measurement until corrected.
The test bench records AC's actual wheel readings, including fuel load and dynamic effects.

[garageStance.ts](../ui/src/editor/scene/garageStance.ts) applies a rigid transform about each hub
after the spin transform. The caliper follows alignment without spinning. The showroom rests each
axle on the lowest tyre shoulder and samples body vertices in the transformed tyre frame to warn
about possible overlaps. This check can miss broad triangles, steering lock and suspension movement.

Both export modes set the static KN5 wheel and upright frames using `visualStance`, the change
from the calculated original pose. The original mesh already has its own alignment.
AC animates the wheels from the
suspension during a session, so Visuals only retains stock alignment and ride height while driving.
Visuals and physics also writes the corrections in `stance` to the copy's `suspensions.ini`. Height changes
`ROD_LENGTH` for the load-bearing springs, including the central spring when fitted. Camber changes
`STATIC_CAMBER`. Toe changes `TOE_OUT` by the difference in steering link lengths after rotating
the outer joint about the projected steering axis at its height. This is a geometric approximation.
The exported copy drops only the matching `setup.ini` adjusters for a changed rod length,
camber or toe so the original click ranges cannot clamp these settings. The unedited axle
and other controls retain their factory adjustments.

### Suspension kits and individual components

[garagerates.py](../src/app/garagerates.py) reads the installed suspension rates and symmetric
setup steps on demand. Each axle choice records the local source and either AC click indices
or normalised positions in `tune`. A component with several fields can use both, one per field.
Native sliders insert the factory point without changing the saved click indices. Fine tune
uses the full range and is the default for components with a fixed AC value. Restoring a field
returns it to the fitted source value. Resetting an axle returns its components to the recipient.

[garagetuning.py](../src/app/garagetuning.py) derives the ranges and three profiles from dry
sprung axle mass, linearised fitted rates, installed travel and lift. The ride frequency and
damping targets approximate quartiles of the installed AC catalogue. They are tuning choices.
The ranges retain factory values and all native clicks, even where an extreme ride height
would leave insufficient travel. The load check reports such conflicts.

For the suggestions, the rates endpoint fits the selected compound and sizes in the same
order as the physics export. With sufficient AC data it estimates longitudinal load transfer
at ±1 g using the wheelbase and the centre of gravity height inferred from tyre radii,
`BASEY` and ride height. This reference case helps reserve bump and rebound travel.
Fast damping also accounts for the unsprung mass and the fitted tyre's vertical `RATE`
and `DAMP`. Missing inputs leave the dry profiles in place. These refinements preserve
the manual slider ranges and therefore the meaning of saved positions.

[suspensionTuning.ts](../ui/src/components/suspensionTuning.ts) applies a profile once to both
axles in Stance or to the selected axle in Setup. It retains each source and compensates for
the spring-dependent scaling of donor dampers. The result is a normal editable draft.
Height and alignment targets remain independent. Export and bench resolve positions from
the same recipient and source data as the preview, before edits to other components.

The first fit scales rates by the ratio of recipient to donor sprung axle mass. The dry
calculation uses `TOTALMASS` less the unsprung masses, then splits that result by `CG_LOCATION`.
The [AC physics reference](https://www.scribd.com/document/840676582/Assetto-Corsa-Physics-Pipeline-0-1)
describes the hub mass conventions. DWB uses each hub, STRUT assigns 80% of each hub to
unsprung mass and AXLE specifies the complete beam. A central spring replaces the wheel
spring only on an axle with zero wheel rate. Where the axle has both, Heave controls the parallel
central spring and damper independently. The recipient retains its layout and attachment points.

With native spring clicks, the softest recipient setting defines the floor for donor springs.
For fixed wheel springs without central hardware the Garage allows softer values if both packer
range and compression stroke are known. The double-load check below must fit within the lesser
of the stock packer range and the compression stroke after lowering. If the stock spring already
uses this allowance, it remains the minimum. Otherwise, for requested extra deflection `x` over
stock and available reserve `r`, the fitted extra deflection is `r × x / (r + x)`. This tuning
rule preserves the order of soft donors as they approach the available stroke. Unknown travel
and central hardware retain the factory floor. With a positive bump stop rate, the wheel spring ceiling is the higher of the stiffest native setting and the stock spring plus the
stop working in parallel. These bounds are tuning choices. A single scale preserves the spacing of
the donor clicks where possible. If the range is too wide, the clicks map linearly between bounds.
Progression follows the fitted factory rate. For example, mass scaling alone takes the front M3 E30
spring down to 3.49 N/mm on the Abarth 595 SS. The fitted rate is about 10.71 N/mm with
the front lowered by 12 mm, compared with the original 13 N/mm.

Each donor damper coefficient scales with `sqrt(mass ratio × fitted rate / donor spring rate)`.
The catalogue pairs each damper with the factory spring from the same donor. The panel and export
correct for the selected spring and click, including a different spring source. This approximates
the donor damping ratio in a linear model. Fast transition speeds stay in m/s. Anti-roll bars
follow the sprung mass ratio. An explicit zero bar rate disables the bar.

Travel maps the longest donor packer setting to the recipient’s maximum, capped at the positive
compression stroke from `ROD_LENGTH + BUMPSTOP_UP`. Lowering the car shortens that cap.
Bump stop rates scale with mass and use the native support floor for positive ranges.
Mechanical limits stay with the recipient. Ambiguous source values are omitted individually.

[Static suspension deflection](../ui/src/components/suspensionLoad.ts) accounts for the central
spring shared across both sides, packer engagement and the stock compression and rebound limits.
The standing wheel alignment uses the change in static sag with the selected lift.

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
Body lists Suspension when the car has separately paintable hardware. The inspector can isolate
selected components, axles and individual pieces even when they are hidden behind a wheel.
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

Body decals and lettering are separate entries in the same ordered list. Each stores the clicked
region, point, normal and horizontal axis in the original car coordinates. The longest side is
measured in millimetres. [garageBodyDecals.ts](../ui/src/editor/scene/garageBodyDecals.ts) projects
one texture across all front-facing paint and exterior carbon in the projection box. Each fragment
follows its own piece in exploded view and picks the same entry when clicked.
A new decal or one picked up for moving projects at the pointer. Clicking stores its pose and ends
the preview. The decal stays selected for changes to size, rotation or lettering.
An unplaced design reuses its preview texture on the first click and stays out of the draft until then.
The letter and emblem controls share the sidewall artwork. [garagebodydecals.py](../src/app/garagebodydecals.py)
renders the preview PNG and the matching DDS for AC. The writer clips rigid triangles to a shallow
projection box, preserves their parent and attaches an alpha-tested print above the paint.
Lower detail models reuse paint's nearest-surface mapping to find printable faces and can omit a missing panel.
Paint resets preserve decals. Clearing the draft or restoring a saved car resets both.

[garagepaint.py](../src/app/garagepaint.py) identifies candidate paint materials from shader bindings,
texture names and material labels. Regions refer to index ranges in the same piece order as the inspector.
Geometry can distinguish a roof within a welded shell or a painted mirror cap on a door. These are
estimates and the available regions depend on the car. Whole body excludes wheels, suspension, grille inserts and separate carbon parts.
The showroom manifest gives each batch its first region ID in `paintStart`. Tyre IDs follow the original body
and rim IDs. Additional rim labels such as Cerchione follow the tyre IDs, then named suspension,
inferred suspension links, dedicated exterior carbon surfaces and grille pieces. This order keeps existing drafts valid.

[garagepanels.py](../src/app/garagepanels.py) subdivides welded body shells along UV seams, shading
breaks and sharp folds. Smooth mirrored UVs at the centreline stay together. Small bevels follow
their longest contact with a larger sheet. The roof estimate seeds a minimum cut along nearby
mesh edges. Crossing the diagonal of a flat quad costs more than following the gutter. A panel
gap drawn only into the skin supplies no geometric boundary. Livery coverage changes the finish
independently of these selections.

Additional patches have explicit IDs after the existing detail IDs. Their parent ID carries
colours from drafts and receipts without `panelVersion`. Where an entire sheet is now roof,
two legacy ranges can be paired for one selection. The inspector still moves the same rigid
piece. Showroom and KN5 export share the partition and its original triangle ordering.

Every remaining connected piece outside the brake controls receives a colour region in `details`.
Its `detailStart` follows the original paint IDs, including on shared draws split into wheel and hub sections.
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
The diffuse layer above a detail weave retains its decals and shading. Enabling **Paint over livery**
on a separate carbon part applies ordinary paint, including the selected flake size. The export
suppresses matching carbon normal maps so the weave also disappears from reflections.
Switching it off restores the original weave with the selected colour. On a shared painted shell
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
saved donor choices. Enter or leaving the list accepts the preview and commits the rim paint
reset or default compound once. Escape restores the previous choice.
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

Reset paint in Body clears colours, sidewall artwork and custom caps while retaining rim models, axle sizes,
treads, compound and tuning. On Original, Clear draft removes all local paint and tuning changes for
the selected car, including a paint draft hidden by selecting another livery. The selected livery,
colour presets, bench results and installed variants remain available. Reset car on an edited build
restores the selected variant’s last saved livery, paint, parts and tuning in the working copy.
It clears only that variant’s local edits and leaves the installed car untouched.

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

For imported compounds the Garage first fits the donor's original tyre curve to the final
width of each axle. It then multiplies each available reference force `FZ0` once by the finished
car's `TOTALMASS` divided by the donor's `TOTALMASS`. This includes any installed kit in the
exported mass. When widths match, only the mass adjustment applies. AC still computes
instantaneous wheel loads. Mass normalization preserves the donor's grip coefficients, load
exponents, stiffness and thermal data. It does not calibrate handling for the receiving suspension
or weight distribution.

The Tread sliders read the fitted pair through `tyre-values`. A `tyreSetup` entry stores only
the manually set fields per axle. The physics export writes these absolute values after fitting
width and mass, before the headless bench isolates the selected compound. Resetting a field
restores automatic fitting. Changing compounds clears both axles' overrides. Visual exports
omit the overrides and keep the original tyre physics. Gearing suggestions use the edited
`DX_REF` for each driven axle in their static traction estimate.

### Wheel size

[garagesize.py](../src/app/garagesize.py) reads nominal tyre dimensions from the default compound.
AC's Kunos flange diameter includes an extra inch. The size label uses the nominal bead diameter
and rounds the calculated aspect ratio to the nearest percent. Each axle stores its own changes from
stock. Changing the rim diameter leaves the rolling diameter alone. Width scales the tyre and rim
barrel about the tyre midplane. Positive offset moves them inboard. Both edits keep the rim centre,
bolts and cap at the hub. The spokes blend into the displaced barrel outside the brake area.
Hardware inside the barrel sets the protected radius, limited to 50–85% of the lip radius to
cover the bolt circle and leave space for the transition. Large offsets can visibly bend short spokes.

The width slider ends at 445 mm for both axles, using the nominal width of the selected
local compound. A 135 mm tyre can gain 310 mm, while a 432 mm tyre can gain 13 mm.
The Garage uses 1 mm steps when 5 mm steps cannot reach the endpoint. Narrowing remains
limited to 100 mm and half of the smaller of the nominal and model widths. When a different
compound or an older draft would exceed 445 mm, the editable width is limited to 445 mm.
On physics export, wider alternative compounds also stop there. A larger original width
can be retained. Static clearance warnings do not prevent export. The load response has
its own limits described below.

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
load response separately for each axle. Each curve uses the tyre width it came with as the
reference. For a local tyre this is its original width. A donor tyre uses its own original width
even when the recipient's width slider is untouched. For example, fitting a 235 mm donor tyre
to a 135 mm car that was widened to 235 mm preserves the donor's width response exactly.
Visuals only keeps the original physics files. A temporary bench build uses the same calculation
as the normal physics export.

The estimate uses the [AC load formula](https://www.scribd.com/document/697530032/Assetto-Corsa-Modding-Manual-3-0-0-33revd).
At wheel load Fz the lateral coefficient is `DY_REF × (Fz / FZ0)^(LS_EXPY − 1)`, with X for
longitudinal grip. At a different load the same width edit can have a different effect.

To reproduce the coefficients, pair narrow and wide axles of the same original car and compound
with matching names, short names, temperature and wear curves, DX_REF and DY_REF. Count each
pair of (width, FZ0, LS_EXPX, LS_EXPY) tuples once. For the 62 road pairs, divide the change
in each of ln(FZ0), LS_EXPX and LS_EXPY by ln(wide width / narrow width) and take the three
medians. Multiply these slopes by ln(fitted width / source width), limited in magnitude to
ln(345 / 185), the largest width ratio among matched tyres on the same axle position across
cars. A tighter bound applies if either load exponent would leave the interval from 0 to 1.
For tyres more load sensitive than the sample median, scale the ln(FZ0)
change by the median of (1 − LS_EXPY) over both axles divided by the tyre's own (1 − LS_EXPY).
This bounds the contribution of the reference load on unusual tyres. Size shows when the estimate
reaches its limit. The actual WIDTH field and mesh continue to follow the slider.

To check the transfer across cars, compare front to front or rear to rear using the same matching
fields. For each distinct narrow/wide curve pair evaluate both at the geometric mean of their
reference loads. The table shows mean absolute log errors multiplied by 100 for longitudinal
and lateral coefficients, comparing the original narrow curve with the width-adjusted prediction
of the wide curve. The 178-car sample has 163 supported compound pairs across 99 cars.

| Compound name | Comparisons | Unchanged X / Y | Width estimate X / Y |
|---|---:|---:|---:|
| Street | 636 | 2.32 / 3.87 | 1.16 / 1.97 |
| Semislicks | 258 | 2.01 / 3.21 | 1.03 / 1.66 |
| Semislick | 9 | 2.14 / 3.59 | 0.67 / 1.16 |
| Hypercar road | 19 | 0.96 / 1.58 | 0.50 / 0.83 |
| Names starting with Slick | 70 | 0.47 / 0.56 | 0.50 / 0.59 |

Slicks retain their original load response because this estimate increases both errors.
Other unsupported names lack enough comparable curves or show inconsistent results.
The comparison reuses tyres across pairs and cannot isolate width from axle tuning or car
mass. In every calibration pair the wider tyre was at the rear. The Abarth 595 SS Street V
has only one original width at 135 mm, below the calibration sample's 175 mm minimum.
Applying the general curve to that tyre is an extrapolation even within the observed width
ratios. For example, at 1600 N wheel load the formula predicts a longitudinal force of
1673 N at 135 mm and 1793 N at 235 mm before temperature, slip and other AC effects.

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
a missing barrel or inseparable brakes cannot be fitted.

The fit measures the original rotor face, using remaining wheel and upright hardware when
there is no separate disc. The inner half of the fitted rim allows 0.5 mm of clearance
where the model has room. A recessed centre moves outwards and compresses axially
if needed to stay within the outer envelope. The adjustment fades across the spokes so both
beads remain seated. Sharp rims, blurred rims and cap seats use the same adjustment. The
fit uses the original rotor. Check caliper clearance and replacement brake sets visually.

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
  Save or Export installs a persistent copy. The test bench can run the current draft in a
  separate session copy without saving.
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
the car on track. The plot overlays the original, donor and tuned maps. The Factory row
reports peaks from the selected engine’s unmodified catalogue curves in `ui/ui_car.json`
where available. The chart and catalogue do not measure power at the wheels.

An engine selection stores a local source ID and optional torque percentages, RPM limit,
wastegate percentage and clutch choice. Percentages apply to the source. A point override
replaces the global scale at that RPM. The zero and negative RPM rows keep their original
values. The editor allows 50–300% torque and bounds the rev limit by the original curve and
damage threshold, always retaining the manufacturer's limiter as an option. A single
wastegate scale (50–150%) preserves the relative settings of multiple turbo sections and respects
their individual maximum boost values. The controller files remain active.

A swap transfers the selected `engine.ini`, base map, throttle and coast tables and turbo
controllers. Sound, meshes, mass, gear ratios and hybrid hardware stay with the recipient.
The engine's clutch shortcut fits the corresponding donor capacity. A separate clutch selection in Transmission can override it.
The clutch warning compares the peak base map value to `CLUTCH.MAX_TORQUE`, so additional
boost or electrical torque can cause slip even in the absence of a warning.

Changing the rev limit scales the recipient's automatic shift thresholds by the ratio of
rev limits. This is an experimental adaptation. A swap or a changed limit removes the
recipient's engine limiter setup override from the copy. Engine edits also clear stale
factory performance claims and display curves in the exported car's UI card.

## Transmission

[garagetransmission.py](../src/app/garagetransmission.py) reads the original car's
`drivetrain.ini` alongside its engine curves. Engine, gearbox, drive layout and clutch capacity
are independent choices. Selecting another gearbox replaces all forward ratios,
reverse, final drive, inertia, shifter support, shift times and the associated assist
profiles. A gearbox swap preserves the current driven axles and differential.

The Drive tab combines layout and differential adjustments. Selecting the original
layout restores the recipient's differential. For a different layout the Garage
prefers a matching engine donor, then a matching gearbox donor. Otherwise it uses
the first compatible installed source, favouring a conventional AWD differential
with an adjustable split over a coupling. The saved source ID keeps that choice
stable when other cars are installed. Reset drive preserves the gearbox and clutch.

A separate `driveSource` replaces `TRACTION.TYPE`, the differential sections and the
associated single-lock and AWD controllers. A missing referenced table disqualifies
only the drive source. Controller tables use isolated filenames in the copy.
FWD and RWD use a single differential. AWD exposes front torque share and three
differentials. AWD2 uses a centre coupling with ramp and maximum torque.
Changing drive source resets differential overrides. The recipient retains mass,
tyre dimensions, electronic brake-based differential control and hybrid hardware.

The physics export applies the engine first. Automatic shift points follow the selected
limiter, using the gearbox donor's limiter as the reference when replacing its shift
map. Manually entered RPM values stay fixed until reset.

A separate `clutchSource` reads only `CLUTCH.MAX_TORQUE` from the chosen local car.
The manual Nm setting overrides that value. Changing clutch source clears the
manual override. Gearbox changes preserve both the clutch source and the manual
setting. Older builds with the engine clutch shortcut show that engine's donor
as the current clutch source. The staged copy drops conflicting setup
sections for replaced gears, final drive and individual differential adjustments.
The receipt stores both sources and overrides so an edited car can be reopened.

The chart uses the unloaded driven tyre circumference (rear for AWD), engine limit,
individual gear ratios and final drive. It shows theoretical speed in each gear at
the limiter. Actual speeds depend on slip, rolling radius, available power and drag.

[Auto Tune Gearing](../ui/src/components/gearTune.ts) compares lower gear ratios for the
0–100 and 80–160 acceleration ranges. It retains the highest ratio by gear number and
the final drive. The search uses the tuned base torque map, clutch capacity, gear limits,
inertia, tyre diameter, static grip when available and shift points. The automatic shift
map is a reference for the calculation. Switching Auto Tune on immediately sets normal
gear ratios for both manual and automatic driving when the comparison finds a gain.
The browser remembers the previous ratios per car. Switching off restores them while
the gearbox source and fitted ratios still match the recommendation. Manually changing
a gear leaves the edited ratios in control. The comparison omits dynamic load transfer, drag,
boost control and hybrid deployment. Validate a proposal on the AC test bench.

## Driver controls

[garagecontrols.py](../src/app/garagecontrols.py) writes optional driver controls after fitting
the motor and gearbox. Original uses the recipient’s electronics and Donor uses the
chosen engine’s car. A motor swap selects the new donor’s available aids and drops
the previous motor’s sources. An older independent source appears as On and keeps its
original settings when switched off and back on.

For a new retrofit, On installs a standalone aid. The receipt stores `true` for that aid in place of
a local source ID. This also works when the car has no `electronics.ini`. The presets
use the most common single-threshold configurations in the stock AC cars. TC uses
10% slip at 180 Hz from 30 km/h. ABS uses 11% at 250 Hz. A motor swap preserves
these independent settings. Explicitly fitting engine donor aids replaces them.

The installed `electronics.ini` supplies presence, base slip, rate, TC minimum speed and a
local curve when specified. The copy enables the selected aid, isolates its curve under a new
name and preserves unrelated sections. ABS and ABS_V2 are mutually exclusive in the
copy. ABS_V2 retains the donor’s channel count. An explicit Off sets both `PRESENT`
and `ACTIVE` to zero in the copy while the recipe retains the selected source.
AC session settings can also affect the available assists.

Per-assist setup can override the control rate in Hz and, for TC, the activation
speed in km/h. These keep the source’s adjustable levels. A fixed slip threshold
clears the curve reference and sets `SLIP_RATIO_LIMIT` as a fraction (8% becomes
0.08). Resetting setup recovers the source curve. The rate and slip ranges reflect
the installed AC data, with TC speed adjustable down to zero for launch experiments.
Changing source discards the previous aid’s overrides.

The original pedal maps follow the engine. A custom curve fixes the output at half pedal
and samples a power function through zero and full throttle in 10% pedal increments.
Both throttle tables use that curve on engines with a second RPM-dependent response.
This changes part-throttle control and leaves the full-pedal torque curve intact.

Each forward gear can scale the tuned base map, including individual RPM edits. Gearbox
changes clear these limits. Any percentage below 100 requires active
[CSP extended car physics](https://cup.acstuff.club/docs/csp/cars/enabling-extended-physics).
The exported [physics script](https://cup.acstuff.club/docs/csp/cars/physics-scripts)
reads the fitted `power.lut` every physics step. The physics gear index starts at 2 for
first gear. Reverse, neutral and unrestricted gears release the torque override. Boost and
hybrid assistance are separate from base torque. The exporter refuses to overwrite an existing
physics script. Removing the limits restores the original physics header on the next save.

## Test bench

The Garage launches a solo offline Practice on the installed Kunos `ks_drag/drag2000`
layout. Stock, saved and draft cars use dry weather at 13:00, zero wind,
20 °C air, 26 °C road and Optimum grip. The temporary Play session restores `race.ini`
on exit. Build tests the current draft or installed variant. Stock uses the original car data,
even when it has its own local draft. The browser keeps the latest completed result per model,
test and driving mode. Stock results are shared by all builds of the original. A build result
must match the installed receipt revision and any unsaved settings.

An optional `build` on `POST /api/garage/bench/start` uses the Garage exporter with an
explicit `physics` or `visual` export mode and the original model and skin as inputs.
Save and replace directives are rejected. Only AC and the session controller use the
temporary car ID, which also keys the packed data and sound bank. POST and GET keep the
selected car ID. The session copy stays out of the Garage list and build numbering.
Before handing off to Play the launcher cleans up failed exports. Afterwards the
detached session cleanup restores the previous session and removes the temporary car
even without browser polling. A changed receipt or changed files prevent deletion.

Auto uses CSP headless Practice from build 3465 (0.2.11). A private car copy
runs [physics.lua](../src/acapp/Map2LapBench/physics.lua) and the shared
[bench driver](../src/acapp/Map2LapBench/Map2LapBench.lua) with extended physics.
An existing per-gear torque script runs first. Headless AC can reselect Street after
loading the default compound, so only the selected tyre pair and its thermal sections
are offered in this copy. The session owns a temporary override in CSP's
`cfg/extension/general.ini`. Cleanup removes the marked block and retains unrelated edits.
The [ACP plugin](ac-plugins.md) verifies a single-use token before enabling inputs,
drains physics frames and closes Practice on completion, cancellation or timeout.

Manual and older CSP builds use the visible Lua app with CSP Lua apps enabled.
Both paths require a matching solo Practice, a driving mode and a measurement.
The selection uses
`POST /api/garage/bench/start` so older servers reject it. The original
`POST /api/garage/bench` defaults to an automatic full run.

| Test | Target | Required measurement |
|---|---:|---|
| 0–100 + braking (`full`) | 100 km/h | 0–100 km/h time and 80–0 km/h distance |
| 0–100 | 100 km/h | Time from rest to 100 km/h |
| 40–80 | 80 km/h | Time between the two upward speed crossings |
| 0–200 | 200 km/h | Time from rest to 200 km/h |
| 80–160 | 160 km/h | Time between the two upward speed crossings |
| 80–0 | 90 km/h | Distance under braking from 80 km/h to rest |

Both modes enter Practice and close AC after the measurement. Manual never obtains
a controls override. The driver accelerates to the target, then for 0–100 + braking or 80–0
applies the brake above 80 km/h and holds it until the car stops. The acceleration-only
tests end immediately at the target in Manual. Auto holds steering straight and brakes
to rest in every test. In headless mode it writes the pedal and gear inputs on the
car physics thread. Visible Auto uses `ac.overrideCarControls(0)`. AC's configured
assists remain in effect. Cancel run stops either mode. Esc and pause also cancel
visible tests. Errors appear once as a Garage toast when the run finishes.

Headless Auto guides the body along the horizontal launch line. A lateral force at
the centre of mass and a yaw torque resist sideways movement and rotation. The guide
leaves longitudinal and vertical motion, pitch, roll, steering inputs and wheel speeds
free. AC still computes tyre forces and suspension travel. A guided time measures
straight-line performance and cannot establish stability in free driving.

On the 2 km layout the car must reach its target within 1,500 m of launch and stop
by 1,900 m when braking is required. Auto also allows at most 60 s to accelerate and
15 s to stop. A slow or short-geared car can run out of distance before reaching 200 km/h.
The bench rejects the run without extrapolating a time.

The automatic driver feeds in the clutch over half a second and raises throttle by two full
pedal travels per second. When AC's driven-wheel speed exceeds road speed by more
than the greater of 4 km/h and 15% of road speed, throttle decreases by five pedal
travels per second. The gearbox's `AUTO_SHIFTER.UP` sets the shift point. If absent
or at or above the rev limit, the driver uses 95% of the limiter RPM. AC handles
shifts when its automatic shifting assist is active. Otherwise the script holds
the clutch open and throttle closed through `CHANGE_UP_TIME` and until
`engagedGear` confirms the next ratio. `gear` can already indicate the next
selection while the gearbox is still in neutral.

[garagebench.py](../src/app/garagebench.py) uses the timestamps of distinct live
physics snapshots. Headless uses accumulated physics step time and records each tick.
Visible sessions sample the car timestamp on each graphics update. The speed chart retains
fewer samples for long runs.

- Live telemetry uses AC's throttle and brake fractions, longitudinal acceleration
  in g, boost in bar for turbo cars and tyre core temperatures in °C. The last
  temperatures remain visible with the result. Clutch slip is the absolute RPM
  difference between the engine and gearbox input. Convert drivetrain angular
  velocity with the current final drive, gear ratio and 30/π. Both speeds must
  come from the same CSP snapshot because the physics tick can be ahead of it.
  Neutral, an open clutch or missing gearbox telemetry leaves the reading blank.
- The four signed longitudinal slip ratios come from AC. Positive indicates wheelspin
  and negative indicates slower wheel rotation under braking. Below 5 km/h the ratio
  becomes unstable near rest, so those samples are excluded. Peak slip retains the
  signed value with greatest magnitude per wheel, including the automatic stop.
  TC and ABS interventions remain visible for half a second between polls. The result
  records whether each aid intervened at any point in the run.
- Live readings show wheel loads in N, camber and toe-in in degrees, and
  suspension travel in mm. A second at rest and the first frame reaching 100 km/h
  each capture all four corners. Positive toe-in is the opposite of the Garage toe-out edit.
- The last stationary sample before moving starts both 0–100 and 0–200 km/h. The standing threshold
  is 0.1 km/h to ignore suspension jitter. The 40, 80, 100, 160 and 200 km/h crossings are
  interpolated between consecutive samples.
- At the target the automatic driver lifts off and opens the clutch. Full braking starts after
  250 ms or a speed drop of 5 km/h, whichever comes first. The recorder sums horizontal distances
  between car positions from the downward 80 km/h crossing through to rest.
- A release of the brake before stopping, a collision, a teleport, departure from
  the launch line or excessive yaw invalidates the run. The toast identifies the specific
  trigger. A sampling gap over 250 ms invalidates an unfinished measurement. A gap during
  the automatic stop after a sprint preserves the completed time.
  Only a completed measurement for the selected test can replace a saved result.
- The four wheel speeds are CSP's `angularSpeed` in FL, FR, RL, RR order. The
  driven-wheel speed `poweredWheelsSpeed` is a separate AC speedometer value in km/h.

Launch technique, shifts, setup, assists and tyre temperatures can affect the result.
Use the same settings for each pass and repeat the original to gauge the spread.

## Local export

Wheel sizing, compound selection, brake swaps, suspension changes, engine changes, transmission and tuning offer a choice at export.
Export and Save as start with **Visuals only**. Save asks for an explicit choice because restoring
factory physics can remove a previous engine swap. In visual mode the server validates the visual edits and writes the same KN5 meshes and textures
with the original car's complete physics data and specification card values. Visual tyre dimensions
and offset can therefore differ from the simulated contact points. The recipe records `visualOnly`
and omits the compound, final drive changes, engine edits, transmission edits, driver controls and suspension rates. The original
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
The receipt stores a display number per original car outside the recipe. Save retains that number,
Save as takes the first free one. Older copies receive available numbers in receipt date order
for display in the Garage without rewriting the installed files. The single exported skin appears
as Custom in the Showroom and retains its AC folder ID for driving.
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
An in-place Save returns the edited settings and revision from the staged receipt. Customize
keeps the active view and uses those settings as its new baseline. Compare stock still uses the
original car. Save as selects the new copy in Showroom. Both clear the old variant's browser
draft and leave the original car and its own draft intact.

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
