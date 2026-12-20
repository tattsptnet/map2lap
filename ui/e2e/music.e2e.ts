import {expect, startDriving, test} from "./fixtures";

/** PCM test pulses with alternating loud and quiet phrases for the real importer. */
function pulseWav() {
  const rate = 8000, frames = 36 * rate;
  const wav = Buffer.alloc(44 + frames * 2);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(wav.length - 8, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(rate, 24);
  wav.writeUInt32LE(rate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(frames * 2, 40);
  for (let i = 0; i < frames; i++) {
    const t = i / rate, volume = Math.floor(t / 4) % 2 ? 16000 : 400;
    wav.writeInt16LE(Math.round(volume * Math.sin(440 * Math.PI * t) * Math.exp(-10 * (t % .5))), 44 + 2 * i);
  }
  return wav;
}

test("a song opens in 3D with energy and camera controls only", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByLabel("Import song").setInputFiles({name: "Night Ride.wav", mimeType: "audio/wav", buffer: pulseWav()});
  await page.getByRole("button", {name: "Generate track"}).click();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeEnabled();
  await expect(page.getByRole("button", {name: "View in 3D"})).toHaveCount(0);
  await page.getByTestId("nav-editor").click();
  const file = page.locator("#editor");
  async function openSong() {
    await file.getByRole("button", {name: "Songs", exact: true}).click();
    await page.locator("#edit-track").click();
    await page.getByRole("combobox", {name: "Track", exact: true}).fill("Night Ride");
    await page.keyboard.press("Enter");
  }
  const edits: string[] = [];
  page.on("request", r => { if (r.url().includes("/api/editor/")) edits.push(r.url()); });
  await openSong();
  await expect(page.locator("#scene canvas")).toBeVisible();
  await expect(page.locator("#edit-status")).toContainText("parts loaded");
  await expect(page.getByRole("region", {name: "Song preview"})).toContainText("Route 230%");
  await expect(page.getByRole("button", {name: "Save", exact: true})).toHaveCount(0);
  await expect(page.locator("#edit-track option:checked")).toContainText("Night Ride");
  const position = page.getByRole("slider", {name: "Song position"});
  await position.press("End");
  await expect(position).toHaveValue("1000");
  await page.locator("#edit-ride").click();
  await expect(position).not.toHaveValue("1000");
  await expect(page.locator("#edit-ride")).toHaveText("Pause");
  await page.keyboard.press("Escape");
  await expect(page.locator("#edit-ride")).toHaveText("Ride", {timeout: 2000});
  await page.locator("#edit-home").click();
  await expect(page.locator("#edit-ride")).toHaveText("Ride");
  expect(edits).toEqual([]);
  await expect(file.getByRole("button", {name: "Songs", exact: true})).toHaveAttribute("aria-pressed", "true");
  await expect(file.locator("#edit-track option", {hasText: "Alpha Test"})).toHaveCount(0);
  await file.getByRole("button", {name: "Built", exact: true}).click();
  await page.locator("#edit-track").selectOption("alpha");
  await expect(page.locator("#edit-status")).toContainText("parts loaded");
  await expect(page.getByRole("region", {name: "Song preview"})).toHaveCount(0);
  await expect(page.locator("#edit-track")).toHaveValue("alpha");
  await openSong();
  await expect(position).toBeVisible();
  await page.reload();
  await expect(position).toBeVisible();
  await expect(file.getByRole("button", {name: "Songs", exact: true})).toHaveAttribute("aria-pressed", "true");
});

test("the music workspace imports a song, builds its track and launches it in AC", async ({page, backend}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await expect(page.getByRole("combobox", {name: "Layout", exact: true})).toHaveValue("route");
  await expect(page.getByRole("heading", {name: "Music tracks", exact: true})).toHaveCount(0);
  await expect(page.getByRole("option", {name: "No songs available"})).toBeAttached();
  await page.getByLabel("Import song").setInputFiles({name: "New & Fast.wav", mimeType: "audio/wav", buffer: pulseWav()});
  const select = page.getByRole("combobox", {name: "Song"});
  await expect(select.locator("option:checked")).toHaveText("New & Fast");
  await expect(page.getByText("Generate a banked", {exact: false})).toHaveCount(0);
  const length = page.getByRole("slider", {name: "Stage length"});
  await expect(length).toHaveValue("230");
  const mixed = page.getByRole("switch", {name: "Mixed lanes"});
  const aiLine = page.getByRole("region", {name: "Build options"}).getByRole("switch", {name: "AI line"});
  await expect(aiLine).toBeChecked();
  await expect(mixed).not.toBeChecked();
  await expect(mixed).toHaveAccessibleDescription("The number of lanes changes along the track.");
  const damage = page.getByRole("switch", {name: "Disable damage", exact: true});
  const fuel = page.getByRole("switch", {name: "Disable fuel consumption", exact: true});
  const traffic = page.getByRole("switch", {name: "Traffic", exact: true});
  await expect(traffic).toHaveCount(0);
  await expect(damage).toHaveCount(0);
  await expect(fuel).toHaveCount(0);
  await expect(page.getByRole("group", {name: "Graphics preset"})).toHaveCount(0);
  await page.evaluate(() => localStorage.setItem("map2lap.musicPreset", "cyber_space"));
  const density = page.getByRole("combobox", {name: "Density", exact: true});
  const speed = page.getByRole("combobox", {name: "Speed", exact: true});
  const balance = page.getByRole("slider", {name: "Audio balance"});
  await expect(balance).toHaveValue("50");
  await balance.fill("75");
  await page.reload();
  await expect(balance).toHaveValue("75");
  await expect(page.getByRole("radio", {name: "Cyber Space"})).toHaveCount(0);
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(play).toBeDisabled();
  await mixed.click();
  await length.press("End");
  await expect(length).toHaveValue("500");
  await page.getByRole("button", {name: "Generate track"}).click();
  const outline = page.getByRole("img", {name: "New & Fast track layout"});
  await expect(outline).toBeVisible();
  await expect.poll(() => outline.evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(1);
  const firstUrl = await outline.getAttribute("src");
  const mapPixels = () => outline.evaluate(async element => {
    const img = element as HTMLImageElement;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 192;
    canvas.getContext("2d")!.drawImage(img, 0, 0, 192, 192);
    return canvas.toDataURL();
  });
  const firstMap = await mapPixels();
  await expect(play).toBeEnabled();
  await expect(page.getByRole("listitem", {name: "Generating AI line, Complete"})).toBeVisible();
  await play.click();
  await expect(damage).not.toBeChecked();
  await expect(fuel).not.toBeChecked();
  await damage.click();
  const trafficTab = page.getByRole("tab", {name: "Traffic"});
  await trafficTab.click();
  await expect(traffic).toBeChecked();
  await expect(density).toHaveValue("light");
  await expect(speed).toHaveValue("default");
  await density.selectOption("dense");
  await expect(speed.locator("option")).toHaveText(["Default", "Medium", "Fast", "Autobahn"]);
  await speed.selectOption({label: "Autobahn"});
  await page.getByRole("button", {name: "Cancel"}).click();
  await expect(play).toBeEnabled();
  await aiLine.click();
  await expect(play).toBeDisabled();
  await expect(page.getByRole("listitem", {name: "Generating AI line, Skipped"})).toBeVisible();
  await length.press("ArrowLeft");
  await expect(play).toBeDisabled();
  await expect(length).toHaveValue("499");
  const bounds = (await length.boundingBox())!;
  await length.click({position: {x: bounds.width/2, y: bounds.height/2}});
  await expect(length).toHaveValue("300");
  expect(await outline.getAttribute("src")).toBe(firstUrl);
  await page.getByRole("button", {name: "Regenerate track"}).click();
  await expect.poll(() => outline.getAttribute("src")).not.toBe(firstUrl);
  expect(await mapPixels()).not.toBe(firstMap);
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await expect(aiLine).toBeChecked();
  await expect(mixed).not.toBeChecked();
  await mixed.click();
  await expect(page.getByRole("radio", {name: "Technical"})).toHaveCount(0);
  const lap = page.getByRole("slider", {name: "Lap length"});
  await lap.fill("175");
  await page.getByRole("slider", {name: "Curviness"}).fill("80");
  await page.getByRole("slider", {name: "Lanes", exact: true}).fill("6");
  await expect(play).toBeDisabled();
  await page.getByRole("button", {name: "Regenerate track"}).click();
  await play.click();
  await page.getByRole("dialog").getByRole("button", {name: "Cancel"}).click();
  await expect(play).toBeEnabled();
  await expect(outline).toHaveAttribute("src", /kind=circuit/);
  const builtSong = (await (await page.request.get("/api/music/songs")).json()).songs
    .find((entry: {title: string}) => entry.title === "New & Fast");
  expect(Object.keys(builtSong.variants.space)).toEqual(["circuit"]);
  expect(builtSong.variants.space.circuit).toMatchObject({setting: "175", curviness: 80, lanes: 6, mixed_lanes: true});
  await page.reload();
  await expect(lap).toHaveValue("175");
  await expect(page.getByRole("slider", {name: "Curviness"})).toHaveValue("80");
  await expect(page.getByRole("slider", {name: "Lanes", exact: true})).toHaveValue("6");
  await expect(mixed).toBeChecked();
  await expect(play).toBeEnabled();
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("route");
  await expect(play).toBeDisabled();
  await expect(outline).toHaveCount(0);
  await page.getByTestId("nav-new-track").click();
  const details = page.getByTestId("status-card");
  await expect(details.getByText("Scenery & pit lane")).toBeVisible();
  await expect(details.getByText("Terrain grid")).toHaveCount(0);
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await length.fill("300");
  const profile = page.getByRole("combobox", {name: "Elevation profile"});
  await profile.selectOption("downhill");
  const curviness = page.getByRole("slider", {name: "Curviness"});
  await curviness.fill("137");
  await aiLine.click();
  const rebuilding = page.waitForRequest("**/api/music/build");
  await expect(play).toBeDisabled();
  await page.getByRole("button", {name: "Regenerate track"}).click();
  const request = (await rebuilding).postDataJSON();
  expect(request).toMatchObject({kind: "route", profile: "downhill", curviness: 137, design: "space", setting: "300", mixed_lanes: false, generate_ai_line: false});
  expect(request).not.toHaveProperty("preset");
  await expect(play).toBeEnabled();
  await page.reload();
  await expect(profile).toHaveValue("downhill");
  await expect(curviness).toHaveValue("137");
  await play.click();
  await expect(damage).toBeChecked();
  await expect(fuel).not.toBeChecked();
  await trafficTab.click();
  await expect(speed).toHaveValue("autobahn");
  await expect(density).toHaveValue("dense");
  await traffic.click();
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  expect((await launch).postDataJSON()).toMatchObject({music_no_damage: true, music_no_fuel: false, music_traffic: false, music_density: "dense", music_speed: "autobahn", music_balance: 75});
  const catalogue = await (await page.request.get("/api/music/songs")).json();
  const installed = catalogue.songs.find((entry: {title: string}) => entry.title === "New & Fast").variants.space.route.name;
  expect(installed).toBeTruthy();
  expect(Object.keys(catalogue.songs.find((entry: {title: string}) => entry.title === "New & Fast").variants.space)).toEqual(["route"]);
  await expect.poll(backend.calls).toContainEqual(["offline layout", installed, ""]);
});

test("Playback Off keeps the game audio and remembers the previous balance", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [{id: "first", title: "First", track: "alpha"}]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const off = page.getByRole("radio", {name: "Off", exact: true});
  const balance = page.getByRole("slider", {name: "Audio balance"});
  await balance.fill("75");
  await off.check();
  await page.reload();
  await expect(off).toBeChecked();
  await expect(balance).toBeDisabled();
  await page.getByRole("radio", {name: "Loop song"}).check();
  await expect(balance).toBeEnabled();
  await expect(balance).toHaveValue("75");
  await off.check();
  await page.getByRole("button", {name: "Play", exact: true}).click();
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  expect((await launch).postDataJSON()).toMatchObject({name: "alpha", music_off: true, music_shuffle: false});
});

test("the music panel remembers shuffle without rebuilding the track", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "first", title: "First", track: "alpha"}, {id: "next", title: "Next"},
  ]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const panel = page.getByRole("region", {name: "Music tracks", exact: true});
  await expect(panel.getByRole("radio", {name: "Loop song"})).toBeChecked();
  const shuffle = panel.getByRole("radio", {name: "Shuffle"});
  await shuffle.check();
  await page.reload();
  await expect(shuffle).toBeChecked();
  await page.getByRole("button", {name: "Play", exact: true}).click();
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  const payload = (await launch).postDataJSON();
  expect(payload).toMatchObject({name: "alpha", music_shuffle: true});
  expect(payload.clock).toBe(21);
});

