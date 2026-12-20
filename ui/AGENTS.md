# Generator page

The generator page is React and TypeScript in `ui/`, built with Bun into `src/web`. `src/web` is committed: the server hands
it out, users need no Bun. Change `ui/`, never `src/web`, and build before a commit.

```powershell
cd ui; bun install --frozen-lockfile  # once per clone, with the committed dependency versions
bun run dev                   # http://localhost:3000, changes show as files are saved; needs the server on 8800
bun run check                 # types, React's hook rules and the page's tests
bun run build                 # into src/web
bun run e2e                   # builds, then tests in Chrome only (Playwright, ui/e2e); once per machine: bunx playwright install chromium
bun run e2e:probes            # standalone WebGL experiments in Chrome (ui/probes), separate from product regression tests
```

Which browser tests when: while working, run the test file of the change in Chrome (`bun run build`, then `bun --bun x playwright test e2e/editor.e2e.ts --project=chrome`, `-g` for single tests; `--bun`, since the library
fixtures compile with Bun's bundler and plain `bunx` runs Playwright on Node); before a commit, merge or release run `bun run e2e`. Chrome is the only browser-test target.

The browser tests run against `ui/e2e/server.py`: the real server with an AC folder, settings and small tracks of its own, and
stand-ins for builds, AC, updates, map data and the net. They test that things work, not where they sit; only the 3D view is
tested down to the pixel (`render.e2e.ts`). `--update-snapshots` takes new reference images after a wanted change of its look.
Set `MAP2LAP_TEST_WEB` to an absolute bundle directory to test a separate UI build without replacing the live `src/web`.
The test server binds a random port on `127.0.0.1`. A sandbox that forbids local sockets makes that fail with
`PermissionError: [Errno 1] Operation not permitted`, and no browser test can start. `bun run e2e` checks the local socket
before building or starting Playwright and exits with an explanation when it is blocked. An agent in such a sandbox runs the
browser-test command with its tool's permission for local sockets or network access from the start. If that is denied, it
reports the browser check as blocked by the environment: rerunning it in the same sandbox cannot test the UI.

Library-only import, preview and catalogue cases use `e2e/library-fixtures.ts`: the real library components, their CSS and the
same test server, without loading an Editor track. The fixture rejects any `/api/editor/` request. Placement, painting and
Editor keyboard isolation use `e2e/fixtures.ts` with the full Editor. The shared `openEditor` wait is a prerequisite for those
cases; dedicated loading behavior lives in `loading.e2e.ts`. Renderer prototypes live in `probes/` and run with `e2e:probes`.

- Always use the shared toast stack (`src/components/toastStore.ts`) for status messages, including progress,
  success, warnings and errors. Update the same toast throughout an operation and name the action the user chose
  (for example Save, Save as or Export). Keep status messages out of panels.
- Function components and hooks; state lives where it is used, what can be worked out from it is worked out while rendering.
- An effect only talks to something outside React (server, Leaflet, three.js) and cleans up after itself (`StrictMode` is on).
- Leaflet through react-leaflet, three.js in `ui/src/editor/scene/`: camera and mesh data stay outside React; only the hover
  information enters React state.
- A component's look lives in its `<name>.module.css` beside it (`bun run check` compares the two); `ui/src/styles.css` holds only
  colours, base rules and what several components share. No style by element name or id: a global `aside` rule reached into
  everything that used the tag.

Browser tests use twelve workers because software 3D shares the CPU.
Editor data flow and save semantics: [docs/editor.md](../docs/editor.md).
