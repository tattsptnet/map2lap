# Offline road quality validation

These developer tools inspect the generated collision geometry; Assetto Corsa does not have to run. Use the same checkout and Python environment that built the map, and retain the build files (including the tile editor ZIP archives).

```shell
python tools/validate_track.py TRACK
python tools/validate_area.py TRACK --build-root . --network
python tools/validate_build.py TRACK --build-root . --kn5 /path/to/TRACK.kn5 --both
```

`validate_track` measures a saved route. `validate_area` does not require a route: it scans road collision faces and, with `--network`, samples mapped road centre lines and two interior lane positions at one-metre intervals. `validate_build` combines both checks where applicable, for retained OBJ or an explicit KN5, and can report both stages in one invocation. JSON is written to standard output; exit status 1 means review or partial coverage, not a software error. An area with no route can be checked without inventing a route.

## Interpretation

- Extreme inclines are candidates, not instructions to flatten real terrain. Face orientation and projected area/run filters exclude many retaining walls and numerical slivers.
- Expected road coverage comes from retained mapped feature geometry, independent of surviving collision triangles. Samples outside the built footprint are counted separately. Entirely elevated or underground road features lacking a ground-road width specification now have their mapped centre checked; `centre_only_samples` discloses the lanes that cannot be sampled without inventing a width.
- Level matching distinguishes ground, bridge and tunnel surfaces. Ambiguous level matches (including Auto-Stitch) are not assumed valid. Missing metadata is explicit. Longitudinal steps compare adjacent known samples of one lane, including across tile boundaries; discontinuities across a mapped level change receive a separate review label. At a portal, a one-sample discrepancy between the mapped boundary and the exported mesh is reassigned only if the alternate level has a unique height and is continuous with both immediate neighbours, one of which belongs to that alternate level. Original and resolved heights are recorded in `portal_level_adjustments`.
- Route clearance checks detect intruding collision geometry, including walls, kerbs, vegetation and parked obstacles. The network checks also report overlapping mapped lower-road/deck samples where the distance between their driving surfaces is below 4 m. This is only an upper bound on usable headroom, not a measurement of the actual underside or a certification of clearance. Portal overlaps and map alignment may still require review. Area-wide obstacle checks are not yet implemented. `no_findings` is limited to the enabled checks and never certifies driveability.
- Automated repair belongs in the generator. One rule retains short, inferred covered tunnel crossings when independent mapped road geometry crosses the tunnel and inferred vertical separation supports cover. It preserves the two road elevations and excludes decorative raised caps on newly inferred sections. The span and floor caches are versioned so older solutions are not reused.
- A separate fallback can fit an inferred shallow passenger-car service tunnel (at most 80 m long and 5.5 m wide) under a distinct transverse mapped road. If the ordinary cover rule fails and inferred separation is at least 2.5 m, it may lower the service-road floor by at most 1.5 m with a smooth local transition, retaining both portal heights and the upper road elevation. It requires a 2.8 m internal vault and 0.65 m of cover and rejects excessive grade or insufficient separation. It does not apply to surveyed tunnel profiles or ordinary through-road tunnels, and is not a guarantee of heavy-vehicle clearance.
- Short bridges can consist of multiple map parts. The underpass solver now assembles unbranched chains with two free ends; loops, branches and mixed approach policies are excluded. When a distinct through-road crosses below a short bridge and fine-elevation data does not provide sufficient clearance, a bounded smooth underpass dip may be used if the predicted approach heights cannot accommodate the deck. The existing grade and depth limits apply; this may adjust local road height and must be checked against the exported mesh. It does not imply that every crossing can be repaired, especially at junctions or in dense multilevel geometry.
- The tools are intentionally still advisory. Do not automatically fill every reported gap or merge stacked road surfaces; real road ends, source-map alignment and deliberate structures require different treatment.

## Parked vehicles

Inferred curb parking now requires a two-way road with a reserved parking strip and at least 2.75 m per driving lane. The conservative full-size vehicle footprint must fit between the driving strip and curb, including at bends. Inferred one-way curb parking is omitted because the symmetric lane layout does not encode the side of its parking strip. Mapped parking lots retain their occupancy policy. Street occupancy is capped at 25% (15% when density data is absent); these are deliberately conservative simulation defaults, not observations of real parking use.

No user routes, captures, telemetry, generated tracks or private map data are included in these tools or their synthetic tests.

## AC pavement and roadside clearance

- The AC export regularizes short ripples in the collision terrain inside planned carriageways. It uses symmetric pavement samples at 2 m and 4 m offsets, rejects steep chords and caps each correction at 15 cm. The shared sample halo gives adjacent tiles the same boundary heights. The kerbs and draped markings use that lattice too. Bridge abutments and tunnel portals keep their solved approach heights.
- Shallow overlaps between ground carriageways and standalone building footprints can be recessed while preserving at least 70% of the footprint. The fitted outline is used for both visual and collision geometry. Where an inferred pitched model would enlarge the walls back into the road, the fitted model uses a flat roof.
- Island construction reserves space for the width of entering roads as well as the roads forming the loop. Route clearance uses the width of the mapped ground carriageway to bound the pavement inferred from paint and verge meshes near a junction. This checks both travel lanes without including the width of an adjoining arm.

### Comparing a rebuilt route

Validate both exports with the same validator revision. Use the same saved route, map release and build settings. Choose the regression checks to enforce:

```shell
python tools/compare_road_quality.py baseline.json candidate.json \
  --no-increase road_obstructions off_road_m over_deck_spots route_surface_issues max_g_transition \
  --decrease max_g over_05g_m lanes_over_05g_m
```

The comparison exits with status 1 when an enforced metric worsens or fails to improve as requested. It includes incomplete clearance coverage and surrounding road network findings in the output, together with the validator's review status.

### Portimão V6 verification

The two saved routes were rebuilt with the same map release and scenery settings as their V5 copies. Road surveys and LiDAR sources were disabled and both completed KN5 exports were checked for the absence of AI spline files. The V5 and V6 meshes were all measured with the current validator.

| Route metric | Bom Retiro V5 | Bom Retiro V6 | Lagoa V5 | Lagoa rebuilt |
| --- | ---: | ---: | ---: | ---: |
| Detected intrusions in the checked corridor | 7 | 0 | 1 | 1 |
| Peak centreline acceleration at the 100 km/h test speed | 4.68 g | 1.09 g | 1.54 g | 0.91 g |
| Centreline metres above 0.5 g | 128 | 29 | 81 | 35 |
| Metres with any measured lane above 0.5 g | 336 | 135 | 508 | 271 |
| Metres with sharp transverse edges | 2 | 0 | 0 | 0 |
| Metres without a clearance check | 43 | 64 | 10 | 13 |
| Metres with partial clearance coverage | 87 | 103 | 11.9 | 11.9 |

Both routes had zero detected surface gaps, off-road metres and terrain over the deck. Lagoa kept all six deck transitions at the same stations with the same measured lip heights. Its network had one fewer longitudinal step. The area scan marked four additional steep-surface regions overall, with the new flags clustered roughly 295 m from the driven route. Bom Retiro still has three potential bridge-clearance findings in the surrounding network and residual roughness on the driven route. The reports retain their review status because of the remaining findings and incomplete clearance coverage.
