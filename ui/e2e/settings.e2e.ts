// The settings: what is saved reaches the server, storage, updates, the controls.
import {centre, expect, openSettings, test} from "./fixtures";

const saved = async (page: import("@playwright/test").Page) => (await page.request.get("/api/settings")).json();

test("Map2Lap weather effects can be disabled persistently in the Map2Lap settings tab", async ({page}) => {
  await page.goto('/');
  await openSettings(page, 'Map2Lap');
  const toggle = page.getByRole('checkbox', {name: 'Map2Lap weather effects', exact: true});
  await expect(toggle).toBeChecked();
  await toggle.uncheck();
  await expect.poll(async () => (await saved(page)).weather_effects).toBe(false);
  await page.reload();
  await openSettings(page, 'Map2Lap');
  await expect(toggle).not.toBeChecked();
  const bad = await page.request.post('/api/settings', {data: {weather_effects: 'false'}});
  expect(bad.status()).toBe(400);
  expect((await saved(page)).weather_effects).toBe(false);
  await toggle.check();
  await expect.poll(async () => (await saved(page)).weather_effects).toBe(true);
});

test("Editor settings put build files and view first, with enough room for the grouped keyboard reference", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "Editor");
  const dialog = page.getByRole("dialog"), panel = dialog.getByRole("tabpanel");
  await expect(panel.getByRole("heading", {level: 3})).toHaveText(["Build files", "3D view", "Controls", "Keys and mouse"]);
  await expect(page.getByLabel("Keep build files")).toBeInViewport();
  await expect(page.getByLabel("Memory limit")).toBeInViewport();
  const keys = page.locator("#editor-keys");
  for (const name of ["Camera", "Objects", "Terrain", "AI", "Tool options", "General"]) {
    await expect(keys.getByRole("table", {name, exact: true})).toBeAttached();
  }
  const ai = keys.getByRole("table",{name:"AI",exact:true});
  for (const row of ["1 Move line","2 AI waypoint","3 Danger zone","4 Corner speed","5 Braking","6 Speed limit"]) {
    await expect(ai.getByRole("row",{name:row,exact:true})).toBeAttached();
  }
  await dialog.screenshot({path: test.info().outputPath("settings-editor-desktop.png")});
  for (const row of ["K Camera tool: follow the route or ride automatically", "W A S D Move over the ground, at the same height",
    "Right click Its menu: Move, Duplicate, Mark all of its sort, Delete", "Ctrl+Z Undo", "Ctrl+Shift+Z, Ctrl+Y Redo", "Ctrl+S Save the track"]) {
    const entry = keys.getByRole("row", {name: row, exact: true});
    await entry.scrollIntoViewIfNeeded();
    await expect(entry).toBeInViewport();
  }
  await dialog.screenshot({path: test.info().outputPath("settings-keys-desktop.png")});
  await page.getByLabel("Memory limit").fill("12");
  await page.setViewportSize({width: 390, height: 640});
  const box = (await dialog.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await keys.getByRole("row", {name: "Ctrl+S Save the track", exact: true}).scrollIntoViewIfNeeded();
  await expect(keys.getByRole("row", {name: "Ctrl+S Save the track", exact: true})).toBeInViewport();
  await page.getByRole("button", {name: "Close settings"}).click();
  await openSettings(page, "Editor");
  await expect(page.getByLabel("Memory limit")).toHaveValue("12");
});

test("Map2Lap settings no longer choose a car", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "Map2Lap");
  const panel = page.getByRole("dialog", {name: "Settings"}).getByRole("tabpanel");
  await expect(panel.getByRole("heading", {level: 3})).toHaveText(["Weather"]);
  await expect(panel.getByRole("combobox", {name: "Car"})).toHaveCount(0);
});

test("the settings tab line slides to the active tab and respects reduced motion", async ({page}) => {
  await page.goto("/");
  const railLine = page.getByTestId("nav-indicator");
  const duration = await railLine.evaluate(line => getComputedStyle(line).transitionDuration);
  await openSettings(page, "General");
  const tabs = page.getByRole("dialog", {name: "Settings"}).getByRole("tablist");
  const line = tabs.getByTestId("settings-tab-indicator");
  const checkPosition = async (name: string) => {
    const button = tabs.getByRole("tab", {name, exact: true});
    await button.click();
    await expect(button).toHaveAttribute("aria-selected", "true");
    const target = await centre(button);
    await expect.poll(async () => Math.abs((await centre(line)).x - target.x)).toBeLessThan(1);
  };
  await expect(line).toHaveCSS("transition-duration", duration);
  await checkPosition("Editor");
  await page.emulateMedia({reducedMotion: "reduce"});
  await expect(line).toHaveCSS("transition-duration", "0s");
  await checkPosition("Map2Lap");
});

