# Music tracks: details panel

## Intent

The Music tracks workspace gets the right panel of New track and My tracks: the status card with build steps and the
Build log, with song data in it.

## Approach

- Reuse `StatusCard` and `BuildLog`. A separate song panel would duplicate them and drift apart.
- `MusicPane` owns the song, layout and preset choice, so it renders the panel into the App's details column (a portal,
  like its stage preview). The card follows the choice without a second copy of it in `App`.

## Behavior

- Card: type, graphics, stage length or bends, mixed lanes, song duration, tempo; for an installed track also its length,
  file size and best time. Values that no analysis holds (the bundled demo) are left out.
- The steps show for a track to build or rebuild, while building and for the result of the shown choice. Choosing
  another song or changing a setting shows that choice again.
- Steps: road, scenery and pit lane, track file, install. Reading the song is no step: its analysis is saved once at
  import and only read by a build.
- The log has a line for the song, the choice, each step's outcome and the installed folder. Stop takes effect between steps.
- The card replaces the build's notification, as in New track. A build the server refuses shows its reason there.
- A running map build shows here too: the server runs one build at a time. Its finished log stays out of this workspace.

## Non-goals

- The left panel and the stage preview stay as they are.
