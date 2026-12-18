import {expect, startDriving, test} from "./fixtures";

test("the Garage previews parts and drives a separate car, keeping the stock car available", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await expect(page.getByLabel("Garage car")).toHaveValue("bmw_m3_e30");
  await expect(page.getByTestId("garage-view")).toBeVisible();
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
  await expect(page.getByLabel("Vehicle analysis")).toContainText("Front CG");
  await page.getByRole("button", {name: "Club", exact: true}).click();
  await page.getByRole("button", {name: "GT", exact: true}).click();
  await expect(page.getByTestId("garage-mass")).not.toContainText("1275");
  await page.getByRole("button", {name: "Compare stock"}).click();
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
  await page.getByRole("button", {name: "Show build"}).click();
  await page.getByRole("button", {name: "Export to AC"}).click();
  await expect(page.getByRole("tab", {name: "Edited"})).toBeEnabled();
  await expect(page.getByRole("tab", {name: "Edited"})).toHaveAttribute("aria-selected", "true");
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
  await page.getByRole("button", {name: "Test drive"}).click();
  await expect(page.getByRole("dialog").getByLabel("Car", {exact: true})).toHaveValue(/^m2l_e30_/);
  const cars = await (await page.request.get("/api/cars")).json();
  expect(cars.cars.filter((car: {id: string}) => car.id.includes("e30"))).toHaveLength(2);
});

test("Original and Edited separate installed cars, follow exports and remember each selection", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const original = page.getByRole("tab", {name: "Original", exact: true});
  const edited = page.getByRole("tab", {name: "Edited", exact: true});
  const car = page.getByLabel("Garage car");
  const button = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(original).toHaveAttribute("aria-selected", "true");
  await expect(edited).toBeDisabled();
  await expect(car.locator("option")).toHaveCount(3);
  await button("Paint").click();
  await button("Metallic").click();
  await expect(edited).toBeDisabled();
  await button("Export to AC").click();
  await expect(edited).toHaveAttribute("aria-selected", "true");
  await expect(car).toHaveValue(/^m2l_e30_/);
  await original.click();
  await expect(car).toHaveValue("bmw_m3_e30");
  await car.selectOption("car_b");
  await original.press("ArrowRight");
  await expect(edited).toBeFocused();
  await expect(edited).toHaveAttribute("aria-selected", "true");
  await expect(car.locator("option")).toHaveCount(1);
  await expect(car).toHaveValue(/^m2l_e30_/);
  await expect(button("Test drive")).toBeEnabled();
  await expect(page.getByRole("heading", {name: "Edited model"})).toBeVisible();
  await button("Parts").click();
  await expect(page.getByRole("heading", {name: "Edited model"})).toBeVisible();
  const copy = await car.inputValue();
  await page.reload();
  await expect(edited).toHaveAttribute("aria-selected", "true");
  await expect(car).toHaveValue(copy);
  await expect(car.locator("option")).toHaveCount(1);
  await original.click();
  await expect(car).toHaveValue("car_b");
  await expect(car.locator("option")).toHaveCount(3);
  await car.selectOption("bmw_m3_e30");
  await button("GT").click();
  await button("Export to AC").click();
  await expect(page.getByText(/^Installed ·/)).toBeVisible();
  await expect(edited).toHaveAttribute("aria-selected", "true");
  await expect(car.locator("option")).toHaveCount(2);
  await expect(car).not.toHaveValue(copy);
  await car.selectOption(copy);
  await original.click();
  await expect(car).toHaveValue("bmw_m3_e30");
  await edited.click();
  await expect(car).toHaveValue(copy);
});

