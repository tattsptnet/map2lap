# Weather preview

Development helpers for the shipped rain/snow effects (`assets/weather/weather.lua`) on `heiligenblut_test` in a running
AC with public CSP. Each tool has `--help`. Run from the worktree root with the main checkout's Python.

| What | Tool |
|---|---|
| Launch the owned preview, switch modes (`auto`, `rain`, `snow`, `off`, `glass`, `glassred`, `snowrust`, `snowlua`, …) | `run.py [--mode <mode>]` (modes: `context.MODES`) |
| Hot-reload this worktree's Lua, or check the session read-only | `update.py [--check]` |
| Build/start the Rust snow helper, or stop it | `snow_rust.py [--stop]` |
| The archived Rust rain experiment (inactive) | `rain_rust.py [--stop]`, source `rain_worker.rs` |
| Screenshots and window input | `ac_window.ps1 -Action capture\|focus-capture\|click\|drag` |
| Record glass depth/scene frames, decode them for review | `capture_motion.py`, `view_motion.py` |
| Shared paths (main checkout, runtime folder) | `context.py` |

Runtime files (`session.json`, backups, receipts, screenshots, logs) live in the main checkout's ignored
`out/weather-probe/`; the Rust builds in `out/rust-snow/` and `out/rust-rain/`.

## Rules and traps

- **All worktrees share one installed AC script and one preview session: use one writer.** Read `session.json` and
  check its process before launching or updating.
- Keep the original waiting launcher alive: it restores race/video/track configuration when the game exits. After exit,
  inspect `session.json` and `updated-cleanup.json` and resolve conflicts from the recorded backups.
- Debug keys and mode-file polling exist only in the launcher's temporary configuration, never in shipped tracks.
- Native weather, fog and wind are set in **CSP Debug > Weather**; the helper's `fog`, `wind`, `direction` modes only
  open that app.
- Front-glass rain is Map2Lap's own GPU water simulation; `rainrust`/`rainlua` are ignored now (legacy selection).
  The librain port is archived in [third_party/librain/PORT.md](../../third_party/librain/PORT.md).
- **Do not refract from `dynamic::hdr`:** it already contains our water and feeds back into black smears. Use the copied
  `txPreviousFrame` and apply only the signed difference.
- Public CSP 0.2.11: RainFX is unavailable and native `rainIntensity` stayed zero, so the script derives density from
  the weather type. Track scripts cannot use the weather-debug connection Lua apps have.
- Shelter (roofs, decks, tunnels) is a ray-grid approximation above the camera.
- `os.preciseClock()` measures CPU submission, not GPU time; no performance measurement exists yet.
- For this prototype the user authorises iteration commits with `git commit --no-verify` and waives TDD; actual AC
  inspection stays necessary.

## Tests

The Lua cases need an optional LuaJIT runtime in ignored output:

```powershell
<python> -m pip install --only-binary=:all: --target out/weather-lua-tests lupa==2.8
# set MAP2LAP_LUA_TESTS to that absolute folder, then
<python> tools/check.py test_weather_preview
```

Without it the Lua cases are skipped. They check state and geometry, not HLSL, real raycasts or appearance.

CSP's track-script API for the installed version: `extension/internal/lua-sdk/ac_track_script/lib.lua` and the
[official Lua SDK](https://github.com/ac-custom-shaders-patch/acc-lua-sdk).
