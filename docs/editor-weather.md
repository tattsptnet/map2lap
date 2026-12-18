# Editor light, weather and seasons

Start with [editor.md](editor.md). These controls are session-only: they change the preview and the next AC session,
with no draft, Save or Undo entry. The weather helper: [rust.md](rust.md#csp-weather-helper).

## Where things are

| What | Where |
|---|---|
| Clock, sun position | `ui/src/editor/scene/SunClock.tsx`, `scene/sun.ts`; Play's sun angle `server.sun_angle` |
| Light shares of materials, shadows | `scene/lightShare.ts`, `scene/sunShadows.ts` |
| Night glow of windows and lamps, night sky | `scene/nightGlow.ts`, `scene/nightSky.ts` |
| Weather preview (particles, fog) | `scene/weatherPreview.ts` |
| Validating settings, writing the session, online names | `src/app/weather.py` (`online_name`) |
| Seasons for TreeFX and ground | `src/app/seasons.py` |
| The track-local weather script | `assets/weather/weather.lua` |
| Developer weather preview in AC | `tools/weather_preview/` ([README](../tools/weather_preview/README.md)) |

## Rules and traps

- The Editor's light is an approximation: AC uses CSP's sky, clouds and light. Compare in AC.
- Map2Lap installs its own weather controller beside CSP's and changes no stock controller or global CSP setting.
  Settings' **Map2Lap weather effects** switch removes only Map2Lap's include and skips the helper.
- **Online CSP loads no weather controller** and guesses the type from the weather name: `weather.online_name` gives
  names that yield the offline types; the race server sends the same. Online, fog cannot mix with rain or snow.
- In Kunos lobbies each client writes the season date to `LIGHTING.__CM_DATE`; CSP 0.2.11 uses the local date there.
- Native autumn tint on TreeFX stays zero: deciduous atlases bring their own colours, evergreens stay green.
- Wipers: snow clearing needs an active wiper mode and a changing phase; the phase alone drifts while parked.
- Tree spacing in the same tab is a persistent edit ([editor-tools.md](editor-tools.md)).