test("the car tabs recognise earlier export IDs and disambiguate equal names", async ({page}) => {
  await page.route("**/api/cars", route => route.fulfill({json: {cars: [
    {id: "car_b", name: "Touring car B"},
    {id: "m2l_e30_aabbccddee", name: "Unrelated car", edited: false},
    {id: "m2l_paint_123456789a", name: "GTA · Matte"},
    {id: "m2l_paint_abcde01234", name: "GTA · Matte"},
    {id: "renamed", name: "Renamed build", edited: true},
  ]}}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const options = page.getByLabel("Garage car").locator("option");
  await expect(options).toHaveText(["Touring car B", "Unrelated car"]);
  await page.getByRole("tab", {name: "Edited"}).click();
  await expect(options).toHaveText(["01 · GTA · Matte", "02 · GTA · Matte", "Renamed build"]);
});

test("export waits for AC to close and protects later edits to the copy", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByRole("button", {name: "Club", exact: true}).click();
  const save = page.getByRole("button", {name: "Export to AC"});
  await backend.post("/__test/ac-running", {running: true});
  await save.click();
  await expect(page.getByRole("alert")).toContainText("Close Assetto Corsa");
  await backend.post("/__test/ac-running", {running: false});
  await save.click();
  await expect(page.getByRole("button", {name: "Test drive"})).toBeVisible();
  await backend.post("/__test/garage-edit");
  await page.reload();
  await page.getByRole("tab", {name: "Original"}).click();
  await save.click();
  await expect(page.getByRole("alert")).toContainText("edited outside");
});

test("gearing follows the selected final drive and the Garage remembers the fitted E30 parts", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Paint & livery").selectOption("red");
  await page.getByRole("button", {name: "Race", exact: true}).click();
  await page.getByRole("button", {name: "Short", exact: true}).click();
  await expect(page.getByRole("button", {name: "Gearing"})).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Vehicle analysis")).toContainText("3.73");
  await page.reload();
  await expect(page.getByRole("button", {name: "Race", exact: true})).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Paint & livery")).toHaveValue("red");
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(page.getByRole("heading", {name: "Vehicle overview"})).toBeVisible();
  await expect(page.getByText(/Change the finish in Paint|Choose the original BMW M3 E30/)).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Export to AC"})).toHaveCount(0);
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await page.getByRole("button", {name: "Reset build"}).click();
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
});

test("test drive uses the skin shown in the Garage", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Garage car").selectOption("car_b");
  await page.getByLabel("Paint & livery").selectOption("team_blue");
  await page.getByRole("button", {name: "Test drive"}).click();
  const request = page.waitForRequest("**/api/play");
  await startDriving(page);
  expect((await request).postDataJSON()).toMatchObject({car: "car_b", skin: "team_blue"});
});

test("switching liveries keeps the same camera and geometry", async ({page, backend}) => {
  await backend.post("/__test/garage");
  let loads = 0;
  page.on("request", r => { if (r.url().includes("/bmw_m3_e30/geometry?")) loads++; });
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const ready = page.getByRole("button", {name: "Export to AC"});
  await expect(ready).toBeEnabled();
  await page.getByRole("button", {name: "Rear", exact: true}).click();
  const first = loads;
  await page.getByLabel("Paint & livery").selectOption("red");
  await expect(page.getByLabel("Paint & livery")).toHaveValue("red");
  await expect(ready).toBeEnabled();
  expect(loads).toEqual(first);
});

test("air speed scales kit forces independently of mass, parts and export", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByRole("button", {name: "Race", exact: true}).click();
  await page.getByRole("button", {name: "GT", exact: true}).click();
  const analysis = page.getByLabel("Vehicle analysis");
  await expect(analysis).toContainText("506.9");
  const speed = page.getByRole("slider", {name: "Air speed"});
  await expect(speed).toHaveValue("150");
  await speed.fill("100");
  await expect(analysis).toContainText("225.3");
  await expect(analysis).toContainText("49.2");
  await expect(page.getByTestId("garage-mass")).toContainText("1284");
  await page.getByRole("button", {name: "Club", exact: true}).click();
  await expect(page.getByTestId("garage-mass")).toContainText("1283.2");
  await expect(speed).toHaveValue("100");
  await speed.press("Home");
  await expect(analysis).toContainText("0.0 N");
  await expect(page.getByRole("button", {name: "Export to AC"})).toBeEnabled();
});

test("the parts view travels between vehicles and leaves the tuning build untouched", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("GT").click();
  await action("Parts").click();
  await expect(page.getByRole("slider", {name: "Exploded view"})).toBeVisible();
  await expect(action("Export to AC")).toHaveCount(0);
  await action("Body & trim").click();
  await action("Isolate").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "true");
  await action("Show all").click();
  await action("Hide Body & trim").click();
  await expect(action("Show Body & trim")).toBeVisible();
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(action("Hide Body & trim")).toBeVisible();
  await expect(action("Export to AC")).toHaveCount(0);
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await action("Workshop").click();
  await expect(action("GT")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Export to AC")).toBeEnabled();
});

