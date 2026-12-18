# Releases and Linux

## Making a release

From the repository root on Windows. Check for running Build/Worker processes first and stop the generator server
before replacing earthfast. Toolchains: [rust.md](rust.md); browser checks: [ui/AGENTS.md](../ui/AGENTS.md).

```powershell
.venv\Scripts\python.exe tools\build_native.py --linux
.venv\Scripts\python.exe tools\build_modelconvert.py --linux
.venv\Scripts\python.exe tools\build_weather_worker.py
.venv\Scripts\python.exe tools\build_music_worker.py
.venv\Scripts\python.exe tools\build_acplugin.py           # needs clang, lld-link, llvm-dlltool on PATH
.venv\Scripts\python.exe tools\build_editor_geometry.py    # BEFORE the UI build: ui/build.ts copies it
.venv\Scripts\python.exe tools\check.py
Push-Location ui; bun install --frozen-lockfile; bun run check; bun run build; Pop-Location
# then the browser tests that cover the release's changes
.venv\Scripts\python.exe tools\make_release.py [--win | --linux]
.venv\Scripts\python.exe tools\test_update.py --linux [--from v<version>]
```

- Order: **Editor WASM → UI build → packaging**. Packaging compiles nothing and refuses a stale helper or plugin (hash
  receipts in `src/bin/*.json`).
- `make_release.py` packs `dist\Map2Lap-<version>-win64.zip` and `dist\Map2Lap-<version>-linux-x64.tar.gz`. It stops
  when `assets/library` (not in Git) is missing. `tools/` and the tests stay out.
- A GitHub release `v<version>` carries both archives under exactly these names: the page's update check looks for them.
- Release notes go into the GitHub release; drafts stay under ignored `out/`.
- `VERSION` and `TRACK_VERSION` in `src/app/version.py` change only at a release (rules in its docstring).

## Rules and traps

- **Never ship the user's `library/`**: the start scripts replace the folders an update contains. The updater refuses
  archives with a `Map2Lap/library` entry.
- Only the Jupiter recording and its analysis under `assets/music/songs/Jupiter/` ship with the scenery models.
  Check both archives for those two files. Local recordings and Blender projects stay out of Git and the archives.
- Shipped data that builds read offline: `assets/osm-tyre-barriers.jsonl`, `assets/cableways`, `engine/sidewalk_tags.npz`
  (refresh tools in the [tool catalogue](../tools/README.md)). `engine/buildings/styles.json` changes the revisit cache
  key.
- Update copying: `Start Map2Lap.bat` / `start.sh` keep `update/ready` for retry on a copy error. The installed
  version's starter applies an update, so new checks protect only updates started by a version that has them.
- Editor saves and app updates exclude each other.

## Linux

| What | Where |
|---|---|
| Steam, Proton prefix, Play, processes, folder picker, free memory | `src/app/system.py` |
| Detecting and installing CSP | `src/app/csp.py` |
| Start | `start.sh`, `Map2Lap.desktop` (counterpart of `Start Map2Lap.bat`) |

- Play starts `acs.exe` the way Steam does: the Steam Linux Runtime's `_v2-entry-point`, then
  `proton waitforexitandrun`, or `proton run` while AC or Content Manager already runs (their open Wine prefix would
  hold the race back otherwise).
- With CSP enabled, Play adds `dwrite=n,b` to `WINEDLLOVERRIDES` for that process only; Steam-launched sessions need
  their own launch option (Settings shows it).
- Live music sessions on hosts with many CPUs get a `WINE_CPU_TOPOLOGY` limit: a workaround for CSP crashes when
  committing streamed collision. An explicit value wins.
- CSP is not bundled; the page warns when it is missing or differs from the tested version.
- Develop on Linux: `python3.14 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `./start.sh`.
