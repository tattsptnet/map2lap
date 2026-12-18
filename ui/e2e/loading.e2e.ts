import {expect, test} from "./fixtures";

const gate = () => {
  let release!: () => void;
  const waiting = new Promise<void>(resolve => { release = resolve; });
  return {waiting, release};
};

test("the track placeholder appears before the 3D module loads and lifts on the first preview", async ({page}) => {
  const scripts = gate(), index = gate(), textures = gate();
  await page.goto("/");
  await page.getByTestId("nav-editor").waitFor();
  await page.route("**/*.js", async route => { await scripts.waiting; await route.continue(); });
  await page.route("**/alpha/index", async route => { await index.waiting; await route.continue(); });
  await page.route("**/alpha/texture/*", async route => { await textures.waiting; await route.continue(); });
  const preview = page.getByRole("status", {name: "Opening track"});
  try {
    await page.getByTestId("nav-editor").click();
    await page.locator("#edit-track").selectOption("alpha");
    await expect(preview).toContainText("Alpha Test");
    await expect(page.locator("#scene canvas")).toHaveCount(0);
    scripts.release();
    await expect(page.locator("#scene canvas")).toBeVisible();
    await expect(preview).toBeVisible();
    await preview.screenshot({path: test.info().outputPath("opening-track.png"), animations: "disabled"});
    index.release();
    await expect(preview).toBeHidden();
    await expect(page.getByRole("progressbar", {name: "Loading track"})).toBeVisible();
    textures.release();
    await expect(page.locator("#edit-status")).toHaveText(/parts loaded/);
  } finally { scripts.release(); index.release(); textures.release(); }
});

test("the multiplayer install toast opens the 3D view with the Editor loading screen", async ({page}) => {
  const scripts = gate(), index = gate(), textures = gate();
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await page.getByRole("button", {name: "3D view"}).click();
  const notice = page.getByLabel("Notifications").getByRole("status").filter({hasText: "3D view"});
  const preview = page.getByRole("status", {name: "Opening track"});
  await expect(notice.getByRole("button", {name: "Install", exact: true})).toBeVisible({timeout: 3000});
  await page.route("**/*.js", async route => { await scripts.waiting; await route.continue(); });
  await page.route("**/m2l_delta/index", async route => { await index.waiting; await route.continue(); });
  await page.route("**/m2l_delta/texture/*", async route => { await textures.waiting; await route.continue(); });
  try {
    await notice.getByRole("button", {name: "Install", exact: true}).click();
    await expect(preview).toContainText("Delta Official");
    await expect(page.getByRole("region", {name: "3D race view"})).toHaveCount(0);
    scripts.release();
    const scene = page.getByRole("region", {name: "3D race view"});
    await expect(scene.getByRole("status", {name: "Opening track"})).toBeVisible();
    index.release();
    await expect(preview).toBeHidden();
    await expect(scene.locator("canvas")).toBeVisible();
    await expect(notice).toBeHidden();
  } finally { scripts.release(); index.release(); textures.release(); }
});

test("the multiplayer install toast follows the track download through unpacking", async ({page}) => {
  let download: {state: string; id: string; done: number; total: number} | null = null;
  await page.route("**/api/multiplayer", async route => {
    const response = await route.fetch();
    const grid = await response.json();
    await route.fulfill({response, json: {...grid, install_progress: download ?? grid.install_progress}});
  });
  await page.route("**/api/multiplayer/install", route => {
    download = {state: "downloading", id: "delta", done: 25_000_000, total: 100_000_000};
    return route.fulfill({json: {ok: true}});
  });
  await page.goto("/");
  await page.getByTestId("nav-multiplayer").click();
  await page.getByRole("button", {name: "3D view"}).click();
  const toast = page.getByTestId("toast-race-preview-install");
  await toast.getByRole("button", {name: "Install", exact: true}).click();
  const bar = toast.getByRole("progressbar");
  await expect(bar).toHaveAttribute("value", "0.25", {timeout: 5000});
  await expect(toast).toContainText("25%");
  await expect(toast).toContainText("25 MB of 100 MB");
  download!.done = 75_000_000;
  await expect(bar).toHaveAttribute("value", "0.75");
  await expect(toast).toContainText("75%");
  download!.done = download!.total;
  await expect(toast).toContainText("Installing the downloaded track");
  await expect(bar).toHaveAttribute("value", "1");
});

