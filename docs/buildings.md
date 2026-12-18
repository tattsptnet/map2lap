# Buildings

`engine/buildings` plans mapped building volumes and their regional look; the native module emits the walls;
`src/scenery/facades.py` paints the shared texture sheets and night-window masks.

## Where things are

| What | Where |
|---|---|
| Package order and public names | `engine/buildings/__init__.py` |
| Regional styles (data, part of the revisit cache key) | `engine/buildings/styles.json`, `styles.region_style`, `borders.at`, `climate.koppen_at` |
| Height, storeys, roof rise, class defaults | `buildings/planner.py` |
| Walls, roofs, roof shapes, eaves, drawn outline | `buildings/mesh.py` (`drawn_ring`, `_roof_eaves`) |
| Window axes and entrance placement | `native/earthfast/src/facade.rs`, `building_walls`; pattern data `buildings/facade.py` (`FacadePattern`) |
| Entrances, driveways, fence gaps | `buildings/doors.py` |
| Garages and farm openings, industrial openings, small utility buildings | `buildings/garages.py`, `industrial.py`, `utility.py` |
| Public and shop frontages, canopies, signs | `buildings/frontages.py`, `looks.CIVIC_CLASSES` |
| Grandstands, pit buildings | `buildings/grandstands.py` |
| Toll stations | `buildings/toll.py`, `engine/tollsource.py` |
| Churches with building parts | `buildings/planner.py`, `buildings/mesh.py` |
| Looks, atlas bands, material names | `buildings/looks.py` (`BAND_*`, `FACADE_SURFACES`, `ROOF_SURFACES`) |
| Painted surface textures | `src/scenery/building_surfaces.py` |
| Architecture styles (inactive extension point, `PROFILES` empty) | `buildings/architecture.py` |
| Distant buildings | `buildings/far.py` |
| Source fields | `overture.LAYERS`, `engine/pois.py` |
| House windows and doors in the Editor | [editor-library.md](editor-library.md), `app/housewindowbank.py` |

## Rules and traps

- **V runs up in mesh UVs.** `cdae.encode` turns it down for Torque, `make_obj.shape_parts` back up for OBJ,
  `obj_to_kn5.mesh_nodes` down for AC. Leaving out the middle step swaps window bands.
- **Sign lettering is not flipped again:** the kn5 exporter already negates V. The export test samples the real glyph
  UVs.
- Blank bays and foundations sample the sheet's window-free left margin: elsewhere shutters reach into the bay
  boundaries.
- Mapped data first: mapped heights, roof shapes, materials and colours override class and regional guesses.
  Building parts inherit material and colour from the parent only where they have none.
- Openings, doors and equipment are painted quads on the shared atlases: no holes in walls, no change to collision, no
  unique texture per building.
- A pitched roof uses the outline's oriented rectangle, so walls can move off the mapped footprint (unchecked against
  roads). Irregular outlines fall back to flat roofs.
- Some callers (`gasstations.py`, `plazas.py`, `photo.py`, `make_obj.py`) call `region_style` without elevation; tests
  guard that the affected style pairs still agree.
- Adding source columns needs a new version only for the affected map layer cache.
- Courtyard holes (interior rings) are not used yet.

## Check

- `tools/building_gallery.py` builds **House**: labelled synthetic examples of roofs, materials, classes and parts,
  without map downloads.
- Tests: `engine/tests/test_building_*.py`, `test_buildings.py`. They check placement, not the look or frame rate:
  look at a rebuilt track in the Editor and in AC.