test("oncoming traffic is an optional Practice setting on an existing music track", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "test", title: "Test", track: "alpha", route_info: {lanes: 3, traffic: true}},
  ]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const oncoming = page.getByRole("switch", {name: "Oncoming traffic"});
  const traffic = page.getByRole("switch", {name: "Traffic", exact: true});
  const play = page.getByRole("button", {name: "Play", exact: true});
  await play.click();
  const tab = page.getByRole("tab", {name: "Traffic"});
  const session = page.getByRole("combobox", {name: "Session"});
  await expect(tab).toBeEnabled();
  for (const mode of ["hotlap", "race"]) {
    await session.selectOption(mode);
    await expect(tab).toBeDisabled();
  }
  await session.selectOption("practice");
  await tab.click();
  await expect(oncoming).not.toBeChecked();
  await oncoming.click();
  await expect(oncoming).toHaveAccessibleDescription(/2 in your direction.*1 oncoming/);
  await traffic.click();
  await expect(oncoming).toHaveCount(0);
  await traffic.click();
  await page.reload();
  await play.click();
  await tab.click();
  await expect(oncoming).toBeChecked();
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  expect((await launch).postDataJSON()).toMatchObject({music_traffic: true, music_oncoming: true});
});

test("song Hotlap keeps traffic off and uses separate damage and fuel settings", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "test", title: "Test", variants: {space: {route: {name: "alpha", lanes: 2, setting: "230"}}}},
  ]}}));
  await page.goto("/");
  await page.evaluate(() => localStorage.setItem("map2lap.musicNoDamageFuel", "on"));
  await page.getByTestId("nav-music").click();
  await page.getByRole("button", {name: "Play", exact: true}).click();
  await page.getByRole("combobox", {name: "Session"}).selectOption("hotlap");
  await expect(page.getByRole("tab", {name: "Traffic"})).toBeDisabled();
  await expect(page.getByRole("switch", {name: "Disable damage"})).not.toBeChecked();
  await page.getByRole("switch", {name: "Disable fuel consumption"}).click();
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  expect((await launch).postDataJSON()).toMatchObject({
    music_traffic: false, music_oncoming: false, music_no_damage: false, music_no_fuel: true,
  });
});