test("one loading bar covers reading, parts, textures and selection preparation", async ({page}) => {
  const index = gate(), textures = gate(), selection = gate();
  await page.route("**/alpha/index", async route => { await index.waiting; await route.continue(); });
  await page.route("**/alpha/texture/*", async route => { await textures.waiting; await route.continue(); });
  await page.route("**/alpha/surface/prepare?*", async route => { await selection.waiting; await route.continue(); });
  try {
    await page.goto("/");
    await page.getByTestId("nav-editor").click();
    await page.locator("#edit-track").selectOption("alpha");
    const bar = page.getByRole("progressbar", {name: "Loading track"});
    await expect(bar).toBeVisible();
    await expect(bar).not.toHaveAttribute("value"); // reading the index: the amount is not known yet
    index.release();
    await expect.poll(async () => Number(await bar.getAttribute("value"))).toBeGreaterThan(0);
    const before = Number(await bar.getAttribute("value"));
    expect(before).toBeLessThan(1);
    await expect(page.locator("#edit-status")).not.toHaveText(/parts loaded/);
    textures.release();
    await expect(page.locator("#edit-status")).toContainText("Preparing selection");
    await expect.poll(async () => Number(await bar.getAttribute("value"))).toBeGreaterThan(before);
    expect(Number(await bar.getAttribute("value"))).toBeLessThan(1);
    selection.release();
    await expect(page.locator("#edit-status")).toHaveText(/parts loaded/);
    await expect(bar).toBeHidden();
  } finally { index.release(); textures.release(); selection.release(); }
});

test("an old preparation cannot put the bar back after another track finishes", async ({page}) => {
  const selection = gate(), nextIndex = gate();
  const preview = page.getByRole("status", {name: "Opening track"});
  let started!: () => void;
  const arrived = new Promise<void>(resolve => { started = resolve; });
  await page.route("**/alpha/surface/prepare?*", async route => { started(); await selection.waiting; await route.continue(); });
  await page.route("**/beta/index", async route => { await nextIndex.waiting; await route.continue(); });
  try {
    await page.goto("/");
    await page.getByTestId("nav-editor").click();
    await page.locator("#edit-track").selectOption("alpha");
    await arrived;
    await expect(preview).toBeHidden();
    await page.locator("#edit-track").selectOption("beta");
    await expect(preview).toContainText("Beta Test");
    nextIndex.release();
    await expect(page.locator("#edit-status")).toHaveText(/parts loaded/);
    selection.release();
    await expect(page.getByRole("progressbar", {name: "Loading track"})).toBeHidden();
    await expect(page.locator("#edit-track")).toHaveValue("beta");
    await page.locator("#edit-track").selectOption("");
    await expect(page.locator("#edit-status")).toHaveText("");
    await expect(preview).toBeHidden();
    await expect(page.getByRole("progressbar", {name: "Loading track"})).toBeHidden();
  } finally { selection.release(); nextIndex.release(); }
});

test("a loading error ends the bar and keeps its explanation", async ({page}) => {
  await page.route("**/alpha/index", route => route.fulfill({status: 409, json: {error: "The track changed"}}));
  await page.goto("/");
  await page.getByTestId("nav-editor").click();
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toHaveText("Could not load this track: The track changed");
  await expect(page.getByRole("status", {name: "Opening track"})).toBeHidden();
  await expect(page.getByRole("progressbar", {name: "Loading track"})).toBeHidden();
});

test("switching tracks while a Rust worker is loading cannot restore the abandoned track", async ({page}) => {
  const kernel = gate();
  let started!: () => void, requests = 0;
  const arrived = new Promise<void>(resolve => { started = resolve; });
  await page.context().route("**/editorgeometry.wasm", async route => {
    if (++requests === 1) { started(); await kernel.waiting; }
    await route.continue();
  });
  try {
    await page.goto("/");
    await page.getByTestId("nav-editor").click();
    await page.locator("#edit-track").selectOption("alpha");
    await arrived;
    await page.locator("#edit-track").selectOption("beta");
    await expect(page.locator("#edit-status")).toHaveText(/parts loaded/);
    kernel.release();
    await expect(page.locator("#edit-track")).toHaveValue("beta");
    await expect(page.getByRole("progressbar", {name: "Loading track"})).toBeHidden();
    await page.locator("#edit-track").selectOption("alpha");
    await expect(page.locator("#edit-status")).toHaveText(/parts loaded/);
    await expect(page.locator("#scene canvas")).toBeVisible();
  } finally { kernel.release(); }
});