test("pick and reassign a connected piece, remembering only this model's correction", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Export to AC")).toBeEnabled();
  await action("Parts").click();
  await page.getByRole("slider", {name: "Exploded view"}).fill("0");
  await action("Front").click();
  await page.getByTestId("garage-view").click();
  await expect(page.getByLabel("Parts inspector")).toContainText("Unclassified piece");
  await page.getByLabel("Assign piece").selectOption("rear_wing");
  await expect(action("Rear wing")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Parts inspector")).toContainText("Assigned by you");
  await action("Hide piece").click();
  await expect(action("Show Rear wing")).toBeVisible();
  await action("Show all").click();
  await expect(action("Hide Rear wing")).toBeVisible();
  await action("Rear wing").click();
  await expect(page.getByLabel("Parts inspector")).toContainText("Assigned by you");
  await page.reload();
  if (await action("Workshop").getAttribute("aria-pressed") === "true") await action("Parts").click();
  await expect(action("Rear wing")).toBeVisible();
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(action("Body & trim")).toBeVisible();
  await expect(action("Rear wing")).toHaveCount(0);
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await action("Reset grouping").click();
  await expect(action("Body & trim")).toBeVisible();
  await expect(action("Rear wing")).toHaveCount(0);
});

test("the inspector is present on entry for a showroom car, even with an old closed setting", async ({page}) => {
  await page.addInitScript(() => {
    localStorage.setItem("map2lap.garageCar", "car_b");
    localStorage.setItem("map2lap.garageInspector", "closed");
  });
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const panel = page.getByRole("complementary", {name: "Garage inspector"});
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Showroom")).toHaveAttribute("aria-pressed", "true");
  await expect(panel).toBeVisible({timeout: 3000});
  await expect(panel.getByLabel("Dimensions in millimetres")).toContainText("2000");
  const diagram = panel.getByRole("img", {name: "Original position"});
  // The fixture is a flat panel. Its edge must still register in the side view.
  const highlighted = () => diagram.evaluate((c: HTMLCanvasElement) => {
    const data = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    for (let i=0; i<data.length; i+=4) if (data[i+1]-data[i] > 90) return true;
    return false;
  });
  expect(await highlighted()).toBe(false);
  const view = page.getByTestId("garage-view");
  const width = (await view.boundingBox())!.width;
  await panel.getByRole("button", {name: "Inspect Body & trim"}).click();
  await expect(action("Parts")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Body & trim")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(highlighted).toBe(true);
  expect((await view.boundingBox())!.width).toBe(width);
  await action("Hide assembly").click();
  await action("Showroom").click();
  await expect.poll(highlighted).toBe(false);
  await expect(panel.getByRole("button", {name: "Inspect Body & trim"})).toBeVisible();
  await page.getByLabel("Garage car").selectOption("car_a");
  await expect(panel).toBeVisible();
  await expect(panel.getByLabel("Dimensions in millimetres")).toHaveCount(0);
});

test("the inspector stays visible across cars and keeps workshop and part settings", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const panel = page.getByRole("complementary", {name: "Garage inspector"});
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(panel.getByLabel("Vehicle analysis")).toBeVisible();
  await action("GT").click();
  await expect(panel).toContainText("Keeps the factory spoiler");
  const speed = page.getByRole("slider", {name: "Air speed"});
  await speed.fill("105");
  await expect(action("Hide inspector")).toHaveCount(0);
  await action("Parts").click();
  await action("Body & trim").click();
  const elevation = panel.getByRole("img", {name: "Original position"});
  await expect(elevation).toBeVisible();
  const paint = () => elevation.evaluate((c: HTMLCanvasElement) => c.toDataURL());
  const before = await paint();
  await action("Isolate").click();
  await page.getByRole("slider", {name: "Exploded view"}).fill("90");
  expect(await paint()).toBe(before);
  await action("Workshop").click();
  await expect(speed).toHaveValue("105");
  await action("Parts").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByLabel("Parts inspector")).toContainText("Body & trim");
  await action("Workshop").click();
  await expect(speed).toHaveValue("105");
  await expect(action("GT")).toHaveAttribute("aria-pressed", "true");
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(panel.getByRole("heading", {name: "Vehicle overview"})).toBeVisible();
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await expect(panel.getByLabel("Vehicle analysis")).toBeVisible();
});