test("installed music tracks stay playable after changing songs and reloading", async ({page}) => {
  const songs = [{id: "first", title: "First song"}, {id: "second", title: "Second song",
    variants: {space: {circuit: {name: "alpha", setting: "180", design: "ice", lanes: 5}}}}];
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs}}));
  await page.route("**/api/music/map?*", route => route.fulfill({contentType: "image/png",
    body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j42kAAAAASUVORK5CYII=", "base64")}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByRole("combobox", {name: "Song"}).selectOption("second");
  await expect(page.getByRole("combobox", {name: "Layout", exact: true})).toHaveValue("circuit");
  await expect(page.getByRole("combobox", {name: "Design"})).toHaveValue("ice");
  await expect(page.getByRole("slider", {name: "Lap length"})).toHaveValue("180");
  await page.reload();
  await expect(page.getByRole("combobox", {name: "Song"})).toHaveValue("second");
  await expect(page.getByRole("img", {name: "Second song track layout"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeEnabled();
  await page.getByRole("combobox", {name: "Song"}).selectOption("first");
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeDisabled();
});

test("importing an installed song again keeps its existing Play action", async ({page}) => {
  const song = {id: "same", title: "Twice"};
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [{...song, track: "alpha"}]}}));
  await page.route("**/api/music/map?*", route => route.fulfill({status: 404}));
  await page.route("**/api/music/upload?*", route => route.fulfill({json: {song}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(play).toBeEnabled();
  const response = page.waitForResponse("**/api/music/upload?*");
  await page.getByLabel("Import song").setInputFiles({name: "Twice.mp3", mimeType: "audio/mpeg", buffer: Buffer.from("audio")});
  await response;
  await expect(page.getByRole("button", {name: "Import song…"})).toBeEnabled();
  await expect(play).toBeEnabled();
});

test("a song can switch between its installed Route and circuit layouts", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", track: "stage", circuit: "loop"},
  ]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.route("**/api/music/map?*", route => route.fulfill({contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j42kAAAAASUVORK5CYII=", "base64")}));
  const layout = page.getByRole("combobox", {name: "Layout", exact: true});
  const damage = page.getByRole("switch", {name: "Disable damage", exact: true});
  const fuel = page.getByRole("switch", {name: "Disable fuel consumption", exact: true});
  const play = page.getByRole("button", {name: "Play", exact: true});
  const cancel = page.getByRole("dialog").getByRole("button", {name: "Cancel"});
  await play.click();
  await damage.click();
  await cancel.click();
  await layout.selectOption("circuit");
  await expect(page.getByRole("img", {name: "Test track layout"})).toHaveAttribute("src", /kind=circuit/);
  await page.reload();
  await expect(layout).toHaveValue("circuit");
  await play.click();
  await expect(damage).toBeChecked();
  await expect(fuel).not.toBeChecked();
  await damage.press("Space");
  await fuel.click();
  await cancel.click();
  await layout.selectOption("route");
  await play.click();
  await expect(damage).not.toBeChecked();
  await expect(fuel).toBeChecked();
  await cancel.click();
  await expect(page.getByRole("img", {name: "Test track layout"})).toHaveAttribute("src", /kind=route/);
});

test("a changed circuit requires regeneration and shows a build refusal in the panel", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", circuit: "old_loop", circuit_info: {setting: "125"}},
  ]}}));
  await page.route("**/api/music/build", route => route.fulfill({status: 409, json: {error: "Close Assetto Corsa first."}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  const length = page.getByRole("slider", {name: "Lap length"});
  await length.press("ArrowRight");
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(play).toBeDisabled();
  await length.press("ArrowLeft");
  await expect(play).toBeEnabled();
  await length.press("ArrowRight");
  await page.getByRole("button", {name: "Regenerate track"}).click();
  const panel = page.getByTestId("track-details");
  await expect(panel).toContainText("Close Assetto Corsa first.");
  await expect(page.getByLabel("Notifications").getByText("Close Assetto Corsa first.")).toHaveCount(0);
  await expect(play).toBeDisabled();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // It belongs to the refused choice only.
  await length.press("ArrowLeft");
  await expect(panel).not.toContainText("Close Assetto Corsa first.");
});

test("a saved Highway choice falls back to Route", async ({page}) => {
  await page.addInitScript(() => localStorage.setItem("map2lap.musicLayout", "highway"));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const layout = page.getByRole("combobox", {name: "Layout", exact: true});
  await expect(layout).toHaveValue("route");
  await expect(layout.locator("option")).toHaveText(["Route", "Circuit"]);
});

test("new layouts start at their own length and lane markers", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [{id: "a", title: "Test"}]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const length = page.getByRole("slider", {name: /length$/});
  const lanes = page.getByRole("slider", {name: "Lanes", exact: true});
  for (const [kind, percent, count] of [["route", "230", "2"], ["circuit", "100", "3"]]) {
    await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption(kind);
    await expect(length).toHaveValue(percent);
    await expect(lanes).toHaveValue(count);
    await length.press("End");
    await lanes.press("End");
    for (const control of ["length", "lanes"]) {
      const reset = page.getByRole("button", {name: "Reset " + control + " to default"});
      await expect(reset).toHaveText("Default");
      await reset.click();
    }
    await expect(length).toHaveValue(percent);
    await expect(lanes).toHaveValue(count);
  }
});

