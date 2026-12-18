import type {Page} from "@playwright/test";
import {expect, test} from "./fixtures";

const card = (page: Page) => page.getByRole("region", {name: "Multiplayer session"});

test("a driver can give up their place in the open queue", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await card(page).hover();
  await expect(card(page).getByText("Next race", {exact: true})).toBeVisible({timeout: 3000});
  await card(page).getByRole("button", {name:"Install race track"}).click();
  await expect(page.getByRole("button", {name:"Test dice"})).toHaveCount(0);
  await card(page).getByRole("button", {name:"Qualifying"}).click();
  await page.getByRole("button", {name:"Roll dice"}).click();
  await page.getByRole("button", {name:"Done"}).click();
  await page.getByRole("region", {name:"Multiplayer session"}).hover();
  await card(page).getByRole("button", {name:"Leave queue"}).click();
  await expect(page.getByText("No players entered yet.")).toBeVisible();
  for (const surface of [card(page), page.getByTestId("workspace-panel")]) {
    const out = surface.getByRole("button", {name: "Out this round", exact: true});
    await expect(out).toBeVisible();
    await expect(out).toBeDisabled();
  }
});

test("install, roll once, then launch the assigned AC session without an admin or visible password", async ({page, backend}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Multiplayer", exact: true}).click();
  const controls = page.getByTestId("workspace-panel");
  await expect(controls.getByRole("region", {name: "Race track"}).getByText("Next race", {exact: true})).toBeVisible({timeout: 3000});
  await expect(controls.getByText("Registration closes in")).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  const car = controls.getByRole("combobox", {name: "Car", exact: true});
  await expect(car).toBeVisible({timeout: 3000});
  await car.selectOption("car_b");
  await controls.getByRole("button", {name: "Install race track"}).click();
  const qualifying = controls.getByRole("button", {name: "Qualifying"});
  await expect(qualifying).toBeVisible();
  const startingGrid = controls.getByRole("region", {name: "Starting grid"});
  await expect(startingGrid.getByText("Roll", {exact: true})).toBeVisible({timeout: 3000});
  await expect(startingGrid.getByText(/\d+ \/ \d+ players/)).toHaveCount(0);
  const grid = (await startingGrid.boundingBox())!;
  const button = (await qualifying.boundingBox())!;
  expect(button.y).toBeGreaterThanOrEqual(grid.y + grid.height);
  expect((await car.boundingBox())!.y).toBeGreaterThanOrEqual(button.y + button.height);
  await qualifying.click();
  const dialog = page.getByRole("dialog", {name: "Qualifying"});
  await expect(dialog.getByText("Roll: -", {exact: true})).toBeVisible();
  await expect(dialog.getByText("Starting place: -", {exact: true})).toBeVisible();
  await dialog.getByRole("button", {name: "Cancel"}).click();
  await expect(dialog).toBeHidden();
  await controls.getByRole("button", {name: "Qualifying"}).click();
  await dialog.getByRole("button", {name: "Roll dice"}).click();
  await expect(dialog.getByRole("button", {name: "Cancel"})).toBeDisabled();
  await expect(dialog.getByText("Starting place: 1", {exact: true})).toBeVisible({timeout: 10_000});
  await expect(dialog.getByText("Roll: 63", {exact: true})).toBeVisible();
  await dialog.getByRole("button", {name: "Done"}).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("region", {name: "Multiplayer session"})).toContainText("Queued");
  await expect(controls.getByText(/^Starting place /)).toHaveCount(0);
  await backend.post("/__test/close-grid");
  await expect(controls.getByText(/Assigned car/)).toBeVisible({timeout: 10_000});
  expect(JSON.stringify(await (await page.request.get("/api/multiplayer")).json())).not.toContain("private-e2e-ticket");
  await controls.getByRole("button", {name:"Join in Assetto Corsa"}).click();
  await expect.poll(backend.calls).toContainEqual(["online","203.0.113.42","m2l_delta","car_b"]);
  await expect.poll(backend.calls).toContainEqual(["race weather","2","autumn",true]);
  await expect(controls.getByText("Assetto Corsa launched")).toBeVisible();
  await backend.post("/__test/ac-running", {running:false});
});

