// The Editor: a track in 3D, the camera, the hover box, loading and its faults.
import {centre, dragMouse, expect, openEditor as loadEditor, openSettings, scene, stillView, test, VIEW_ALONE} from "./fixtures";

const box = (page: import("@playwright/test").Page) => page.locator("#hover-box");

test("the Editor filters File by source and previews the selected Kunos layout", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const editor = page.locator("#editor");
  await expect(editor.locator("#edit-track option")).toHaveText(["Choose a track", "Alpha Test", "Beta Test", "Gamma Old"]);
  await editor.getByRole("button", {name: "Kunos", exact: true}).click();
  await expect(editor.locator("#edit-track option")).toHaveText(["Choose a track", "Brands Hatch - Gp", "Brands Hatch - Indy"]);
  await editor.locator("#edit-track").selectOption({label: "Brands Hatch - Indy"});
  await expect(editor.locator("#edit-status")).toContainText("parts loaded");
  await expect(editor.getByText("View only")).toBeVisible();
  await expect(editor.locator("#edit-save")).toHaveCount(0);
  await editor.getByRole("button", {name: "Built", exact: true}).click();
  await expect(editor.locator("#edit-track")).toHaveValue("");
  await editor.locator("#edit-track").selectOption("alpha");
  await expect(editor.locator("#edit-save")).toBeVisible();
});

test("a Kunos layout is imported into a new track that the Editor edits with object tools only", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const editor = page.locator("#editor");
  await editor.getByRole("button", {name: "Kunos", exact: true}).click();
  await expect(editor.getByTestId("kunos-import")).toHaveCount(0);
  await editor.locator("#edit-track").selectOption({label: "Brands Hatch - Indy"});
  await editor.getByTestId("kunos-import").click();
  await expect(editor.getByRole("button", {name: "Built", exact: true})).toHaveAttribute("aria-pressed", "true");
  await expect(editor.locator("#edit-track")).toHaveValue("ks_brands_hatch_indy");
  await expect(editor.locator("#edit-save")).toBeVisible();
  await expect(page.locator("#edit-move")).toBeVisible();
  for (const id of ["edit-smooth", "edit-bank", "edit-elevation", "edit-ai-move"]) await expect(page.locator(`#${id}`)).toHaveCount(0);
});

test("the empty Editor shows its disabled panels and opens a track by search", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const emptyMap = page.getByTestId("editor-empty-backdrop");
  await expect(emptyMap).toBeVisible();
  await expect(page.locator("#scene img")).toHaveCount(0, {timeout: 2000});
  await expect(page.locator("#scene button")).toHaveCount(0, {timeout: 2000});
  for (const id of ["edit-save", "edit-play", "edit-library", "edit-select", "edit-camera", "edit-smooth"]) {
    await expect(page.locator(`#${id}`)).toBeVisible();
    await expect(page.locator(`#${id}`)).toBeDisabled();
  }
  const inspector = page.getByRole("complementary", {name: "Inspector"});
  for (const tab of ["Selection", "Properties", "Details"]) {
    await expect(inspector.getByRole("tab", {name: tab})).toBeDisabled();
  }
  await page.screenshot({path: test.info().outputPath("empty-editor.png")});
  const search = page.getByRole("combobox", {name: "Track", exact: true});
  await search.click();
  await expect(search).toBeFocused();
  await search.fill("missing");
  await expect(page.getByText("No matching tracks")).toBeVisible();
  await search.fill("EtA");
  await expect(page.getByRole("option")).toHaveText(["Beta Test"]);
  await search.press("Enter");
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await expect(emptyMap).toBeHidden();
  await expect(page.locator("#edit-select")).toBeEnabled();
  await search.click();
  await search.fill("alpha");
  await search.press("Escape");
  await expect(search).toHaveValue("beta");
  await search.click();
  await page.getByRole("option", {name: "Choose a track"}).click();
  await expect(emptyMap).toBeVisible();
  await expect(page.locator("#scene button")).toHaveCount(0);
  await expect(page.locator("#edit-library")).toBeDisabled();
});