test("all layouts offer the same range of lengths and lanes", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", circuit: "old_loop", circuit_info: {setting: "125"}},
  ]}}));
  await page.route("**/api/music/build", route => route.fulfill({status: 409, json: {error: "Close Assetto Corsa first."}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  const lanes = page.getByRole("slider", {name: "Lanes", exact: true});
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(lanes).toHaveValue("3");      // a track from before the choice has the usual number
  await expect(play).toBeEnabled();
  await lanes.press("End");
  await expect(lanes).toHaveValue("6");
  await expect(play).toBeDisabled();
  await page.getByRole("switch", {name: "Mixed lanes"}).click();
  await expect(page.getByTestId("track-details")).toContainText("5–7");
  const building = page.waitForRequest("**/api/music/build");
  await page.getByRole("button", {name: "Regenerate track"}).click();
  expect((await building).postDataJSON()).toMatchObject({kind: "circuit", lanes: 6, mixed_lanes: true});
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("route");
  await expect(lanes).toHaveValue("2");
  await expect(lanes).toHaveAttribute("max", "6");
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await expect(lanes).toHaveValue("3");
});

test("a running music build shows in the details panel and posts no notification", async ({page}) => {
  const song = {id: "a", title: "Test song"};
  const plan = {music_song_id: song.id, title: song.title, music_kind: "route", music_setting: "125", phases: ["song_road", "song_scenery", "song_files", "install"]};
  let phase = "";
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [song]}}));
  await page.route("**/api/music/build", route => {
    phase = "song_road";
    return route.fulfill({json: {ok: true, plan}});
  });
  await page.route("**/api/status", route => route.fulfill({json: phase
    ? {state: "running", plan, progress: {phase, step: phase === "install" ? 4 : 1, steps: 4, done: 0, total: 1}}
    : {state: "idle"}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByRole("button", {name: "Generate track"}).click();
  const running = page.getByTestId("status-card").getByRole("listitem").and(page.locator("[aria-current=step]"));
  await expect(running).toContainText("Laying out road");
  await expect(page.getByRole("switch", {name: "AI line"})).toBeDisabled();
  phase = "install";
  await expect(running).toContainText("Installing");
  await expect(page.getByLabel("Notifications").getByText(song.title)).toHaveCount(0);
});

test("each installed track shows its built setting and stays playable after switching songs", async ({page}) => {
  const track = (name: string, setting: string) => ({name, setting, length_m: 12000});
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Long", variants: {space: {route: track("long", "300"), circuit: track("long_loop", "technical"), highway: track("long_highway", "200")}}},
    {id: "b", title: "Short", variants: {space: {route: track("short", "125"), circuit: track("short_loop", "flowing")}}},
    {id: "c", title: "New"},
  ]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const song = page.getByRole("combobox", {name: "Song"});
  const length = page.getByRole("slider", {name: "Stage length"});
  const play = page.getByRole("button", {name: "Play", exact: true});
  const layout = page.getByRole("region", {name: "Music track layout"});
  await song.selectOption("a");
  await expect(length).toHaveValue("300");
  await expect(layout).toContainText("300%");
  await song.selectOption("b");
  await expect(length).toHaveValue("125");
  await expect(play).toBeEnabled();
  // The slider can move away from the built track. Its built length stays readable.
  await length.press("End");
  await expect(play).toBeDisabled();
  await expect(layout).toContainText("125%");
  await song.selectOption("a");
  await expect(play).toBeEnabled();
  await song.selectOption("b");
  await expect(length).toHaveValue("125");
  await expect(play).toBeEnabled();
  // A song without a track starts at the Route default.
  await song.selectOption("c");
  await expect(length).toHaveValue("230");
  await song.selectOption("a");
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await expect(layout).toContainText("Circuit");
  await expect(play).toBeEnabled();
  // A circuit built with the former bends choice can still be driven.
  await song.selectOption("b");
  await expect(play).toBeEnabled();
  await play.click();
  // AC drives it as laps, not from a start to a finish.
  await page.getByRole("dialog").getByRole("combobox", {name: "Session"}).selectOption("race");
  await expect(page.getByRole("dialog").getByLabel("Laps")).toBeVisible();
});