test("spectators see the running race live: cars on the map and places with their gaps", async ({page}) => {
  const car = {kind:"ai", heading_deg:90, progress_m:300, gap_leader_ms:null, total_ms:null};
  const current = {race_id:"r1", track:"m2l_delta", track_version:1, timeMinutes:1350, phase:"racing", start_at_ms:Date.now()-60000};
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    await route.fulfill({response, json:{...await response.json(), timeMinutes:450, current}});
  });
  // the stream as the local server sends it: one view, then the stream ends and the page's EventSource asks again
  let state = "waiting", elapsed = -1000;
  await page.route("**/api/multiplayer/live", r => r.fulfill({contentType:"text/event-stream", body:`retry: 1000\n\ndata: ${
    JSON.stringify({...current, state, server_time_ms:current.start_at_ms + elapsed, cars:[
      {...car, slot:2, place:1, name:"Lea", kind:"player", at:[47.001, 11.001], gap_ahead_ms:null},
      {...car, slot:1, place:2, name:"AI 0", at:[47.0, 11.0], gap_ahead_ms:1849, gap_leader_ms:1849},
      {...car, slot:0, place:3, name:"AI 1", at:null, gap_ahead_ms:null, gap_leader_ms:null}]})}\n\n`}));
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await expect(page.getByRole("button", {name: "Refresh", exact: true})).toHaveCount(0);
  const right = page.getByRole("complementary", {name:"Race details"});
  await expect(right.getByText("22:30", {exact:true})).toBeVisible({timeout:3000});
  await expect(page.getByTestId("workspace-panel").getByText("07:30", {exact:true})).toBeVisible();
  const live = right.getByRole("region", {name:"Live race"});
  await expect(live.getByText("On the grid")).toBeVisible();
  await expect(live.getByText(/[↑↓]/)).toHaveCount(0);
  state = "racing";
  elapsed = 61999;
  await expect(live.getByText("Race time 1:01")).toBeVisible();
  elapsed = 62000;
  await expect(live.getByText("Race time 1:02")).toBeVisible();
  await expect(live.getByRole("listitem")).toHaveText([/1\s*Lea\s*↑\s*2\s*Leader/, /2\s*AI 0\s*AI\s*\+1\.8 s/, /3\s*AI 1\s*AI\s*↓\s*2\s*—/]);
  await expect(page.locator(".leaflet-marker-pane").getByText("1", {exact:true})).toBeVisible();
  await expect(page.locator(".leaflet-marker-pane").getByText("2", {exact:true})).toBeVisible();
  await expect(page.locator(".leaflet-marker-pane").getByText("3", {exact:true})).toHaveCount(0);
});

