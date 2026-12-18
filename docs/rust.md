# Rust components

Users get every native part precompiled; they need no Rust, C compiler or Bun. Keep the shipped binaries, their hash
receipts and their sources together in one commit.

| Component | Source | Build | Shipped as |
|---|---|---|---|
| earthfast (grading, painting, terrain cuts) | `native/earthfast` | `tools/build_native.py --linux` | `engine/earthfast.pyd`, `engine/earthfast.abi3.so` |
| CSP weather helper (snow geometry) | `native/weatherworker/main.rs` | `tools/build_weather_worker.py` | `src/bin/weather-worker.exe` + `.json` receipt |
| CSP music helper (Shuffle, radio) | `native/musicworker/` | `tools/build_music_worker.py` | `src/bin/music-worker.exe` + receipt, `music-worker-LICENSES.txt` |
| Editor geometry kernel (WASM) | `native/editorgeometry/regions.rs` | `tools/build_editor_geometry.py` | `ui/assets/editorgeometry.wasm` → copied into `src/web` |
| FBX/OBJ model converter | `native/modelconvert` | `tools/build_modelconvert.py --linux` | `src/bin/modelconvert-win64.exe`, `src/bin/modelconvert-linux-x64` |
| AC race plugin (C, not Rust) | `native/acplugin` | `tools/build_acplugin.py` | `src/bin/map2lap.dll` ([ac-plugins.md](ac-plugins.md)) |

Rust tests: `cargo test --locked --manifest-path native/<component>/Cargo.toml`.

## CSP weather helper

- A separate Windows process sharing memory with the track script `assets/weather/weather.lua`. Play starts it when CSP
  and Map2Lap weather effects are on; it exits with its AC process. Starts through Content Manager or Steam do not
  start it.
- **On Linux the same Windows exe runs inside AC's Proton prefix**: a native Linux helper would not share Wine's PID and
  mapping namespace.
- Snow falls back to Lua when the helper is missing or late. Rain is GPU only; the Rust rain experiment lives in
  [tools/weather_preview](../tools/weather_preview/README.md) and is not shipped.
- `.gitattributes` keeps the source and build script at LF, so line endings cannot invalidate the receipt.

## CSP music helper

- The GNU Windows linker needs `libwininet.a` for radio. If the Rust toolchain lacks it, point
  `LIBRARY_PATH` at the MinGW import library directory for both the build and Cargo tests.
  Alternatively, generate it with `llvm-dlltool -m i386:x86-64 -d wininet.def -l libwininet.a`.
  The definition file starts with `LIBRARY wininet.dll` and `EXPORTS` on separate lines, followed
  by the WinINet function names declared in `radio.rs`, one per line.
- Plays Shuffle playlists and Internet radio into CSP's audio ring (`main.rs`, `radio.rs`, `windows.rs`) and publishes
  playback position, energy and bass for the track scripts (`src/track/map2lap_soundtrack.lua`).
- The generator stages the playlist in `map2lap_shuffle/stream.txt`; a rolling Radio Route also gets
  `extension/live_audio.txt` for the live PCM feed. The wire formats are in the source comments.
- Keep both mapping handles open until exit so Proton can resolve their names when CSP connects.
- Without the helper the soundtrack falls back to FMOD.

## Browser geometry kernel

No third-party dependencies; `rustup target add wasm32-unknown-unknown` once. Build it before the UI: `ui/build.ts`
copies the artifact into `src/web`. `ui/src/editor/scene/regionsKernel.ts` owns its allocations.

## Model converter

Pinned ufbx and meshopt. Windows needs a C/C++ compiler (MinGW, `CC`/`CXX`, or a developer-only Zig under
`out/model-converters/zig`); Linux builds through WSL with GCC. Release checks reject private paths and builder names.

## Earthfast

- **Every change builds both modules**: a stale one gives the other system different roads. `AC_EXPORT_YIELD` and the
  module's `VERSION` show which rules a module has.
- Stop the generator page before building: it locks the `.pyd`.
- `build_native.py` builds with `--locked`, remaps the builder's home to `~`, and installs a module only when it names
  no user and every import is bound (`orphan_imports`).
- Windows toolchain: `stable-x86_64-pc-windows-gnu`, no Visual Studio; `llvm-ar.exe` copied as
  `%USERPROFILE%\.cargo\dlltool-llvm\dlltool.exe` (an `llvm-ar` called `dlltool` works as `llvm-dlltool`).
  Linux: WSL Ubuntu-24.04 with `build-essential` and rustup; check required GLIBC with `readelf --version-info` against the supported
  baseline.
- New arguments get defaults, plus a feature constant (`m.add(...)`) the Python side checks before using them.
- **No raw-dylib crates on Windows:** `windows-link` (pulled in via wgpu) produced unbound imports with this
  toolchain, and every `std::thread`/`std::env` call crashed. `Cargo.lock` pins versions without it; after a
  `cargo update`, `build_native.py` refuses such a module (`cargo tree -i windows-link` shows who brought it back).
- A native crash without a stack: `tools/crash.py` places the faulting address in the module.
- Environment switches are read in Python and passed in, so the cache key sees them. The revisit cache keys on the
  module itself; a manual `BNGE_PLAN_RUN` does not ([architecture.md](architecture.md#build-caches-and-comparisons)).