test("an installed music track can be deleted", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByLabel("Import song").setInputFiles({name: "Short lived.wav", mimeType: "audio/wav", buffer: pulseWav()});
  const remove = page.getByRole("button", {name: "Delete track"});
  await expect(remove).toHaveCount(0);
  await page.getByRole("button", {name: "Generate track"}).click();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeEnabled();
  await remove.click();
  const question = page.getByRole("dialog", {name: "Delete “Short lived · Route”?"});
  await expect(question.getByRole("checkbox")).toHaveCount(1);      // (no other track of this song)
  await question.getByRole("button", {name: "Cancel"}).click();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeEnabled();
  await remove.click();
  await question.getByRole("button", {name: "Delete", exact: true}).click();
  await expect(remove).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Generate track"})).toBeEnabled();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeDisabled();
  const catalogue = await (await page.request.get("/api/music/songs")).json();
  expect(catalogue.songs.find((entry: {title: string}) => entry.title === "Short lived").variants).toBeUndefined();
});

test("My tracks lists song tracks in their own tab with Play and Delete", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByLabel("Import song").setInputFiles({name: "Listed song.wav", mimeType: "audio/wav", buffer: pulseWav()});
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await page.getByRole("combobox", {name: "Design", exact: true}).selectOption("city");
  await page.getByRole("slider", {name: "Lap length"}).fill("300");
  await page.getByRole("button", {name: "Generate track"}).click();
  await expect(page.getByRole("button", {name: "Play", exact: true})).toBeEnabled();
  await page.getByTestId("nav-my-tracks").click();
  await page.getByTestId("workspace-panel").getByRole("button", {name: "Songs", exact: true}).click();
  const row = page.getByTestId("my-tracks-list").getByRole("button", {name: /Listed song/});
  await expect(row).toContainText("Circuit · City");
  const filter = page.getByTestId("my-tracks-type");
  await filter.selectOption("route");
  await expect(row).toHaveCount(0);
  await filter.selectOption("circuit");
  await expect(row).toHaveCount(1);
  await row.click();
  await expect(page.getByRole("img", {name: "Listed song layout"})).toBeVisible();
  const card = page.getByTestId("status-card");
  await expect(card).toContainText("Listed song");
  await expect(card).toContainText("300%");
  const actions = page.locator("#actions");
  await expect(actions.getByRole("button")).toHaveText(["▶ Play", "Delete track"]);
  await actions.getByRole("button", {name: "▶ Play"}).click();
  await expect(page.getByRole("tab", {name: "Traffic"})).toBeEnabled();
  await page.getByRole("dialog").getByRole("button", {name: "Cancel"}).click();
  await actions.getByRole("button", {name: "Delete track"}).click();
  await page.getByRole("dialog").getByRole("button", {name: "Delete", exact: true}).click();
  await expect(row).toHaveCount(0);
  await expect(page.getByTestId("my-tracks-list")).toContainText("No song tracks yet");
});