test("Editor Details shows the installed track's build options", async ({page}) => {
  await page.route("**/api/tracks", async route => {
    const response = await route.fetch();
    const body = await response.json();
    const track = body.tracks.find((entry: {name: string}) => entry.name === "alpha");
    Object.assign(track, {terrain_cell_m: 1, ground_quality: "hd", infer_sidewalks: false, parked_cars: false,
      auto_stitch: true, generate_ai_line: false, tree_spacing_m: 6.5, width: 140});
    await route.fulfill({response, json: body});
  });
  await loadEditor(page);
  const inspector = page.getByRole("complementary", {name: "Inspector"});
  await inspector.getByRole("tab", {name: "Details", exact: true}).click();
  const options = inspector.getByRole("region", {name: "Build options"});
  await expect(options.locator("dt")).toHaveText(["Terrain grid", "Ground textures", "Infer missing sidewalks",
    "Parked cars", "Auto-Stitch", "AI line", "Tree spacing", "Corridor each side"]);
  await expect(options.locator("dd")).toHaveText(["1 m", "HD", "Off", "Off", "On", "Off", "Min. 6.5 m", "±140 m"]);
});

test("the Editor tools scroll at the right edge of the sidebar", async ({page}) => {
  await page.setViewportSize({width: 1280, height: 620});
  await loadEditor(page);
  const scroller = page.locator("#editor > div").first();
  const rightGap = await scroller.evaluate(el => {
    const sidebar = el.closest("aside")!;
    return sidebar.getBoundingClientRect().right - parseFloat(getComputedStyle(sidebar).borderRightWidth)
      - el.getBoundingClientRect().right;
  });
  expect(rightGap).toBeCloseTo(0);
  await scroller.hover();
  await page.mouse.wheel(0, 350);
  await expect.poll(() => scroller.evaluate(el => el.scrollTop)).toBeGreaterThan(0);
});

async function openEditor(page: import("@playwright/test").Page, name = "alpha") {
  await loadEditor(page, name);
  await page.getByRole("tab", {name: "Details", exact: true}).click();
  await scene(page).focus();
}

async function hoverCentre(page: import("@playwright/test").Page) {
  await page.getByRole("tab", {name: "Details", exact: true}).click();
  await scene(page).focus();
  const c = await centre(scene(page));
  await page.mouse.move(c.x - 2, c.y);
  await page.mouse.move(c.x, c.y);
  return c;
}

test("a track chosen shows in 3D; the map comes back on New track", async ({page}) => {
  await openEditor(page);
  await expect(page.locator("#scene")).toBeVisible();
  await page.getByTestId("nav-new-track").click();
  await expect(page.locator("#scene")).toBeHidden();
  await expect(page.locator(".leaflet-container")).toBeVisible();
});

test("the dropdown lists the built tracks, Choose a track empties the view", async ({page}) => {
  await openEditor(page);
  await expect(page.locator("#edit-track option")).toHaveText(["Choose a track", "Alpha Test", "Beta Test", "Gamma Old"]);
  await page.locator("#edit-track").selectOption("");
  await expect(page.locator("#edit-status")).toHaveText("");
});

test("a reload keeps the tab and the track", async ({page}) => {
  await openEditor(page);
  await page.reload();
  await expect(page.locator("#edit-track")).toHaveValue("alpha");
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await expect(page.locator("#scene")).toBeVisible();
});

test("a stored track that is gone leaves the choice empty", async ({page}) => {
  await page.goto("/");
  await page.evaluate(() => { localStorage.setItem("map2lap.tab", "edit"); localStorage.setItem("map2lap.editTrack", "no_such"); });
  await page.reload();
  await expect(page.locator("#edit-track option")).toHaveCount(4);
  await expect(page.locator("#edit-track")).toHaveValue("");
});

test("a note only for a track without build files", async ({page}) => {
  await openEditor(page, "gamma");
  await expect(page.locator("#edit-note")).toContainText("The Editor uses the installed track");
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-note")).toBeHidden();
});