test("the CPU share is saved when let go, its line follows", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "General");
  const slider = page.getByLabel("CPU usage");
  expect((await saved(page)).cores).toBe(75);
  await slider.focus();
  await page.keyboard.press("ArrowLeft");
  const value = Number(await slider.inputValue());
  await expect.poll(async () => (await saved(page)).cores).toBe(value);
  await expect(page.getByRole("dialog")).toContainText(`${value} %`);
  await expect(page.getByRole("dialog")).toContainText(/Up to \d+ of \d+ threads/);
});

test("the map data's limit is saved, Clear asks and clears", async ({page, backend}) => {
  await page.goto("/");
  await openSettings(page, "General");
  await page.getByLabel("Map data limit").selectOption("50");
  await expect.poll(async () => (await saved(page)).cache_gb).toBe(50);
  await expect(page.getByRole("dialog")).toContainText("5 MB");
  await page.getByRole("button", {name: "Clear now"}).click();
  await expect.poll(backend.calls).toContainEqual(["map data cleared"]);
});

test("the debug app goes into the AC folder and out again", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "General");
  const box = page.getByLabel("Track Debug app in Assetto Corsa");
  await box.check();
  await expect.poll(async () => (await saved(page)).debug_app).toBe(true);
  await box.uncheck();
  await expect.poll(async () => (await saved(page)).debug_app).toBe(false);
});

test("build files: kept by default, the switch is saved, Delete empties them, a note says why they matter", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "Editor");
  const box = page.getByLabel("Keep build files");
  await expect(box).toBeChecked();
  await expect(page.getByRole("dialog")).toContainText("the build log and intermediate files");
  await box.uncheck();
  await expect.poll(async () => (await saved(page)).clean).toBe(true);
  await box.check();
  await expect(page.getByRole("dialog")).toContainText(/All build files: [1-9]\d* MB/);
  await page.getByRole("button", {name: "Delete"}).click();
  await expect(page.getByRole("dialog")).toContainText(/All build files: 0 MB/);
  const {tracks} = await (await page.request.get("/api/tracks")).json();
  expect(tracks.map((t: {build_files: boolean}) => t.build_files)).toEqual([false, false, false]);
});

test("the AC folder keeps a refused path editable and leaves the saved installation in use", async ({page}) => {
  await page.goto("/");
  await openSettings(page);
  const field = page.getByLabel("Assetto Corsa folder");
  const before = await field.inputValue();
  await expect(page.locator("#ac-status")).toContainText("Assetto Corsa found");
  const missing = before + "/no-such-folder";
  await field.fill(missing);
  await field.press("Enter");
  await expect(field).toHaveAttribute("aria-invalid", "true");
  await expect(field).toHaveValue(missing);
  await expect(page.locator("#ac-status")).toContainText(before);
  expect((await saved(page)).ac_path).toBe(before);
  await page.getByLabel("Map data limit").selectOption("50");
  await expect.poll(async () => (await saved(page)).cache_gb).toBe(50);
  await expect(field).toHaveValue(missing);
  await expect(page.getByRole("button", {name: "Revert", exact: true})).toBeVisible();
  await page.getByRole("button", {name: "Revert", exact: true}).click();
  await expect(field).toHaveValue(before);
  await expect(page.locator("#ac-status")).toContainText("Assetto Corsa found");
});

test("the AC folder accepts an Explorer path with quotes on blur and reloads the clean path", async ({page}) => {
  await page.goto("/");
  await openSettings(page);
  const field = page.getByLabel("Assetto Corsa folder");
  const before = await field.inputValue();
  await field.fill(` "${before}" `);
  const response = page.waitForResponse(r => r.url().endsWith("/api/settings") && r.request().method() === "POST");
  await page.getByText("Installation", {exact: true}).click();
  expect((await response).ok()).toBe(true);
  await expect(field).toHaveValue(before);
  await page.reload();
  await openSettings(page);
  await expect(field).toHaveValue(before);
});

