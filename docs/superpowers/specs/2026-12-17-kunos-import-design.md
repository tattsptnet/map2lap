# Kunos track import for the Editor

## Intent

Users want to edit Kunos tracks (base game and DLC) in the Editor the way they edit Map2Lap builds: move, delete and
insert objects, replace textures and give objects Library materials. The original Kunos folder is never written.
An **Import** turns one Kunos layout into a new track under Built, in the form the Editor already edits, so that from
then on it behaves like one of ours ("quasi importiert").

**No new editor.** The import only produces the files our Editor already reads (`<name>.kn5`,
`data/map2lap_objects.json`, `data/map2lap.json`); the existing Editor, Save and Play edit the result. Editor changes are
limited to: the Import button in the Kunos tab, the `kunos` object kind in Edit (E) and Shift-select, and disabling the
map-data tools for imported tracks.

## Goals

- An **Import** button in the Editor's Kunos tab for the selected layout.
- The import writes a new track folder in `content/tracks`: one `<name>.kn5`, the layout's `data/`, `ai/`, `ui/`,
  `data/map2lap.json` and `data/map2lap_objects.json`. The Kunos folder is only read.
- The imported track opens under Built in the existing Editor: select, move, delete, copy, insert from the Library,
  Undo/Redo, Save (Overwrite / Save as new track) and Play.
- **Objects:** every renderable Kunos mesh node is one object, as the Kunos artist exported it (a bush group or a long
  guardrail is one object).
- **Collision travels with its object:** each wall-type physics mesh is assigned to the visible object it overlaps;
  moving or deleting the object moves or deletes its collision.
- **Textures:** replace a Kunos texture image with the user's own (everywhere that texture is used), and give a single
  object a material from the Library.
- The track is usable offline (Play, Custom Shaders Patch settings intact as far as possible).

## Non-goals

- Mod tracks from other creators. Only the stock folder/layout pairs in `kunostracks.LAYOUTS`.
- Lobbies: an imported track counts as saved in the Editor, which `lobbyfresh.hostable()` already refuses.
- Splitting Kunos meshes into connected pieces (each bush separately). Possible later.
- Map-data tools that need a Map2Lap build: Rebuild, Recalculate AI line, Bank/Smooth/Bend/Stitch road, ground paint,
  kerb/wall/tree generators. They stay unavailable on an imported track.

## Anti-goals

- Any write into the Kunos folder or into CSP's own `extension/config/tracks`.
- An imported track that drives differently from the Kunos layout before the user changed anything (same surfaces,
  same walls, same timing, pits and start).

## Constraints (checked on Vallelunga Club, 2026-12-17)

- A layout is several KN5 files listed in `models_<layout>.ini` with POSITION/ROTATION; layouts share files.
  Vallelunga Club: `1.kn5` (309 physics meshes `01ROAD`, `02KERB003`, `05WALL010` …, one material), `ks_vallelunga.kn5`
  (406 MB, 971 visual meshes, 155 textures, 84 materials), `2.kn5` (walls, `AC_TIME_*`, `AC_POBJECT_*`), `100.kn5`.
  All read as KN5 version 6 with node classes 1 and 2 only.
- Visual and physics geometry live in different files with no link between them.
- Node names carry meaning to AC and to the layout's data files: `AC_START_*`, `AC_PIT_*`, `AC_TIME_*`, `AC_POBJECT_*`,
  `AC_CREW_*` (with LOD children), physics prefixes. `data/crew.ini`, `camera_facing.ini`, `audio_sources.ini`,
  `lighting.ini` and CSP configs refer to mesh/material names.
- The layout folder (`club_circuit/`) holds `ai/` and `data/` (`surfaces.ini`, cameras, crew, groove, lighting …).
- CSP finds a Kunos track's settings by folder name (`extension/config/tracks/magione.ini`, `magione__lights.kn5`).
  A new folder name loses them unless the import carries them into the track's `extension/ext_config.ini`.
  *Assumed, untested in AC.*
- The Editor edits one source KN5 plus its object list: `trackview.kn5_path` wants `<name>/<name>.kn5`;
  `objectlist` entries are `{kinds, sorts, at, parents, faces: [[mesh, first, end] …], with, details}` keyed by a tile
  id; `trackcopy.faces_left_out` follows `parents` and `with` to delete what belongs together.
- Sizes: 309 MB (Magione) to 1.2 GB (Nordschleife, Highlands) per track folder.

## Approaches