test("the hover box: the road under the mouse with its data and place", async ({page}) => {
  await openEditor(page);
  await expect(box(page)).toHaveAttribute("data-empty", "");
  await hoverCentre(page);
  await expect(box(page)).toContainText("Road surface");
  await expect(box(page)).toContainText("1ROAD_ground_0_0");
  await expect(box(page)).toContainText("ground_0_0.dds");
  await expect(box(page)).toContainText("ksPerPixel");
  await expect(box(page)).toContainText("Physics");
  await expect(box(page)).toContainText(/AC x, y, z\s*12[0-9]\.\d+, 0\.00, -[34]\d\.\d+/);
  await expect(box(page)).toContainText(/Tile\s*0, 0/);
  await expect(box(page)).toContainText(/Route\s*[34]\d m/);
  await expect(box(page)).toContainText(/Lat, lon\s*42\.90\d+, 9\.36\d+/);
  await expect(box(page)).toContainText(/ID\s*—/);
});

test("the hover box: a tree has its own id, kind and size; beside its crown the mouse sees what lies behind", async ({page}) => {
  await openEditor(page);
  const c = await centre(scene(page));
  let found = false;
  for (let up = 40; up < c.y - 10 && !found; up += 12) {
    await page.mouse.move(c.x - 1, c.y - up);
    await page.mouse.move(c.x, c.y - up);
    found = await expect(box(page)).toContainText("trees#1", {timeout: 300}).then(() => true, () => false);
  }
  expect(found).toBe(true);
  await expect(box(page)).toContainText(/Type\s*spruce/);
  await expect(box(page)).toContainText(/Height\s*30\.0 m/);
  await expect(box(page)).toContainText(/Stands at\s*128\.0, -130\.0/);
  await expect(box(page)).toContainText("m2l_spruce_f16_summer_d.png");
  await expect(box(page)).not.toContainText(/ID\s*—/);
});

test("the hover box keeps the last position over the sky and off the view until the track changes", async ({page}) => {
  await openEditor(page);
  const xyz = box(page).locator("dt").filter({hasText: "AC x, y, z"}).locator("+ dd");
  const latLon = box(page).locator("dt").filter({hasText: "Lat, lon"}).locator("+ dd");
  await expect(xyz).toBeVisible();
  await expect(xyz).toHaveText("—");
  const c = await centre(scene(page));
  await page.mouse.move(c.x, c.y);
  await expect(box(page)).not.toHaveAttribute("data-empty");
  const first = await xyz.innerText(), geo = await latLon.innerText();
  const view = (await scene(page).boundingBox())!;
  await page.mouse.move(view.x + 200, view.y + 2);
  await expect(box(page)).toHaveAttribute("data-empty", "");
  await expect(xyz).toHaveText(first);
  await expect(latLon).toHaveText(geo);
  await page.mouse.move(c.x + 20, c.y);
  await expect(box(page)).not.toHaveAttribute("data-empty");
  await expect(xyz).not.toHaveText(first);
  const second = await xyz.innerText();
  await page.mouse.move(100, 500);
  await expect(box(page)).toHaveAttribute("data-empty", "");
  await expect(xyz).toHaveText(second);
  await page.locator("#edit-track").selectOption("beta");
  await expect(xyz).toHaveText("—");
});

test("W moves and stops when let go; A too; the dropdown keeps its track", async ({page}) => {
  await openEditor(page);
  const start = await stillView(page);
  await page.keyboard.down("w");
  await expect.poll(async () => (await scene(page).screenshot(VIEW_ALONE)).equals(start)).toBe(false);
  await page.keyboard.up("w");
  await stillView(page);
  await page.keyboard.down("a");
  await expect.poll(async () => (await scene(page).screenshot(VIEW_ALONE)).equals(start)).toBe(false);
  await page.keyboard.up("a");
  await stillView(page);
  await expect(page.locator("#edit-track")).toHaveValue("alpha");
});

const awayOf = async (page: import("@playwright/test").Page) => Number(/Camera\s*(\d+\.\d) m/.exec(await box(page).innerText())![1]);
const placed = async (page: import("@playwright/test").Page) =>
  /AC x, y, z\s*([-\d.]+), ([-\d.]+), ([-\d.]+)/.exec(await box(page).innerText())!.slice(1).map(Number);