test("the next grid's registration: open while a race runs, then closing with its time, closed or paused", async ({page}) => {
  let registration = "open";
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const json = await response.json();
    const closes = registration === "closing" ? json.scheduled_ms
      : registration === "closed" ? json.server_time_ms - 1000 : null;
    await route.fulfill({response, json: {...json, registration, scheduled_ms: closes}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  const controls = page.getByTestId("workspace-panel");
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  const track = controls.getByRole("region", {name: "Race track"});
  await expect(track).toContainText(/Registration\s*Open/);
  const open = track.getByText("Open", {exact: true});
  const successColor = await open.evaluate(el => {
    const probe = document.createElement("span");
    probe.style.color = "var(--ok)";
    el.append(probe);
    const color = getComputedStyle(probe).color;
    probe.remove();
    return color;
  });
  await expect(open).toHaveCSS("color", successColor, {timeout: 1000});
  await expect(card(page).getByRole("button", {name: "Qualifying"})).toBeEnabled();
  registration = "closing";
  await expect(track).toContainText(/Registration closes in\s*1[45]:\d\d/, {timeout: 10_000});
  registration = "closed";
  await expect(track).toContainText(/Registration\s*Closed/, {timeout: 10_000});
  await expect(card(page).getByRole("button", {name: "Registration closed"})).toBeDisabled();
  registration = "paused";
  await expect(track).toContainText(/Registration\s*Paused/, {timeout: 10_000});
  await expect(card(page).getByRole("button", {name: "Registration paused"})).toBeDisabled();
});

test("only a visible official race map subscribes to live positions", async ({page}) => {
  // Count open browser subscriptions, including closes, independently of the test site's race state.
  await page.addInitScript(() => {
    let count = 0;
    class Subscription {
      onmessage = null;
      constructor(url: string) {
        if (url !== "/api/multiplayer/live") throw new Error("Unexpected event stream " + url);
        document.documentElement.dataset.liveCount = String(++count);
      }
      close() { document.documentElement.dataset.liveCount = String(--count); }
    }
    Object.defineProperty(window, "EventSource", {value: Subscription});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  const active = () => page.evaluate(() => Number(document.documentElement.dataset.liveCount ?? 0));
  await expect.poll(active).toBe(1);
  await page.getByRole("button", {name: "Lobbies"}).click();
  await expect.poll(active, {timeout: 3000}).toBe(0);
  await page.getByRole("button", {name: "Map2Lap", exact: true}).click();
  await expect.poll(active).toBe(1);
  const visibility = (value: DocumentVisibilityState) => page.evaluate(state => {
    Object.defineProperty(document, "visibilityState", {configurable: true, value: state});
    document.dispatchEvent(new Event("visibilitychange"));
  }, value);
  await visibility("hidden");
  await expect.poll(active).toBe(0);
  await visibility("visible");
  await expect.poll(active).toBe(1);
  await page.getByTestId("nav-my-tracks").click();
  await expect.poll(active).toBe(0);
});

test("a reconnect notice preserves a valid Join and the countdown still closes it", async ({page}) => {
  const raceId = "race-1";
  let silent = 4;
  let startAt: number | undefined;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    startAt ??= grid.server_time_ms + 120000;
    await route.fulfill({response, json: {...grid, feed: {state: "connecting", silent_s: silent},
      installed: true, join: {track: grid.track, track_version: 1, race_id: raceId, slot: 1, start_at_ms: startAt,
        car: grid.cars[0], installed: true, car_installed: true}}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  const join = page.getByTestId("workspace-panel").getByRole("button", {name: "Join in Assetto Corsa"});
  const notice = page.getByText("Race service unavailable. Reconnecting…");
  await expect(join).toBeEnabled();
  await expect(notice).toBeHidden();
  silent = 12;
  await expect(notice).toBeVisible({timeout: 4000});
  await expect(join).toBeEnabled();
  startAt = 1;
  await expect(join).toBeHidden();
});

test("the Editor session card qualifies, changes the queued car and opens for Join across workspaces", async ({page, backend}) => {
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const session = page.getByRole("region", {name: "Multiplayer session"});
  await expect(session).toBeVisible();
  await session.hover();
  await session.getByRole("button", {name: "Install race track"}).click();
  await session.getByRole("button", {name: "Qualifying"}).click();
  await page.getByRole("button", {name: "Roll dice"}).click();
  await page.getByRole("button", {name: "Done"}).click();
  await page.getByTestId("nav-my-tracks").click();
  await expect(session.getByRole("button", {name: /Queued · P1/})).toContainText(/\d+:\d\d/);
  await expect(session.getByRole("button", {name: "Leave queue"})).toBeHidden();
  await session.hover();
  await expect(session).toContainText("Starting place 1");
  await expect(session).toContainText("Roll 63");
  await session.getByRole("combobox", {name: "Car", exact: true}).selectOption("car_b");
  await expect.poll(async () => (await (await page.request.get("/api/multiplayer")).json()).entry).toMatchObject({car: "car_b", roll: 63});
  await page.mouse.move(10, 10);
  await backend.post("/__test/close-grid");
  await expect(session.getByRole("button", {name: "Join in Assetto Corsa"})).toBeEnabled();
  await expect(session).toContainText("car_b");
});

test("the queue countdown expands before a ticket arrives, and the ticket unlocks Join", async ({page}) => {
  let phase: "open" | "closing" | "ticket" = "open";
  let closes = 0;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    if (phase === "closing" && !closes) closes = grid.server_time_ms + 1500;
    await route.fulfill({response, json: {...grid, installed: true, registration: phase === "open" ? "open" : "closing",
      scheduled_ms: closes || null, entry: phase === "ticket" ? null : {roll: 35, name: "Driver", car: "car_a"},
      join: phase !== "ticket" ? null : {race_id: "r1", track: grid.track, slot: 2, car: "car_a", installed: true,
        car_installed: true, start_at_ms: grid.server_time_ms + 60000}}});
  });
  await page.goto("/");
  const session = card(page);
  await expect(session.getByRole("button", {name: /Queued/})).toHaveAttribute("aria-expanded", "false");
  await expect(session.getByText("Waiting for the current race to finish.")).toHaveCount(0, {timeout: 2000});
  phase = "closing";
  await expect(session.getByRole("button", {name: /Queued.*0:0/})).toBeVisible();
  await expect(session.getByRole("button", {name: "Join in Assetto Corsa"})).toBeDisabled({timeout: 5000});
  phase = "ticket";
  await expect(session.getByRole("button", {name: "Join in Assetto Corsa"})).toBeEnabled();
});

test("qualifying errors appear in the notification stack from the Editor", async ({page}) => {
  await page.route("**/api/multiplayer/roll", route => route.fulfill({status: 409, json: {error: "Grid just closed."}}));
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  await card(page).getByRole("button", {name: "Qualifying"}).click();
  await page.getByRole("button", {name: "Roll dice"}).click();
  await expect(page.getByRole("dialog", {name: "Qualifying"})).toBeHidden();
  await expect(page.getByRole("alert")).toContainText("Grid just closed.");
});

test("the two race countdowns change color in opposite directions, including in the session card", async ({page}) => {
  let left = 60_000, ticket = false;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    const end = grid.server_time_ms + left;
    const current = {race_id: "r1", phase: "waiting", start_at_ms: end, countdown_ms: 60_000, track: grid.track};
    await route.fulfill({response, json: {...grid, installed: true, scheduled_ms: end, registration_ms: 60_000,
      current, entry: ticket ? null : {roll: 35, name: "Driver", car: "car_a"},
      join: ticket ? {...current, slot: 1, car: "car_a", car_installed: true, installed: true} : null}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  const next = page.getByTestId("workspace-panel").getByText("Registration closes in", {exact: true}).locator("+ dd");
  const green = page.getByLabel("Race details").getByText("Green in", {exact: true}).locator("+ dd");
  const badge = card(page).getByRole("button", {name: /Multiplayer session:/}).getByText(/\d+:\d+/);
  // Canvas resolves both theme variables and CSS color interpolation to the displayed sRGB channels.
  const color = (clock: typeof next) => clock.evaluate(el => {
    const ctx = document.createElement("canvas").getContext("2d")!;
    ctx.fillStyle = getComputedStyle(el).color;
    ctx.fillRect(0, 0, 1, 1);
    const [red, green] = ctx.getImageData(0, 0, 1, 1).data;
    return red - green;
  });
  await expect.poll(() => color(next)).toBeLessThan(0);
  await expect.poll(() => color(green)).toBeGreaterThan(0);
  await expect.poll(() => color(badge)).toBeLessThan(0);
  const early = await color(next);
  left = 30_000;
  await expect.poll(() => color(next)).toBeGreaterThan(early + 10);
  const middle = await color(next);
  left = 2_500;
  await expect.poll(() => color(next)).toBeGreaterThan(middle + 10);
  await expect.poll(() => color(badge)).toBeGreaterThan(0);
  await expect.poll(() => color(green)).toBeLessThan(0);
  ticket = true;
  await expect.poll(() => color(badge)).toBeLessThan(0);
});

test("race map offers installation in 2D and defaults to the installed track with live cars in 3D", async ({page}) => {
  let started = false, waiting = true;
  const carFiles: string[] = [];
  page.on("response", r => {
    if (r.ok() && r.url().includes("/api/multiplayer/car/")) carFiles.push(r.url());
  });
  let position: number[] | null = [128, 1, -40], aiZ = -37;
  const assets: string[] = [];
  page.on("request", r => { if (r.url().includes("/api/multiplayer/track/")) assets.push(r.url()); });
  await page.route("**/api/multiplayer/live", r => r.fulfill({contentType: "text/event-stream",
    body: `retry: 250\n\ndata: ${JSON.stringify(!started ? {state: "idle", cars: []} : {race_id: "one", track: "m2l_delta", track_version: 1,
      state: waiting ? "waiting" : "racing", server_time_ms: Date.now(), cars: [{slot: 0, name: "Lea", kind: "player", place: 1,
        heading_deg: 90, position: waiting ? null : position, at: [47, 12]},
        {slot: 1, name: "AI", kind: "ai", place: 2, heading_deg: 90, position: waiting ? null : [122, 1, aiZ], at: [47, 12]}]})}\n\n`}));
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  const bar = page.getByRole("toolbar", {name: "Race view"});
  const camera = bar.getByRole("combobox", {name: "Camera", exact: true});
  await expect(camera).toHaveCount(0);
  await bar.getByRole("button", {name: "3D view"}).click();
  const notice = page.getByLabel("Notifications").getByRole("status").filter({hasText: "3D view"});
  await expect(notice).toContainText(/install/i);
  await expect(bar.getByRole("button", {name: "2D map"})).toHaveAttribute("aria-pressed", "true");
  await notice.getByRole("button", {name: "Dismiss notification"}).click();
  await expect(notice).toBeHidden();
  expect(assets).toHaveLength(0);
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  const scene = page.getByRole("region", {name: "3D race view"});
  await expect(bar.getByRole("button", {name: "3D view"})).toHaveAttribute("aria-pressed", "true");
  await bar.getByRole("button", {name: "2D map"}).click();
  await expect(scene).toHaveCount(0);
  const mapBox = (await page.locator(".leaflet-container").boundingBox())!;
  const barBox = (await bar.boundingBox())!;
  expect(Math.abs(barBox.x + barBox.width / 2 - mapBox.x - mapBox.width / 2)).toBeLessThan(2);
  expect(mapBox.y + mapBox.height - barBox.y - barBox.height).toBeCloseTo(12, 0);
  await page.getByTestId("nav-my-tracks").click();
  await page.getByTestId("nav-multiplayer").click();
  await expect(bar.getByRole("button", {name: "3D view"})).toHaveAttribute("aria-pressed", "true");
  await expect(scene.getByRole("status")).toHaveCount(0);
  await expect(scene.locator("canvas:not([aria-hidden])")).toBeVisible();
  // The right mouse button pans the editor camera, including in spectator mode.
  expect(await scene.locator("canvas:not([aria-hidden])").evaluate(canvas =>
    canvas.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true})))).toBe(false);
  await expect(scene.getByRole("status")).toHaveCount(0);
  // The installed CSP bank supplies the scenery before the race sends any live positions.
  await expect.poll(() => assets.some(url => url.includes("/parked/"))).toBe(true);
  const label = scene.getByText("1 · Lea");
  await expect(label).toHaveCount(0);
  started = true;
  await expect.poll(() => carFiles.filter(url => url.includes("/image?")).length).toBe(2);
  expect(carFiles.filter(url => url.includes("/geometry?"))).toHaveLength(1);
  await expect(label).toHaveCount(0);
  waiting = false;
  await expect(label).toBeVisible();
  expect(assets.some(url => url.includes("/mesh/"))).toBe(true);
  expect(assets.some(url => /\/meshes\/\d+,\d+/.test(url))).toBe(true);
  const ai = scene.getByText("2 · AI");
  const x = async () => (await ai.boundingBox())!.x;
  const follow = bar.getByRole("combobox", {name: "Follow"});
  await expect(follow).toHaveValue("leader", {timeout: 2000});
  await expect(camera).toHaveValue("follow");
  await follow.selectOption({label: "Free camera"});
  await expect(camera).toBeDisabled();
  const aiAtRest = await x(), driverX = async () => (await label.boundingBox())!.x;
  const before = await driverX();
  position = [128, 1, -35];
  await expect.poll(async () => Math.abs(await driverX() - before)).toBeGreaterThan(10);
  expect(await x()).toBeCloseTo(aiAtRest, 0);

  await follow.selectOption({label: "2 · AI"});
  await expect.poll(async () => Math.abs(await x() - aiAtRest)).toBeGreaterThan(10);
  const followedX = await x(), otherX = await driverX();
  aiZ -= 5;
  await expect.poll(async () => Math.abs(await driverX() - otherX)).toBeGreaterThan(10);
  expect(await x()).toBeCloseTo(followedX, 0);
  await camera.selectOption({label: "Ego"});
  await expect(ai).toBeHidden();
  await camera.selectOption({label: "Follow"});
  await expect(ai).toBeVisible();
  position = null;
  await expect(label).toHaveCount(0);
  await page.getByRole("button", {name: "2D map", exact: true}).click();
  await expect(scene).toHaveCount(0);
  await expect(page.locator(".leaflet-marker-pane").getByText("1", {exact: true})).toBeVisible();
});

test("a different installed version stays in 2D and the prompt identifies the required version", async ({page}) => {
  let version = 1;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    await route.fulfill({response, json: {...grid, track_version: version}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await page.getByTestId("workspace-panel").getByRole("button", {name: "Install race track"}).click();
  const three = page.getByRole("button", {name: "3D view"});
  const two = page.getByRole("button", {name: "2D map"});
  await expect(three).toHaveAttribute("aria-pressed", "true");
  version = 2;
  await expect(two).toHaveAttribute("aria-pressed", "true");
  await three.click();
  const notice = page.getByLabel("Notifications").getByRole("status").filter({hasText: "3D view"});
  await expect(notice).toContainText("v2");
  await two.click();
  version = 1;
  await expect(page.getByTestId("workspace-panel").getByRole("region", {name: "Race track"})).toContainText("v1");
  await expect(two).toHaveAttribute("aria-pressed", "true");
  await expect(notice).toBeHidden();
});

test("3D keeps the finished course when the next track is missing", async ({page}) => {
  let finished = false;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    await route.fulfill({response, json: {...grid,
      current: {track: "m2l_delta", race_id: "one", track_version: 1, phase: finished ? "finished" : "waiting"},
      ...(finished && {track: "m2l_next", installed: false})}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  const bar = page.getByRole("toolbar", {name: "Race view"});
  await bar.getByRole("button", {name: "3D view"}).click();
  const scene = page.getByRole("region", {name: "3D race view"});
  await expect(scene.locator("canvas:not([aria-hidden])")).toBeVisible();
  const canvas = await scene.locator("canvas:not([aria-hidden])").elementHandle();
  finished = true;
  await expect(page.getByLabel("Race details").getByText("Finished", {exact: true})).toBeVisible();
  await expect(bar.getByRole("button", {name: "3D view"})).toHaveAttribute("aria-pressed", "true");
  expect(await canvas!.evaluate(el => el.isConnected)).toBe(true);
});

/** Read the sky colour the race renderer used to clear its WebGL canvas. */
function raceSky(page: Page) {
  return page.getByRole("region", {name: "3D race view"}).locator("canvas").evaluate((el: HTMLCanvasElement) => {
    const gl = el.getContext("webgl2")!;
    return [...gl.getParameter(gl.COLOR_CLEAR_VALUE) as Float32Array].slice(0, 3);
  });
}

test("the 3D sky follows the active grid's weather and AC sun angle", async ({page}) => {
  let round = 0;
  const setups = [{kind: "dry", angle: 0}, {kind: "rain", angle: 0}, {kind: "dry", angle: -192}];
  await page.route("**/api/multiplayer/appearance", route => {
    const {kind, angle} = setups[round];
    return route.fulfill({json: {race_id: String(round), cars: [], sun_angle: angle,
      conditions: {kind, intensity: kind === "dry" ? "light" : "heavy", season: "summer", fog: false,
        airTemperature: 20, roadTemperature: 26, windSpeed: 0, windDirection: 0}}});
  });
  await page.route("**/api/multiplayer/live", route => route.fulfill({contentType: "text/event-stream",
    body: `retry: 200\n\ndata: ${JSON.stringify({race_id: String(round), state: "waiting", track: "m2l_delta",
      track_version: 1, server_time_ms: Date.now(), cars: [{slot: 0, place: 1, name: "AI", position: null}]})}\n\n`}));
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  await page.getByRole("button", {name: "3D view"}).click();
  const scene = page.getByRole("region", {name: "3D race view"});
  const canvas = scene.locator("canvas:not([aria-hidden])");
  await expect(canvas).toBeVisible();
  await expect(scene.getByRole("status")).toHaveCount(0);
  const clear = await raceSky(page);
  round = 1;
  await expect.poll(() => raceSky(page)).not.toEqual(clear);
  round = 2;
  await expect.poll(async () => Math.max(...await raceSky(page))).toBeLessThan(.25);
});

test("the scheduled course previews its weather before a grid exists", async ({page}) => {
  let raining = false, timeMinutes = 960, appearanceReads = 0;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    await route.fulfill({response, json: {...grid, timeMinutes, conditions: {kind: raining ? "rain" : "dry",
      intensity: raining ? "heavy" : "light", season: "summer", fog: false, airTemperature: 20,
      roadTemperature: 26, windSpeed: 0, windDirection: 0}}});
  });
  page.on("request", r => { if (r.url().endsWith("/api/multiplayer/appearance")) appearanceReads++; });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await card(page).hover();
  await card(page).getByRole("button", {name: "Install race track"}).click();
  await expect(page.getByRole("button", {name: "3D view"})).toHaveAttribute("aria-pressed", "true");
  const scene = page.getByRole("region", {name: "3D race view"});
  const canvas = scene.locator("canvas:not([aria-hidden])");
  await expect(canvas).toBeVisible();
  await expect(scene.getByRole("status")).toHaveCount(0);
  const clear = await raceSky(page);
  raining = true;
  await expect.poll(() => raceSky(page)).not.toEqual(clear);
  timeMinutes = 0;
  await expect.poll(async () => Math.max(...await raceSky(page))).toBeLessThan(.25);
  expect(appearanceReads).toBe(0);
});