- **A. Import into one KN5 (chosen).** Merge the layout's KN5 into one source KN5 with an object list. Every existing
  Editor path (index, mesh loading, Save, sources, history) works unchanged. Cost: one-time import time and a full copy
  on disk.
- **B. Teach the Editor several KN5.** Edits keyed per file, Save rewrites only changed files. Less disk, but nearly every
  Editor owner (`trackview`, `trackcopy`, `tracksource`, `objectlist`) assumes one KN5: a refactor across the Editor.
- Rejected: hiding/moving Kunos objects through CSP config only. Moving and deleting would depend on CSP features and
  break without it ("CSP is a tool, never the limit").

The user chose A: "in meinem Kopf werden die Kunos-Strecken quasi importiert, und dann sind sie wie unsere."

## Design

### Import (server, `app/kunosimport.py`)

1. Refuse unless the folder/layout is in `kunostracks.LAYOUTS` and installed, AC does not hold its files, and the disk
   has room (`trackcopy.ROOM_FACTOR` × the layout's KN5 bytes).
2. Read each KN5 of `models_<layout>.ini` in manifest order. Write one KN5 (version 6) whose root holds one child node
   per source file with that file's POSITION/ROTATION matrix (`kunosview._placement`), its node tree kept, names
   unchanged. Textures and materials are merged; equal name and bytes share one entry, a clash gets a unique name and
   the meshes using it are renumbered.
3. Build `data/map2lap_objects.json` (below).
4. Copy the layout's `data/`, `ai/`, `map.png`, the track's `ui/<layout>/` (as `ui/`) and `skins/`. Copy CSP's
   `extension/config/tracks/<folder>.ini` (and `<folder>__*.kn5` it names) into the new track's `extension/` as
   `ext_config.ini`, where present.
5. Write `data/map2lap.json` with `kind: "kunos_import"`, `kunos: {folder, layout, models: [[file, mtime_ns, size] …]}`
   and the current Map2Lap version. Stage in a hidden folder and rename into place (as `trackcopy` does).
6. Name and title: a free folder name from `mytracks.free_name` (`<folder>_<layout>`), title
   "<Kunos title> (Map2Lap)". Importing the same layout again makes another copy.

### Objects and collision

- One object per renderable mesh node in the visual files. Its faces are the whole mesh. Its kind is `kunos`.
- Not objects: nodes named `AC_*` and their children (timing, pits, start, crew, pit objects stay as Kunos placed them),
  and physics surfaces (`ROAD`, `KERB`, `GRASS`, `SAND`, `GRAVEL`, … by the name after the digit prefix). They stay
  track geometry.
- Wall-type physics meshes (`WALL` after the digit prefix) are assigned to the visible object whose bounds overlap
  theirs the most and are listed under that object's `with`. A wall that overlaps no visible object stays track
  geometry, so the track drives as before.
- `faces_left_out`, placement and Save handle these through the existing `parents`/`with` rules.

### Listing and Editor

- The Kunos tab gets an **Import** button for the selected layout. During the import it shows the shared loading
  status. When the import is done, the new track opens in the Editor under Built.
- `mytracks.listing` treats `kind: "kunos_import"` as current (never "outdated", no Rebuild) and as edited (not
  hostable).
- The Editor hides the map-data tools listed under Non-goals for this kind.

### Textures

Both use the controls the Editor already has; no new buttons (user: "die gleiche Bedienung wie im Editor").

- **Library material on an object:** select the object, **Edit (E)** or right-click **Edit…** opens the Texture
  library, **Apply** gives the selection that material. Today this works for wall sections, roads and ground; it is
  extended to `kunos` objects.
- **Replace an image everywhere:** the user imports their image into the Library as a material package (as today).
  **Shift**-click selects every object of the same sort; for `kunos` objects the sort is their Kunos material, so the
  selection is every object using it. Edit → Apply then replaces it everywhere.
- Kunos objects keep their own UVs: the Library colour (and normal/roughness maps where present) replaces the material's
  maps as mapped by Kunos, without the Library's metre repeat, so an advert image lands where the old one was.
  *My call; a banner on Vallelunga is the check.*
- Applied materials go into the draft and recipe and are written on Save, like other Library applications.

## Left to the builder

- Overlap measure for wall assignment (bounds intersection volume is the proposal; a test on Vallelunga walls decides).
- Unique naming for clashing textures/materials.
- Exact copy list of layout files, checked against all stock layouts.
- A probe in `tools/` that imports every installed stock layout and reports failures (read errors, vertex limits,
  unexpected node classes).

## Open

- Whether the CSP settings survive in `extension/ext_config.ini` must be tested in AC on Magione.
