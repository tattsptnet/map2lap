# Rendering comparisons

Repeatable AC lighting comparisons with fixed cameras and renderer screenshots. Each tool has `--help`.

| What | Tool |
|---|---|
| Build the labelled gallery (tree variants, ground swatches, grey cards) | `rendering_gallery.py --ac-root "<AC>"` (variants: `VARIANTS`) |
| Start AC on it, capture, stop, recover | `rendering_preview.py start\|capture\|stop\|restore\|status` |
| Camera bridge inside AC | `rendering_camera.lua` (via the Track Debug app) |
| Disassemble dumped DXBC shaders | `rendering_disassemble.c` (build with a Windows C compiler and `d3dcompiler`) |
| Production tree shading values | `scenery/treefx.py` (`BRIGHTNESS`, `SPHERE`, `AO_OPACITY`) |

```text
<python> tools/rendering_gallery.py --ac-root "<AC>"
<python> tools/rendering_preview.py start --ac-root "<AC>" --fixed 0.28 [--clock <hour>] [--dump-shaders]
<python> tools/rendering_preview.py capture <new name> --variant DIMMED [--species broadleaf]
<python> tools/rendering_preview.py capture <new name> --position X Y Z --direction X Y Z --fov 50
<python> tools/rendering_preview.py stop
```

Results (PNG, camera/session JSON, CSP log) go to ignored `out/rendering-preview/<session>/`.

## Rules and traps

- Check for running Build/Worker processes before changing build inputs; close AC before installing the gallery. Enable
  the **Track Debug app** once in Settings.
- **Only one preview may own AC at a time**, including across worktrees and the weather preview. Do not edit the
  backed-up settings files during a comparison.
- After a crash or interruption: close AC, then `restore`. It refuses while AC runs and lists conflicts instead of
  overwriting independently edited files.
- `--fixed` disables auto exposure with a temporary filter copy; without it you compare the user's own filter.
  An sRGB screenshot pixel is not an albedo measurement: record weather and filter from the CSP log.
- Use a new name for every capture and inspect the image: a stale window can survive a CSP crash.
- Gallery variant names isolate CSP's model and texture caches; leave the global tree cache alone.
- When testing new tree shading, compare needle and leaf crowns from the sun and the shadow side, then an evergreen and a
  deciduous tree in winter. Disabling one highlight term does not prove it controls the upper-crown gradient.
- `--dump-shaders` (Linux/DXVK) records compiled shaders, not CSP's HLSL. Never commit dumps or locally built readers.
- Unit tests check export and settings invariants, not appearance.