test("resizing the garage preserves a manual orbit and zoom", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Export to AC")).toBeEnabled();
  await action("Parts").click();
  const view = page.getByTestId("garage-view");
  const original = await view.screenshot();
  const box = (await view.boundingBox())!;
  const x = box.x + box.width/2, y = box.y + box.height/2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x+110, y+50, {steps: 5});
  await page.mouse.up();
  await page.mouse.wheel(0, -70);
  const turned = await view.screenshot();
  expect(turned.equals(original)).toBe(false);
  const size = page.viewportSize()!;
  await page.setViewportSize({...size, width: size.width + 350});
  await expect.poll(async () => (await view.boundingBox())!.width).toBeGreaterThan(box.width);
  await page.setViewportSize(size);
  await expect.poll(async () => (await view.screenshot()).equals(turned)).toBe(true);
});

test("the piece list can reveal a hidden piece and change its assembly without a 3D click", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Parts").click();
  await action("Body & trim").click();
  const panel = page.getByLabel("Parts inspector");
  await expect(panel.getByLabel("Dimensions in millimetres")).toContainText("2000");
  await expect(panel.getByRole("button", {name: /Select piece 1/})).toContainText("paint");
  await action("Hide piece 1").click();
  await expect(action("Show Body & trim")).toBeVisible();
  await action("Show piece 1").click();
  await expect(action("Hide Body & trim")).toBeVisible();
  await panel.getByRole("button", {name: /Select piece 1/}).click();
  await panel.getByLabel("Assign piece").selectOption("splitter");
  await expect(action("Front splitter")).toHaveAttribute("aria-pressed", "true");
  await expect(panel).toContainText("Assigned by you");
  await action("Restore assignment").click();
  await expect(action("Body & trim")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Front splitter")).toHaveCount(0);
  await page.setViewportSize({width: 390, height: 812});
  await expect(panel).toBeVisible();
  await expect(panel.getByLabel("Assign piece")).toHaveValue("body");
});

test("the paint booth edits fine colours and finishes live and exports with the selected kit", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(page.getByRole("heading", {name: "Garage", exact: true})).toHaveCount(0);
  await action("Club").click();
  await action("Paint").click();
  await expect(action("Whole body")).toBeVisible();
  const surfaces = page.getByRole("group", {name: "Paint surfaces"});
  const overflow = await surfaces.evaluate(list => {
    let extra = 0;
    for (let box: Element | null = list; box; box = box.parentElement) {
      if (getComputedStyle(box).overflowX === "auto") extra = Math.max(extra, box.scrollWidth - box.clientWidth);
    }
    return extra;
  });
  expect(overflow).toBe(0);
  await expect(action("Export to AC")).toBeEnabled();
  const view = page.getByTestId("garage-view");
  const original = await view.screenshot();
  const hex = page.getByLabel("Hex colour");
  await hex.fill("#147BE1");
  await hex.press("Enter");
  await action("Metallic").click();
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(false);
  await expect(page.getByLabel("Blue", {exact: true})).toHaveValue("225");
  await page.getByLabel("Red", {exact: true}).fill("45");
  await page.getByRole("slider", {name: "Gloss", exact: true}).fill("71");
  await expect(hex).toHaveValue("#2D7BE1");
  await action("Save colour").click();
  await action("Matte").click();
  await action("Use saved #2D7BE1 Metallic").click();
  await expect(page.getByRole("slider", {name: "Gloss", exact: true})).toHaveValue("71");
  await page.reload();
  await action("Paint").click();
  await expect(hex).toHaveValue("#2D7BE1");
  await expect(action("Metallic")).toHaveAttribute("aria-pressed", "true");
  await action("Compare stock").click();
  await expect(action("Export to AC")).toBeDisabled();
  await action("Show build").click();
  const payload = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  expect((await payload).postDataJSON()).toMatchObject({front: "club", paint: {layers: [
    {ids: [0], coat: {color: "#2D7BE1", gloss: 71, finish: "metallic"}},
  ]}});
  await expect(action("Test drive")).toBeVisible();
  await expect(page.getByRole("tab", {name: "Edited"})).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", {name: "Original"}).click();
  await action("Paint").click();
  await expect(hex).toHaveValue("#2D7BE1");
  await action("Reset paint").click();
  await action("Workshop").click();
  await expect(action("Club")).toHaveAttribute("aria-pressed", "true");
});