test("switching layouts leaves one track and the recording can still be deleted", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByLabel("Import song").setInputFiles({name: "All gone.wav", mimeType: "audio/wav", buffer: pulseWav()});
  const play = page.getByRole("button", {name: "Play", exact: true});
  await page.getByRole("button", {name: "Generate track"}).click();
  await expect(play).toBeEnabled();
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await page.getByRole("button", {name: "Regenerate track"}).click();
  await expect(play).toBeEnabled();
  await page.getByTestId("nav-my-tracks").click();
  await page.getByTestId("workspace-panel").getByRole("button", {name: "Songs", exact: true}).click();
  const rows = page.getByTestId("my-tracks-list").getByRole("button", {name: /All gone/});
  await expect(rows).toHaveCount(1);
  await rows.filter({hasText: "Circuit"}).click();
  await page.locator("#actions").getByRole("button", {name: "Delete track"}).click();
  const question = page.getByRole("dialog", {name: /^Delete “All gone · Circuit · (Desert|Ice|Lava|Jungle|Ocean|Alien)”/});
  const tracks = question.getByRole("checkbox", {name: /other track of this song/}), file = question.getByRole("checkbox", {name: /delete the song/});
  await expect(tracks).toHaveCount(0);
  await expect(file).not.toBeChecked();
  await file.check();
  await question.getByRole("button", {name: "Delete", exact: true}).click();
  await expect(rows).toHaveCount(0);
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await expect(page.getByRole("combobox", {name: "Song"})).toBeVisible();
  await expect(page.getByRole("option", {name: "All gone"})).toHaveCount(0);
});

test("the details panel shows the chosen song, its build steps and the build log", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByLabel("Import song").setInputFiles({name: "Panel song.wav", mimeType: "audio/wav", buffer: pulseWav()});
  const panel = page.getByTestId("track-details"), card = panel.getByTestId("status-card"), log = panel.getByTestId("build-log");
  const steps = card.getByRole("list", {name: "Build steps"}).getByRole("listitem");
  await expect(card).toContainText("Panel song");
  await expect(card).toContainText("Not built");
  await expect(card).toContainText("0:36");
  await expect(card).toContainText("120 BPM");
  await expect(steps).toHaveCount(5);
  await expect(card).not.toContainText("Terrain grid");
  await page.getByRole("button", {name: "Generate track"}).click();
  await expect(card).toContainText("Done");
  for (const step of await steps.all()) await expect(step).toHaveAttribute("data-state", "Complete");
  await expect(card.getByText("Graphics", {exact: true})).toHaveCount(0);
  await expect(card).toContainText("230%");
  await expect(log).toContainText("Song: Panel song, 0:36, 120 BPM");
  await expect(log).toContainText("Installed: content/tracks/map2lap_music_panel_song");
  await expect(card.getByTestId("play-track")).toBeEnabled();
  // A changed setting is a track to build again; the built one comes back with its own setting.
  const length = page.getByRole("slider", {name: "Stage length"});
  await length.press("ArrowRight");
  await expect(card).toContainText("Changed");
  await expect(card).toContainText("231%");
  await expect(steps.first()).toHaveAttribute("data-state", "Waiting");
  await length.press("ArrowLeft");
  await expect(card).toContainText("Done");
  // Another layout of the song has no track yet.
  await page.getByRole("combobox", {name: "Layout", exact: true}).selectOption("circuit");
  await expect(card).toContainText("Not built");
  await expect(card).toContainText("Circuit");
  await expect(card).not.toContainText("231%");
});

