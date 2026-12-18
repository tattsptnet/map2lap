# Archived librain port experiment

No librain stage runs in Map2Lap: the user chose a custom GPU glass-water effect instead
([tools/weather_preview/README.md](../../tools/weather_preview/README.md), `assets/weather/weather.lua`).

- Upstream: https://github.com/skiselkov/librain, revision `cbc42ef47bb412e522de067b1ea4000e2de97cf6` (`REVISION`).
  `src/`, `shaders/`, `plugin/`, `COPYING.txt` and `README.md` are unmodified copies. **Preserve the CDDL and copyright
  notices.**
- The experiment is kept in Git history: the classic shader port and wiper-capture investigation in `8b8be8f`, the
  particle attempt in `aeb28ef`, the experimental rain glass worker in `1bc90fb`. Read this file there for the details
  of what was ported and why it was dropped.