test("a showroom car can be painted by picking in 3D without carrying colour to other cars", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await page.getByLabel("Garage car").selectOption("car_b");
  await action("Paint").click();
  await expect(action("Whole body")).toBeVisible();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#FF0000");
  await page.getByLabel("Paint & livery").selectOption("team_blue");
  await expect(page.getByLabel("Hex colour")).toHaveValue("#0000FF");
  await page.getByTestId("garage-view").click();
  await expect(action("Bodywork")).toHaveAttribute("aria-pressed", "true");
  await action("Satin").click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#0000FF");
  await expect(action("Export to AC")).toBeVisible();
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await expect(action("Whole body")).toBeVisible();
  await expect(action("Compare stock")).toHaveCount(0);
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(action("Satin")).toHaveAttribute("aria-pressed", "true");
  await action("Reset paint").click();
  await expect(action("Export to AC")).toHaveCount(0);
});

test("the paint export error refers to the car being edited when its physics are missing", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Garage car").selectOption("car_b");
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Paint").click();
  await action("Matte").click();
  await action("Export to AC").click();
  await expect(page.getByRole("alert")).toContainText("original car");
});

test("the piece eyes keep the assembly isolated when the last piece is hidden and shown", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Parts").click();
  await action("Body & trim").click();
  await action("Isolate").click();
  await action("Hide piece 1").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Isolate")).toBeEnabled();
  await action("Show piece 1").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Assign piece")).toHaveCount(0);
  await action("Isolate").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "false");
});

test("Custom remembers its base livery while stock colours remain selectable", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Garage car").selectOption("car_b");
  const button = (name: string) => page.getByRole("button", {name, exact: true});
  const livery = page.getByLabel("Paint & livery");
  const selected = livery.locator("option:checked");
  await button("Paint").click();
  await livery.selectOption("team_blue");
  const hex = page.getByLabel("Hex colour");
  await expect(hex).toHaveValue("#0000FF");
  await hex.fill("#147BE1");
  await hex.press("Enter");
  await button("Satin").click();
  await expect(selected).toHaveText("Custom");
  await livery.selectOption("team_blue");
  await expect(hex).toHaveValue("#0000FF");
  await expect(button("Export to AC")).toHaveCount(0);
  await livery.selectOption("default");
  await expect(hex).toHaveValue("#FF0000");
  await page.reload();
  await button("Paint").click();
  await expect(livery).toHaveValue("default");
  await expect(hex).toHaveValue("#FF0000");
  await livery.selectOption({label: "Custom"});
  await expect(hex).toHaveValue("#147BE1");
  await expect(button("Satin")).toHaveAttribute("aria-pressed", "true");
  const request = page.waitForRequest("**/api/garage/export");
  await button("Export to AC").click();
  expect((await request).postDataJSON()).toMatchObject({model: "car_b", skin: "team_blue",
    paint: {layers: [{coat: {color: "#147BE1", finish: "satin"}}]}});
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("tab", {name: "Original"})).toHaveAttribute("aria-selected", "true");
  await button("Reset paint").click();
  await expect(livery).toHaveValue("team_blue");
  await expect(livery.locator("option")).toHaveCount(2);
  await expect(hex).toHaveValue("#0000FF");
});

test("Delete confirms one edited car and returns to the original after the last copy", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const button = (name: string) => page.getByRole("button", {name, exact: true});
  const car = page.getByLabel("Garage car");
  await expect(button("Delete")).toHaveCount(0);
  await button("Club").click();
  await button("Export to AC").click();
  await expect(car).toHaveValue(/^m2l_e30_/);
  const first = await car.inputValue();
  await page.getByRole("tab", {name: "Original"}).click();
  await button("Race").click();
  await button("Export to AC").click();
  await expect(car).toHaveValue(/^m2l_e30_/);
  const second = await car.inputValue();
  expect(second).not.toEqual(first);
  await button("Delete").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText(await car.locator("option:checked").innerText());
  await dialog.getByRole("button", {name: "Cancel"}).click();
  await expect(car).toHaveValue(second);
  await backend.post("/__test/ac-running", {running: true});
  await button("Delete").click();
  const confirm = dialog.getByRole("button", {name: "Delete", exact: true});
  await confirm.click();
  await expect(dialog.getByRole("alert")).toContainText("Close Assetto Corsa");
  await backend.post("/__test/ac-running", {running: false});
  await confirm.click();
  await expect(dialog).toHaveCount(0);
  await expect(car).toHaveValue(first);
  await button("Delete").click();
  await confirm.click();
  await expect(car).toHaveValue("bmw_m3_e30");
  await expect(page.getByRole("tab", {name: "Edited"})).toBeDisabled();
  await page.reload();
  await expect(car).toHaveValue("bmw_m3_e30");
  await expect(button("Race")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("tab", {name: "Edited"})).toBeDisabled();
});