const apart = (a: number[], b: number[]) => Math.hypot(...a.map((v, k) => v - b[k]));

test("W moves level, also with the view looking down: the height stays, it doesn't sink to the ground", async ({page}) => {
  await openEditor(page);
  const c = await hoverCentre(page);
  await dragMouse(page, c, {x: c.x, y: c.y + 400}, "middle");    // (straight down: what the mouse finds lies right below the camera)
  await stillView(page);
  const height = async () => {
    await hoverCentre(page);
    await expect(box(page)).toContainText(/Camera/);
    return await awayOf(page) + (await placed(page))[1];         // (over a tree it finds the tree: its height counts too)
  };
  const before = await height();
  await page.keyboard.down("w");
  await page.waitForTimeout(300);                                 // (a time by nature: how long the key is held; the test track is small)
  await page.keyboard.up("w");
  await stillView(page);
  expect(Math.abs(await height() - before)).toBeLessThan(before * 0.15);
});

test("the wheel: a share of the way to what the mouse points at, however far out the camera was before", async ({page}) => {
  await openEditor(page);
  const step = async (notches: number) => {
    const c = await hoverCentre(page);
    await expect(box(page)).toContainText(/Camera/);
    const before = await awayOf(page);
    await page.mouse.move(c.x, c.y);
    for (let k = 0; k < Math.abs(notches); k++) await page.mouse.wheel(0, Math.sign(notches) * 100);
    await stillView(page);
    await hoverCentre(page);
    return await awayOf(page) / before;
  };
  expect(await step(-1)).toBeCloseTo(0.85, 1);
  expect(await step(5)).toBeGreaterThan(1.5);
  expect(await step(-1)).toBeCloseTo(0.85, 1);    // (no jump by what was before)
});

test("the wheel does nothing while a button is held: the drag goes on from where it was", async ({page}) => {
  await openEditor(page);
  const c = await hoverCentre(page);
  await page.mouse.move(100, 500);
  const before = await stillView(page);
  await page.mouse.move(c.x, c.y);
  await page.mouse.down({button: "middle"});
  await page.mouse.wheel(0, -300);
  await page.mouse.up({button: "middle"});
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(before)).toBe(true);
});

test("zoomed below where the ground comes later: when it comes the camera is over it", async ({page}) => {
  let release = () => {};
  const held = new Promise<void>(ok => { release = ok; });
  await page.route("**/api/editor/*/mesh/**", async route => {
    await held;
    await route.continue();
  });
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toContainText(/Loading|Reading/);
  const c = await centre(scene(page));
  await page.mouse.move(c.x, c.y);
  for (let k = 0; k < 12; k++) {
    await page.mouse.wheel(0, -300);
    await page.waitForTimeout(30);              // (a time by nature: the zoom glides, each notch from where the last ended)
  }
  release();
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await hoverCentre(page);
  await expect(box(page)).not.toHaveAttribute("data-empty");        // (from below, the ground isn't there for the mouse)
});

test("the camera stays by the track: W and the wheel lead nowhere, Start brings it back", async ({page}) => {
  test.slow();
  await openEditor(page);
  const c = await centre(scene(page));
  await page.mouse.move(100, 500);
  const start = await stillView(page);
  await scene(page).focus();
  await page.keyboard.down("w");
  await page.waitForTimeout(3000);                                // (a time by nature: how long the key is held)
  await page.keyboard.up("w");
  await page.mouse.move(c.x, c.y + 300);
  for (let k = 0; k < 30; k++) await page.mouse.wheel(0, 300);
  await stillView(page);
  await page.mouse.move(c.x - 2, c.y + 300);
  await page.mouse.move(c.x, c.y + 300);
  await expect(box(page)).not.toHaveAttribute("data-empty");          // (the map still there, under it)
  await scene(page).focus();
  await page.keyboard.press("Home");
  await page.mouse.move(100, 500);
  await expect.poll(async () => (await stillView(page)).equals(start)).toBe(true);
});