test("a failed music build shows its reason in the panel and its trace in the log", async ({page}) => {
  const song = {id: "a", title: "Test song", duration: 200, bpm: 99.6};
  const plan = {music_song_id: "a", title: song.title, music_kind: "route", music_setting: "230", phases: ["song_road", "song_scenery", "song_files", "install"]};
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [song]}}));
  await page.route("**/api/status", route => route.fulfill({json: {state: "error", plan, error: "The disk is full.", log: ["Traceback: no space"],
    progress: {phase: "song_files", step: 3, steps: 4, done: 0, total: 1}, started: 1, elapsed: 2}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const panel = page.getByTestId("track-details");
  await expect(panel).toContainText("The disk is full.");
  await expect(panel.getByRole("listitem", {name: "Writing track file, Failed"})).toBeVisible();
  await expect(panel.getByTestId("build-log")).toContainText("no space");
});

test("a finished map build stays out of the music workspace", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [{id: "a", title: "Test song"}]}}));
  await page.route("**/api/status", route => route.fulfill({json: {state: "done", plan: {title: "Mountain road", phases: ["route", "kn5"]},
    log: ["Terrain written"], result: {name: "mountain_road", title: "Mountain road", kn5_bytes: 1, seconds: 1, tiles: 1, area_m: null, length_m: 900}}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const panel = page.getByTestId("track-details");
  await expect(panel).toContainText("Test song");
  await expect(panel).not.toContainText("Mountain road");
  await expect(panel.getByTestId("build-log")).toBeEmpty();
});

test("Curviness restores the installed value for each layout", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", variants: {space: {route: {name: "stage", setting: "230", curviness: 125}}}},
    {id: "b", title: "Old", track: "legacy"},
  ]}}));
  await page.route("**/api/music/build", route => route.fulfill({status: 409, json: {error: "Close Assetto Corsa first."}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const slider = page.getByRole("slider", {name: "Curviness"});
  const layout = page.getByRole("combobox", {name: "Layout", exact: true});
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(slider).toHaveValue("125");
  await slider.press("Home");
  await expect(slider).toHaveValue("50");
  await expect(play).toBeDisabled();
  await page.getByRole("button", {name: "Reset curviness to default"}).click();
  await expect(slider).toHaveValue("100");
  await slider.press("End");
  await expect(page.getByTestId("track-details")).toContainText("150%");
  const sent = page.waitForRequest("**/api/music/build");
  await page.getByRole("button", {name: "Regenerate track"}).click();
  expect((await sent).postDataJSON()).toMatchObject({kind: "route", setting: "230", curviness: 150});
  await layout.selectOption("circuit");
  await expect(slider).toHaveValue("100");
  await slider.fill("85");
  await expect(page.getByTestId("track-details")).toContainText("85%");
  await layout.selectOption("route");
  await expect(slider).toHaveValue("125");
  await expect(play).toBeEnabled();
  await page.getByRole("combobox", {name: "Song", exact: true}).selectOption("b");
  await expect(slider).toHaveValue("100");
});

test("Elevation profile applies only to Route and restores the installed choice", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", variants: {space: {route: {name: "stage", profile: "alpine"}}}},
    {id: "b", title: "Old", track: "legacy"},
  ]}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const profile = page.getByRole("combobox", {name: "Elevation profile"});
  const layout = page.getByRole("combobox", {name: "Layout", exact: true});
  const play = page.getByRole("button", {name: "Play", exact: true});
  await expect(profile).toHaveValue("alpine");
  await expect(profile.locator("option")).toHaveText(["Mountain", "Downhill", "Alpine", "Extreme"]);
  await profile.selectOption("extreme");
  await expect(play).toBeDisabled();
  await expect(page.getByTestId("track-details")).toContainText("Extreme");
  await layout.selectOption("circuit");
  await expect(profile).toHaveCount(0);
  await layout.selectOption("route");
  await expect(profile).toHaveValue("alpine");
  await expect(play).toBeEnabled();
  await page.getByRole("combobox", {name: "Song", exact: true}).selectOption("b");
  await expect(profile).toHaveValue("mountain");
  await expect(page.locator("#music-profile-hint")).toHaveText("Mostly uphill. Up to 16% uphill and 4% downhill.");
});

