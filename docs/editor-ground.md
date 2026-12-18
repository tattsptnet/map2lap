# Editor ground: selection, paint and native Save

Start with [editor.md](editor.md). Shader slots, coordinates and physics: [ac-rules.md](ac-rules.md#how-the-ground-is-built);
import formats: [editor-library.md](editor-library.md). Paths are relative to `src/` or `ui/src/editor/`.

## Where things are

| What | Where |
|---|---|
| Build facts for ground selection (`data/map2lap_editor`) | `track/editorinfo.py` |
| Selection index: materials, masks, connected runs (`out/editor-selection`) | `track/surfaceindex.py`, endpoints `/surface/prepare`, `/surface` |
| Connected material faces in the browser | `scene/materials.ts` |
| Verge strips | `app/trackverges.py` |
| Paint operations, settings, restyle | `app/trackpaint.py` (`rendered`, `restyle`) |
| Paint layers, photos, preview masks | `app/trackdetail.py` |
| Tile UVs, the build's tile image | `app/trackview.py` (`tile_uv`, `base_scale`) |
| Native Save: regional copies, masks, caches | `app/tracknative.py` (`prepare`, `_mask_key`, `_cuts`, `Stale`) |
| Browser rendering of regions, classic light | `scene/groundRender.ts`, `scene/classicLight.ts`, `scene/trackTextures.ts` |
| Compatibility compositor for tiles/thumbnails | `app/paintimage.py` |
| Retained paint inputs | `out/paints`, `out/paint-assets` → on Save `data/map2lap_paints` |
| Slot provenance, regional source binding | `data/map2lap_ground_layers.json`, `data/map2lap_regional_source.json` |
| Experiments outside production | `tools/ground_regions.py`, `ui/tools/ground/` |

## Rules and traps

- **Ground paint changes appearance, never physics.** Regional copies are `nocol_`; original collision stays.
- **A classic native material takes at most four local contributors.** Save refuses a transition needing more before
  staging; the browser preview is not proof that a mix exports.
- Apply is all or nothing: one Apply, one Undo step, no partial operation on failure.
- Paint inputs are editing data, not cache: Save verifies their digests; missing inputs allow opening but refuse Save.
- **Clip regional copies only between regions, never at the outer tile UV edge**: build UVs and wall steps reach past
  it, and clipping there opens slits between tiles.
- Masks are linear data, photos sRGB; weights stay lossless in the browser (see ac-rules).
- Tiles without preparation make a selection incomplete: Apply freezes the displayed subset, an unscoped Select all is
  refused.
- Older sources with `m2lUVGuard` need a rebuild before painting; old tracks without selection data need one rebuild.
- A `data/map2lap_regional_source.json` that no longer matches the kn5 raises `tracknative.Stale`: the Editor and My
  tracks say a rebuild repairs it.
- No global CSP shader files are installed; the track's own include manages model replacements.
- The browser cannot establish AC filtering, lighting or frame rate: check in AC.