test("at the edge of the area the view still turns, with the camera going beyond it", async ({page}) => {
  test.slow();
  await openEditor(page);
  const c = await centre(scene(page));
  await scene(page).focus();
  await page.keyboard.down("w");
  await page.waitForTimeout(4000);                                // (a time by nature: how long the key is held)
  await page.keyboard.up("w");
  await page.mouse.move(100, 500);
  const before = await stillView(page);
  await dragMouse(page, c, {x: c.x + 200, y: c.y}, "middle");
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(before)).toBe(false);
});

test("the sky: a right drag from it moves nothing, the wheel on it goes the way the view looks, not up", async ({page}) => {
  await openEditor(page);
  const c = await centre(scene(page));
  await dragMouse(page, c, {x: c.x, y: c.y - 100}, "middle");     // (nearly level: the view's upper part above the horizon)
  const sky = {x: c.x, y: c.y - 300}, near = {x: c.x, y: c.y + 100};
  await page.mouse.move(100, 500);
  const before = await stillView(page);
  await page.mouse.move(sky.x, sky.y);
  await page.mouse.down({button: "right"});
  await page.mouse.move(sky.x + 60, sky.y + 10, {steps: 4});
  await page.mouse.up({button: "right"});
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(before)).toBe(true);
  await page.mouse.move(near.x - 2, near.y);
  await page.mouse.move(near.x, near.y);
  await expect(box(page)).toContainText(/Camera/);
  const away = await awayOf(page);
  await page.mouse.move(sky.x, sky.y);
  await page.mouse.wheel(0, -300);
  await stillView(page);
  await page.mouse.move(near.x - 2, near.y);
  await page.mouse.move(near.x, near.y);
  await expect.poll(() => awayOf(page)).toBeLessThan(away);
});

test("the camera goes no higher than the track in view", async ({page}) => {
  await openEditor(page);
  const c = await hoverCentre(page);
  await dragMouse(page, c, {x: c.x, y: c.y + 400}, "middle");     // (straight down)
  await page.mouse.move(c.x, c.y);
  for (let k = 0; k < 40; k++) await page.mouse.wheel(0, 300);
  await stillView(page);
  await hoverCentre(page);
  await expect(box(page)).toContainText(/Camera/);
  expect(await awayOf(page)).toBeLessThan(1100);
});

test("the fly speed's slider reaches the view", async ({page}) => {
  const flown = async (speed: number) => {
    await openEditor(page);
    await openSettings(page, "Editor");
    await page.getByLabel("Move (W A S D)").fill(String(speed));
    await page.getByRole("button", {name: "Close settings"}).click();
    await scene(page).focus();
    const c = await hoverCentre(page);
    await dragMouse(page, c, {x: c.x, y: c.y + 400}, "middle");   // (straight down: what the mouse finds lies right below the camera)
    await stillView(page);
    await hoverCentre(page);
    await expect(box(page)).not.toHaveAttribute("data-empty");
    const before = await placed(page);
    await page.keyboard.down("w");
    await page.waitForTimeout(150);                               // (a time by nature: how long the key is held; the test track is small)
    await page.keyboard.up("w");
    await stillView(page);
    await hoverCentre(page);
    const moved = async () => { const at = await placed(page); return Math.hypot(at[0] - before[0], at[2] - before[2]); };
    await expect.poll(moved).toBeGreaterThan(0);
    return moved();
  };
  const slow = await flown(10), fast = await flown(100);
  expect(fast).toBeGreaterThan(slow * 1.5);       // (ten times as fast; how long the key was down varies under load)
});

test("the keys do nothing while the settings are open", async ({page}) => {
  await openEditor(page);
  await page.mouse.move(100, 500);
  const before = await stillView(page);
  await openSettings(page, "Editor");
  await page.keyboard.down("w");
  await page.waitForTimeout(500);                                 // (a time by nature: nothing is to happen)
  await page.keyboard.up("w");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  expect((await stillView(page)).equals(before)).toBe(true);
});

test("a click into the view gives it the keys", async ({page}) => {
  await openEditor(page);
  await page.getByLabel("Track", {exact: true}).focus();
  const c = await centre(scene(page));
  await page.mouse.click(c.x, c.y);
  await expect(scene(page)).toBeFocused();
});

