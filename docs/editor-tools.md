# Editor tools

Start with [editor.md](editor.md). Paths are relative to `src/` or `ui/src/editor/`. Tool names, keys, groups,
tooltips, help and selection rules live in `tools/toolDefs.ts`; ToolPanel and Help only show them.

## Tool framework

- Each tool hook returns a `ToolController` (`tools/toolHost.ts`). `useToolHost` is the only place that registers the
  view's click, pick and wheel callbacks and the keyboard.
- A new tool needs its definition, its hook in `EditTools.tsx` and its controller in `controllers`; a tool that changes
  the draft also needs a server endpoint and draft data. A custom pointer goes into `scene/cursor.ts`.
- **Every tool switch goes through `switchTool`**, only in events: it calls the old tool's `clear()` and the new tool's
  `activate`. View marks belong in effects keyed on the hook's `enabled`.
- Keys: `toolDefs.globalKey` comes first; `controller.key` gets the rest. Fields and dialogs keep their keys.
- Late answers: `Latest` (`tools/latest.ts`) numbers requests and `clear()` drops them. Check the token after every
  await before changing draft, selection or status.
- Draft changes go through `state/serverEdit.ts` in one `TrackEdits` turn. Replaceable height edits (Smooth, Bend
  road) use `tools/heightOperation.ts`.
- Pickable edit ranges along a road: `tools/editRanges.ts`.
- Errors outside dialogs use the toast stack (`editorToasts.ts`); dialogs own their errors.

## Where each tool lives

| Tool | Browser | Server |
|---|---|---|
| Select, Inspector | `tools/useSelection.ts`, `inspector/` | `app/trackinspect.py` |
| Delete (one, brush) | `scene/brush.ts`, `tools/deleteBrush.ts` | draft `deleted`, `surfaces` |
| Transform | `scene/mover.ts` | `app/placement.py`, `app/trackplace.py` |
| Copy, Insert | `scene/ghost.ts` | `app/trackcopies.py` |
| Edit house | `inspector/` | `app/housewindowbank.py`, house assets in `assets/house-*` |
| Elevation | | `app/trackheights.py` |
| Selecting a built road (shared by all road tools) | | `app/builtroad.py`, `roadregion.merged_roads` |
| Smooth road | `tools/useBand.tsx`, `tools/smoothing.ts` | `app/roadregion.py`, `app/roadnet.py`, `app/roadsurfaces.py`, `app/trackband.py` |
| Bend road | | `app/trackheights.py`, `app/roadjoints.py` |
| Bank road | `tools/useBank.tsx`, `tools/bank.ts` | `app/roadbank.py` |
| Stitch road | `tools/useStitch.tsx` | `app/trackstitch.py` |
| Racing kerbs | `tools/useKerbs.tsx` | `app/trackkerbs.py` |
| Tree spacing, car density | `inspector/SceneryControls.tsx` | `app/treespacing.py`, `app/cardensity.py` |
| Generated walls | | `app/trackwalls.py` |
| TreeFX | `scene/treeFx.ts` | `app/tracktrees.py` |
| AI line, waypoints, hint zones, recordings | AI tools in `tools/` | `track/aicorrections.py`, `track/aihints.py`, `app/lanerecording.py`; API `GET /api/editor/<track>/ai-line` |

## Rules and traps

- **New road tools select and sample through the built-road query** (`app/builtroad.py`): a click's height picks the
  road whose own deck face or graded ground lies there. Map bridge ranges are not used for heights.
- **The server owns all height calculation**; the browser shows its preview and never computes a second one.
- **New mesh kinds must be classified for Elevation** (`engine/tests/test_trackheights.py`); decks and railways are
  refused.
- Smooth, Bend and Bank road share the built end row where a deck meets the ground (`app/roadjoints.py`), so both sides
  move together.
- Bend road and kerbs move only faces of the marked road: the build keeps each face's mapped road ID through export.
  Tracks built before these IDs need a rebuild.
- `trackedits.moved_without` leaves the active height operation out while recomputing, so adjustments never compound.
- Tree spacing and car density hide by stable hash, so a larger setting gives nested subsets (greedy packing would make
  trees reappear). Restoring needs the retained source. Build-time spacing removes trees for good.
- Auto-Stitch surfaces belong to the built road; a Stitch road over one replaces it (`trackstitch.AUTO`,
  `editorinfo.stitch_roads`).
- Racing kerbs are visible `1KERB_racing_…` collision meshes, so their height is physical even without CSP.
- AI hint zones are stored in `edits.aiMargins` in creation order; the writer marks its sections in `data/ai_hints.ini`
  and keeps foreign ones. A hint-only edit keeps the `fast_lane.ai` bytes.
- Stitch road is a prototype: inspect the cut and drive the result in AC.

## AI line endpoint contract

`GET /api/editor/<track>/ai-line` returns JSON status; with `?r=<revision>` it returns the line as
`application/octet-stream` (HTTP 409 when the installed revision changed): 23 consecutive little-endian columns of
`count` values each, Float32 except `id` (Int32), in this order: `x, y, z, distance, id, speed, gas, brake, lat_g,
radius, left, right, camber, direction, normal_x, normal_y, normal_z, segment_length, forward_x, forward_y, forward_z,
tag, grade`. Writer: `server_editor.py`; reader: `scene/aiLineData.ts`.
