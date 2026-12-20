# Extending Assetto Corsa

Map2Lap ships a native Windows x64 plugin, `map2lap.dll`, that AC loads from `assettocorsa/plugins/` (also under
Proton), plus track scripts that handle retired and finished AI.

## Where things are

| What | Where |
|---|---|
| Headless Garage Practice, telemetry and session exit | `native/acplugin/bench.h`, [Garage](garage.md#test-bench) |
| ACP entry points, feature registration, log status | `native/acplugin/plugin.c` |
| A–B race time from green | `native/acplugin/green_clock.h` |
| AI retirement on rollover recovery | `native/acplugin/rollover.h` |
| AI spacing (`race.ini` `[MAP2LAP_AI]`) | `native/acplugin/spacing.h`, Play's values `acplugin.AI_SPACING` |
| AI racing through the A–B finish | `native/acplugin/open_finish.h` |
| Reading the track's `data/map2lap.json` | `native/acplugin/route_json.h` |
| Read-only AI probe (`--dll-probe`) | `native/acplugin/probe.h` |
| Install/enable before a Race | `src/app/acplugin.py` |
| Build and hash receipt | `tools/build_acplugin.py`, `src/bin/map2lap.json` ([release.md](release.md)) |
| Install or remove by hand (AC closed) | `tools/ac_plugin.py install\|remove` |
| Retired AI: hide, park off-road, park finishers | `src/track/retired_cars.lua` |
| The off-road parking model and spawn | `src/track/dnfparking.py` (`map2lap_dnf.kn5`, `AC_TIME_ATTACK_0`) |
| Measuring a race | `tools/ai_race.py` ([tool catalogue](../tools/README.md)) |

## Rules and traps

- **Headless bench:** uses public ACP callbacks and a token-specific CSP limited mapping.
  Only the armed offline drag Practice in a temporary Garage car can activate the driver.
  One physics producer writes 43 floats per tick into a 512-row ring. The native reader
  acknowledges rows after writing them to disk. A full buffer stops the measurement.
  The terminal flag follows the last row, so the final batch is drained before exit.
- **Every binary patch checks the loaded `acs.exe`** (PE header, CodeView GUID/age, byte fingerprints of the patched
  places) and the session (`cfg/race.ini`, the track's `data/map2lap.json`). Anything else closes its gate with an
  `off:` reason in `Documents/Assetto Corsa/logs/log.txt`. Shutdown restores the original bytes after verifying them.
- The gates read AC's own settings, not a launcher's key: Content Manager kept an old custom INI key across sessions.
- **Green clock:** AC's step counter misses time when physics falls behind, so in a one-lap A–B Race the plugin
  measures from the common green (`physicsTime − startTimeMS`). Online behaviour is not yet measured in AC.
- **Rollover:** the DLL sets AC's own `isRetired` only when the PIT request comes from the recovery call. The track
  script then moves the car to `AC_TIME_ATTACK_0` with `physics.teleportCarTo`. Coordinate-based teleports lost the
  retired state in tests.
- **Spacing:** the constants are shared `.rdata` entries, so the DLL redirects single instructions to its own floats.
  Each patch is one store within a cache line, so a running AI thread never runs a torn instruction. A missing key
  leaves that place stock. Under CSP 0.2.11, CSP hooks only function entries.
- **Open finish:** AC's AI brakes for the end of an open line as for a wall; the DLL reports a straight there until the
  car has finished. The race server's rustyAC does the same (`AiDriver::set_open_finish`).
- `physics.setAICaution` (CSP, experimental) has no known conversion to metres; measured spacing varied a lot between
  repeated races.
- A plugin installation error lets Play continue; `tools/ai_race.py` removes an inherited `[MAP2LAP_AI]` so a measured
  race is stock unless asked.
- AC internals (RVAs, field offsets, the AI's distance formulas) are in the comments of the headers above. They come
  from the Kunos `acs.pdb` beside `acs.exe` in the Steam installation (CodeView GUID
  `9BEE7421-88FE-47C4-B56C-15496409A8DE`, age 47), the only executable the features accept.

## Measuring a change

Run `tools/ai_race.py start <track> ...` on a test track and use its `report`. A native trial also needs evidence that AC
loaded the intended DLL and ran its update callback (log status, `--dll-probe`).