test("the wheel held turns around the view's middle, up to just over the horizon; the right button takes the ground along; the left moves nothing", async ({page}) => {
  await openEditor(page);
  const c = await hoverCentre(page);
  await expect(box(page)).toContainText("Road surface");
  const middle = await placed(page);
  await page.mouse.move(100, 500);
  const start = await stillView(page);
  await dragMouse(page, c, {x: c.x + 150, y: c.y + 40}, "middle");
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(start)).toBe(false);
  await hoverCentre(page);
  await expect(box(page)).toContainText("Road surface");
  expect(apart(await placed(page), middle)).toBeLessThan(1);

  const p = {x: c.x, y: c.y + 60}, to = {x: c.x + 80, y: c.y + 90};
  const beforePointing = await box(page).innerText();
  const hoverTime = () => page.evaluate(() => performance.getEntriesByName("map2lap.hover", "measure").at(-1)?.startTime ?? 0);
  const beforeHover = await hoverTime();
  await page.mouse.move(p.x - 2, p.y);
  await page.mouse.move(p.x, p.y);
  // Hover is throttled; compare the dragged point only after the move's raycast has run.
  await expect.poll(hoverTime).toBeGreaterThan(beforeHover);
  await expect(box(page)).not.toHaveText(beforePointing); // hover is throttled; the old centre is also a Road surface
  await expect(box(page)).toContainText("Road surface");
  const grabbed = await placed(page);
  await dragMouse(page, p, to, "right");
  await expect(page.locator("#view-menu")).toBeHidden();
  await page.mouse.move(to.x - 2, to.y);
  await page.mouse.move(to.x, to.y);
  await expect.poll(async () => apart(await placed(page), grabbed)).toBeLessThan(1.5);

  await page.mouse.move(100, 500);
  const before = await stillView(page);
  await dragMouse(page, c, {x: c.x + 80, y: c.y + 30}, "left");
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(before)).toBe(true);

  await dragMouse(page, c, {x: c.x, y: c.y - 600}, "middle");     // (far up: stops short of the sky)
  await page.mouse.move(c.x - 2, c.y + 200);
  await page.mouse.move(c.x, c.y + 200);
  await expect(box(page)).not.toHaveAttribute("data-empty");
});

test("inverted, the same drag looks the other way", async ({page}) => {
  await openEditor(page);
  const c = await centre(scene(page));
  await page.mouse.move(100, 500);
  const start = await stillView(page);
  await dragMouse(page, c, {x: c.x, y: c.y - 100}, "middle");
  await page.mouse.move(100, 500);
  const normal = await stillView(page);
  // Set the preference in the settled page; two immediate reloads abort WebKit's intervening asset requests.
  await page.evaluate(() => localStorage.setItem("map2lap.controls", JSON.stringify({invertLook: true})));
  await page.reload();
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await page.mouse.move(100, 500);
  await expect.poll(async () => (await stillView(page)).equals(start)).toBe(true);     // (the textures still coming)
  await dragMouse(page, c, {x: c.x, y: c.y - 100}, "middle");
  await page.mouse.move(100, 500);
  expect((await stillView(page)).equals(normal)).toBe(false);
});

test("a late fault of the track left does not overwrite the new track's status", async ({page}) => {
  await page.addInitScript(() => {
    const real = window.fetch;
    window.fetch = ((url: RequestInfo | URL, options?: RequestInit) => {
      // (nothing stops this answer, not even the abort: the worst case)
      if (String(url).includes("/api/editor/alpha/mesh/")) {
        return new Promise(ok => setTimeout(() => ok(new Response('{"error": "late fault"}', {status: 500})), 800));
      }
      return real(url, options);
    }) as typeof fetch;
  });
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toHaveText(/Loading|Reading/);
  await page.locator("#edit-track").selectOption("beta");
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await page.waitForTimeout(1200);                                // (a time by nature: alpha's answers are to come in)
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
});