test("the AC folder picker can retry a blocked save without sending the half-typed path", async ({page}) => {
  const before = (await saved(page)).ac_path;
  const choice = before + "/.";
  const requests: string[] = [];
  await page.route("**/api/browse", route => route.fulfill({json: {path: choice}}));
  await page.route("**/api/settings", async route => {
    if (route.request().method() === "POST") {
      requests.push(route.request().postDataJSON().ac_path);
      if (requests.length === 1) return route.fulfill({status: 500, json: {error: "Cannot write settings.json"}});
    }
    return route.continue();
  });
  await page.goto("/");
  await openSettings(page);
  const field = page.getByLabel("Assetto Corsa folder");
  await field.fill("unfinished");
  await page.getByRole("button", {name: /Browse/}).click();
  await expect(page.locator("#ac-status")).toContainText("Cannot write settings.json");
  await expect(field).toHaveValue(choice);
  expect(requests).toEqual([choice]);
  await page.getByRole("button", {name: "Try again", exact: true}).click();
  await expect(page.locator("#ac-status")).toContainText("Assetto Corsa found");
  await expect(field).toHaveValue(before);
  expect(requests).toEqual([choice, choice]);
});

test("the AC folder never gives a draft to CSP and a delayed reply cannot replace newer typing", async ({page}) => {
  await page.goto("/");
  await openSettings(page);
  const field = page.getByLabel("Assetto Corsa folder");
  const original = await field.inputValue();
  const pending = Promise.withResolvers<void>();
  const received = Promise.withResolvers<void>();
  const answered = page.waitForResponse(r => r.url().endsWith("/api/settings") && r.request().method() === "POST");
  let probes = 0;
  await page.route("**/api/csp", route => { probes++; return route.continue(); });
  await page.route("**/api/settings", async route => {
    received.resolve();
    await pending.promise;
    await route.continue();
  });
  try {
    await field.fill(original + "/.");
    await field.press("Enter");
    await received.promise;
    await field.fill("another choice");
  } finally {
    pending.resolve();
  }
  await (await answered).finished();
  await expect(page.locator("#ac-status")).toContainText("Press Enter");
  await expect(field).toHaveValue("another choice");
  expect(probes).toBe(0);
});

test("updates: up to date, then a newer one shows in the head and links its notes", async ({page, backend}) => {
  await page.goto("/");
  await openSettings(page);
  await expect(page.locator("#upd-status")).toContainText("Up to date");
  await expect(page.getByTestId("nav-settings").getByText("!", {exact: true})).toHaveCount(0);
  await backend.post("/__test/release", {version: "99.0.0", url: "https://example.invalid/notes", archive: null});
  await page.getByRole("button", {name: "Check for updates"}).click();
  await expect(page.locator("#upd-status")).toContainText("Map2Lap 99.0.0 is out");
  await expect(page.getByTestId("nav-settings").getByText("!", {exact: true})).toBeVisible();
  await expect(page.locator("#upd-status").getByRole("link")).toHaveAttribute("href", "https://example.invalid/notes");
  await page.keyboard.press("Escape");
  await page.getByRole("button", {name: "v99.0.0 available"}).click();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("the controls' sliders are kept over a reload, Reset brings the defaults", async ({page}) => {
  await page.goto("/");
  await openSettings(page, "Editor");
  const reset = page.getByRole("button", {name: "Reset to defaults"});
  await expect(reset).toBeDisabled();
  for (const label of ["Move (W A S D)", "Turn and tilt (hold the wheel)", "Zoom (wheel)"]) {
    await expect(page.getByLabel(label)).toHaveValue("50");
    await page.getByLabel(label).fill("80");
  }
  await page.getByLabel("Memory limit").fill("16");
  await page.getByLabel("Invert up and down").check();
  await page.reload();
  await openSettings(page, "Editor");
  await expect(page.getByLabel("Move (W A S D)")).toHaveValue("80");
  await expect(page.getByLabel("Memory limit")).toHaveValue("16");
  await expect(page.getByLabel("Invert up and down")).toBeChecked();
  await page.getByRole("button", {name: "Reset to defaults"}).click();
  await expect(page.getByLabel("Move (W A S D)")).toHaveValue("50");
  await expect(page.getByLabel("Memory limit")).toHaveValue("8");
  await expect(page.getByLabel("Invert up and down")).not.toBeChecked();
});

test("broken stored controls give the defaults", async ({page}) => {
  await page.goto("/");
  await page.evaluate(() => localStorage.setItem("map2lap.controls", "broken{"));
  await page.reload();
  await openSettings(page, "Editor");
  await expect(page.getByLabel("Move (W A S D)")).toHaveValue("50");
});
