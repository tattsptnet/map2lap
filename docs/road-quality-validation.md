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