test("leaving a track frees its images", async ({page}) => {
  await page.addInitScript(() => {
    const w = window as unknown as {imagesMade: number; imagesClosed: number};
    w.imagesMade = 0;
    w.imagesClosed = 0;
    const create = window.createImageBitmap.bind(window) as (...a: unknown[]) => Promise<ImageBitmap>;
    (window as unknown as {createImageBitmap: unknown}).createImageBitmap = (...a: unknown[]) => create(...a).then(b => { w.imagesMade++; return b; });
    const close = ImageBitmap.prototype.close;
    ImageBitmap.prototype.close = function (this: ImageBitmap) { w.imagesClosed++; close.call(this); };
  });
  await openEditor(page);
  const counts = () => page.evaluate(() => { const w = window as unknown as {imagesMade: number; imagesClosed: number}; return [w.imagesMade, w.imagesClosed]; });
  await expect.poll(async () => (await counts())[0]).toBeGreaterThan(0);
  expect((await counts())[1]).toBe(0);
  await page.locator("#edit-track").selectOption("");
  await expect.poll(async () => { const [made, closed] = await counts(); return made === closed; }).toBe(true);
});

test("a track built again loads again, the same build does not", async ({page, backend}) => {
  await openEditor(page);
  let asked = 0;
  page.on("request", r => { if (r.url().endsWith("/api/editor/alpha/index")) asked++; });
  await page.getByTestId("nav-new-track").click();
  await page.getByTestId("nav-editor").click();
  await expect(page.locator("#edit-track")).toHaveValue("alpha");
  await page.waitForLoadState("networkidle");
  expect(asked).toBe(0);
  await backend.post("/__test/rebuild", {name: "alpha", title: "Alpha Test"});
  await page.getByTestId("nav-new-track").click();
  await page.getByTestId("nav-editor").click();
  await expect.poll(() => asked).toBe(1);
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
});

test("a track file cut off by a build says so, the next track still loads", async ({page, backend, faultsAllowed}) => {
  faultsAllowed.on = true;
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await backend.post("/__test/cut", {name: "beta"});
  await page.locator("#edit-track").selectOption("beta");
  await expect(page.locator("#edit-status")).toContainText("being written or has changed");
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
});

test("a file changing under a loading track says so instead of drawing rubbish", async ({page, backend, faultsAllowed}) => {
  faultsAllowed.on = true;
  await page.route("**/api/editor/alpha/mesh/**", async route => {
    await backend.post("/__test/rebuild", {name: "alpha", title: "Alpha Test"});
    await route.continue();
  });
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toContainText("being written or has changed");
});

test("loaded includes the textures, and a texture failure is shown", async ({page, faultsAllowed}) => {
  faultsAllowed.on = true;
  let release!: () => void;
  const ready = new Promise<void>(ok => { release = ok; });
  await page.route("**/api/editor/alpha/texture/**", async route => {
    await ready;
    await route.fulfill({status: 409, json: {error: "The texture changed during the build"}});
  });
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const requested = page.waitForRequest("**/api/editor/alpha/texture/**");
  await page.locator("#edit-track").selectOption("alpha");
  await requested;
  // Every mesh has arrived; the textures are still waiting.
  try {
    await expect(page.locator("#edit-status")).toHaveText("Loading textures: 0 of 3");
  } finally {
    release();
  }
  await expect(page.locator("#edit-status")).toContainText("The texture changed during the build");
  await page.locator("#edit-track").selectOption("beta");
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
});

test("a track finishing behind Settings cannot take the keyboard focus", async ({page}) => {
  let release!: () => void;
  const ready = new Promise<void>(ok => { release = ok; });
  await page.route("**/api/editor/alpha/index", async route => { await ready; await route.continue(); });
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  const requested = page.waitForRequest("**/api/editor/alpha/index");
  await page.locator("#edit-track").selectOption("alpha");
  await requested;
  try {
    await openSettings(page, "Editor");
  } finally {
    release();
  }
  await expect(page.locator("#edit-status")).toHaveText(/\d+ parts loaded/);
  await expect(scene(page)).not.toBeFocused();
  await page.keyboard.press("Tab");
  expect(await page.getByRole("dialog").evaluate(e => e.contains(document.activeElement))).toBe(true);
});