test("Design is independent of the layout and restores the built choice", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [
    {id: "a", title: "Test", planet: "alien", variants: {space: {
      route: {name: "stage"}, circuit: {name: "lap", design: "auto", world: "lava"},
    }}},
  ]}}));
  await page.route("**/api/music/build", route => route.fulfill({status: 409, json: {error: "Close Assetto Corsa first."}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  const select = page.getByRole("combobox", {name: "Design", exact: true});
  const layout = page.getByRole("combobox", {name: "Layout", exact: true});
  await expect(layout.locator("option")).toHaveText(["Route", "Circuit"]);
  const preview = page.getByRole("region", {name: "Music track layout"});
  for (const [kind, saved, design] of [["route", "space", "ocean"], ["circuit", "lava", "city"]]) {
    await layout.selectOption(kind);
    await expect(select).toHaveValue(saved);
    const caption = new RegExp(kind + " · " + saved, "i");
    await expect(preview).toContainText(caption);
    await expect(select.locator("option")).toHaveText(["Alien", "Alpine", "City", "Desert", "Ice", "Jungle", "Lava", "Ocean", "Space"]);
    const length = page.getByRole("slider", {name: /length$/});
    const lanes = page.getByRole("slider", {name: "Lanes", exact: true});
    await expect(length).toHaveAttribute("min", "100");
    await expect(length).toHaveAttribute("max", "500");
    await expect(lanes).toHaveAttribute("min", "2");
    await expect(lanes).toHaveAttribute("max", "6");
    await length.fill("275");
    await lanes.fill("6");
    await page.getByRole("switch", {name: "Mixed lanes"}).click();
    await select.selectOption(design);
    await expect(preview).toContainText(caption);
    await expect(page.getByRole("button", {name: "Play", exact: true})).toBeDisabled();
    const request = page.waitForRequest("**/api/music/build");
    await page.getByRole("button", {name: "Regenerate track"}).click();
    expect((await request).postDataJSON()).toMatchObject({kind, design, setting: "275", lanes: 6, mixed_lanes: true});
  }
});

for (const kind of ["route", "circuit"]) {
  test(`Single keeps ${kind} generation and playback separate from live radio`, async ({page}) => {
    await page.route("**/api/music/songs", route => route.fulfill({json: {songs: [{id: "local", title: "Local song"}]}}));
    await page.goto("/");
    await page.getByRole("button", {name: "Music tracks", exact: true}).click();
    await page.locator("#music-layout").selectOption(kind);
    const single = page.getByRole("tabpanel", {name: "Single"});
    await expect(single.getByRole("button", {name: "Generate track"})).toBeEnabled();
    await expect(single.getByRole("button", {name: "Play", exact: true})).toBeDisabled();
    await expect(single.getByRole("button", {name: /Drive live|Drive radio/})).toHaveCount(0);
    await expect(single).not.toContainText("Solo Practice with CSP");
  });
}

test("Radio can preview the selected station before driving", async ({page}) => {
  const preview = await page.request.get("/api/music/radio/oe3", {maxRedirects: 0});
  expect(preview.headers().location).toBe("https://orf-live.ors-shoutcast.at/oe3-q2a");
  await page.route("**/api/music/radio/*", route => route.fulfill({contentType: "audio/wav", body: pulseWav()}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await page.getByRole("tab", {name: "Radio"}).click();
  const panel = page.getByRole("tabpanel", {name: "Radio"});
  await expect(panel.getByRole("combobox")).toHaveCount(2);
  await expect(panel.getByRole("slider")).toHaveCount(1);
  await expect(panel.getByRole("switch")).toHaveCount(0);
  const listen = panel.getByRole("button", {name: "Play", exact: true});
  const audio = page.locator("audio");
  await expect(audio).toHaveJSProperty("paused", true);
  await listen.click();
  await expect(audio).toHaveJSProperty("paused", false);
  await panel.getByRole("button", {name: "Stop", exact: true}).click();
  await expect(audio).toHaveJSProperty("paused", true);
  await listen.click();
  const playing = await audio.elementHandle();
  await page.getByRole("tab", {name: "Single"}).click();
  await expect.poll(() => playing!.evaluate(el => el.hasAttribute("src"))).toBe(false);
  await page.getByRole("tab", {name: "Radio"}).click();
  await listen.click();
  await expect(panel.getByRole("option", {name: /FM4/})).toHaveCount(1);
  await panel.getByLabel("Station", {exact: true}).selectOption("oe3");
  await expect(audio).toHaveJSProperty("paused", true);
  await listen.click();
  await expect(audio).toHaveJSProperty("paused", false);
  await expect(audio).toHaveAttribute("src", "/api/music/radio/oe3");
  await panel.getByLabel("Audio balance").fill("65");
  await panel.getByRole("combobox", {name: "Car"}).selectOption({label: "Test Car"});
  await panel.getByRole("button", {name: "Drive radio"}).click();
  await expect(audio).toHaveJSProperty("paused", true);
  await expect(page.getByRole("tab", {name: "Traffic"})).toBeDisabled();
  await expect(page.getByRole("switch", {name: "Disable damage"})).toBeVisible();
  await expect(page.getByRole("switch", {name: "Disable fuel consumption"})).toBeVisible();
  await expect(page.getByRole("dialog", {name: "Play"}).getByLabel("Car", {exact: true})).toHaveValue("car_a");
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  const payload = (await launch).postDataJSON();
  expect(payload.music_live).toEqual({station: "oe3"});
  expect(payload.clock).toBe(21);
  expect(payload.car).toBe("car_a");
  expect(payload.music_balance).toBe(65);
});

test("Radio starts live Practice without a local song and Mixtape stays empty", async ({page}) => {
  await page.route("**/api/music/songs", route => route.fulfill({json: {songs: []}}));
  await page.goto("/");
  await page.getByRole("button", {name: "Music tracks", exact: true}).click();
  await expect(page.getByRole("tab", {name: "Single"})).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tab", {name: "Mixtape", exact: true})).toContainText("Coming soon");
  await expect(page.getByRole("tab", {name: "Radio", exact: true})).toContainText("Experimental · WIP");
  await page.getByRole("tab", {name: "Mixtape"}).click();
  await expect(page.getByRole("tabpanel", {name: "Mixtape"})).toBeEmpty();
  await page.getByRole("tab", {name: "Radio"}).click();
  await expect(page.getByTestId("track-details")).toBeHidden();
  await expect(page.getByRole("button", {name: "Import song…"})).toHaveCount(0);
  await page.getByLabel("Station", {exact: true}).selectOption("fip");
  await page.getByRole("button", {name: "Drive radio"}).click();
  await page.getByRole("slider", {name: "Time of day"}).fill("870");
  const launch = page.waitForRequest("**/api/play");
  await startDriving(page);
  const payload = (await launch).postDataJSON();
  expect(payload).toMatchObject({session: "practice", clock: 14.5, music_traffic: false, music_live: {station: "fip"}});
  expect(payload.music_live.song_id).toBeUndefined();
});
