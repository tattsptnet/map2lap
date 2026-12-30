# Functional baseline and graphics hand-off

This branch consolidates the installed functional Python source, the Earthfast 138 source used by the local runtime, and the separately validated lane-paint change. It is not a claim that every reported defect is solved on every map. The original MIT licences remain in place.

## Functional changes

- Lane and roundabout source evidence, bounded width allocation and conservative curb handling.
- Grading and junction connectivity guards, bridge and tunnel level preservation, and physical road quality diagnostics.
- Same-level vegetation rejection, junction sign placement checks and building frontage clipping.
- Independent road-network, lateral terrain, junction, kerb and obstacle review; uncertain measurements remain review candidates, not an instruction to flatten roads.
- Exact clipping of lane paint without changing the physical road mesh.
- Automatic updates from upstream disabled to avoid overwriting the fork.

The native Earthfast 138 source includes the MIT-licensed Realism contribution from https://github.com/PaladinGFX/Map2Lap-Realism/commit/0f1586fe1f6c42f737b24c765661f3c2e65ebc24. Native Python extension must be built for the target Python ABI and platform; the local verified runtime used Python 3.14 and Earthfast 138. Optional spline grading is OFF unless explicitly enabled. No LiDAR requirement.

## Validation scope

Local installed motor: 139 regression tests passed, with additional checks for lane allocation, sign placement, dirt material interpretation and cache isolation. Paint-only controlled export: 125 non-paint meshes identical; six unit tests passed. These are local results, not a completed CI run of this branch.

`tools/experimental/` contains map-independent bridge-height feasibility and smoothing algorithms, sign-face filtering and a conservative divided-road median candidate pass. Thirty synthetic tests passed for the bridge and sign primitives. These tools are NOT automatically invoked by the generator; use an isolated copy of output and independent geometry validation before adopting them. Some successful gameplay bridge repairs used exact local fixtures and are deliberately NOT included as a global solution. Likewise, a validated post-export median candidate is not proof of global production behavior. No local routes, coordinates, cached map data, debug captures or private settings are included.

## Graphics-only work

Keep this branch as the functional reference. Make graphical edits on a separate branch. Begin with existing licensed textures and texture generation (e.g. src/scenery/roadtex.py, groundcover.py, facades.py), material parameters and visual-only rendering. Do not edit grading, road widths, lane topology, junctions, bridges, tunnels, curbs, collision meshes, terrain elevations, or object instance placement. Preserve material names that have physical meaning, texture contracts, and collision-vs-visual mesh separation. A/B test the same small scene, verify collision/road vertex and triangle hashes and placement inventories, then assess image quality and performance. A visual change must not be used to conceal a geometric defect.

No graphical modifications are added by this branch.
