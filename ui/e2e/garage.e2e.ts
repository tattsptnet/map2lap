import {expect, startDriving, test} from "./fixtures";


async function confirmPhysics(page: import("@playwright/test").Page) {
  const dialog = page.getByRole("dialog", {name:"Export to Assetto Corsa"});
  await dialog.getByRole("radio", {name:/Visuals and physics/}).check();
  await dialog.getByRole("button", {name:"Export", exact:true}).click();
}

test("export asks before changing physics and defaults to visuals on every opening", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Wheels","Size"]) await action(name).click();
  await page.getByRole("group",{name:"Front axle"}).getByRole("slider",{name:"Tyre width"}).press("ArrowRight");
  const exports: string[] = [];
  page.on("request", req => {
    if (req.url().endsWith("/api/garage/export")) exports.push(req.postDataJSON().exportMode);
  });
  const dialog = page.getByRole("dialog",{name:"Export to Assetto Corsa"});
  const visual = dialog.getByRole("radio",{name:/Visuals only/});
  await action("Export to AC").click();
  await expect(visual).toBeChecked({timeout:3000});
  await expect(dialog).toContainText("Experimental");
  await dialog.getByRole("radio",{name:/Visuals and physics/}).check();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await action("Export to AC").click();
  await expect(visual).toBeChecked();
  await action("Cancel").click();
  expect(exports).toEqual([]);
  await action("Export to AC").click();
  await dialog.getByRole("button",{name:"Export",exact:true}).click();
  await expect(page.getByText(/^Installed ·/)).toContainText("Visuals only");
  expect(exports).toEqual(["visual"]);
  const car = page.getByLabel("Garage car");
  const copy = await car.inputValue();
  await page.getByRole("tab",{name:"Original"}).click();
  await action("Export to AC").click();
  await confirmPhysics(page);
  await expect(page.getByRole("tab",{name:"Edited"})).toHaveAttribute("aria-selected","true");
  await expect(car).not.toHaveValue(copy);
  expect(exports).toEqual(["visual","physics"]);
});
async function openTuning(page: import("@playwright/test").Page) {
  await page.getByRole("button", {name: "Customize", exact: true}).click();
  await page.getByRole("button", {name: "Tuning", exact: true}).click();
}

test("the first original is the default even when an E30 kit is available", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/api/cars", route => route.fulfill({json: {cars: [
    {id: "car_b", name: "A touring car"}, {id: "bmw_m3_e30", name: "BMW M3 E30"},
  ]}}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await expect(page.getByLabel("Garage car")).toHaveValue("car_b", {timeout: 5000});
  await page.getByRole("button", {name: "Customize", exact: true}).click();
  await expect(page.getByRole("button", {name: "Tuning"})).toHaveCount(0);
});

test("the Garage previews parts and drives a separate car, keeping the stock car available", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await expect(page.getByLabel("Garage car")).toHaveValue("bmw_m3_e30");
  await expect(page.getByTestId("garage-view")).toBeVisible();
  await openTuning(page);
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
  await expect(page.getByLabel("Vehicle analysis")).toContainText("Front CG");
  await page.getByRole("button", {name: "Club", exact: true}).click();
  await page.getByRole("button", {name: "GT", exact: true}).click();
  await expect(page.getByTestId("garage-mass")).not.toContainText("1275");
  await page.getByRole("button", {name: "Compare stock"}).click();
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
  await page.getByRole("button", {name: "Show build"}).click();
  await page.getByRole("button", {name: "Export to AC"}).click();
  await confirmPhysics(page);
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
  await button("Customize").click();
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
  await button("Exploded").click();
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
  await openTuning(page);
  await button("GT").click();
  await button("Export to AC").click();
  await confirmPhysics(page);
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
  await openTuning(page);
  await page.getByRole("button", {name: "Club", exact: true}).click();
  const save = page.getByRole("button", {name: "Export to AC"});
  await backend.post("/__test/ac-running", {running: true});
  await save.click();
  await confirmPhysics(page);
  await expect(page.getByRole("alert")).toContainText("Close Assetto Corsa");
  await backend.post("/__test/ac-running", {running: false});
  await save.click();
  await confirmPhysics(page);
  await expect(page.getByRole("button", {name: "Test drive"})).toBeVisible();
  await backend.post("/__test/garage-edit");
  await page.reload();
  await page.getByRole("tab", {name: "Original"}).click();
  await save.click();
  await confirmPhysics(page);
  await expect(page.getByRole("alert")).toContainText("edited outside");
});

test("gearing follows the selected final drive and the Garage remembers the fitted E30 parts", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Paint & livery").selectOption("red");
  await openTuning(page);
  await page.getByRole("button", {name: "Race", exact: true}).click();
  await page.getByRole("button", {name: "Short", exact: true}).click();
  await expect(page.getByRole("button", {name: "Gearing"})).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Vehicle analysis")).toContainText("3.73");
  await page.reload();
  await openTuning(page);
  await expect(page.getByRole("button", {name: "Race", exact: true})).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Paint & livery")).toHaveValue("red");
  await page.getByRole("button", {name: "Showroom", exact: true}).click();
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(page.getByRole("heading", {name: "Vehicle overview"})).toBeVisible();
  await expect(page.getByText(/Change the finish in Paint|Choose the original BMW M3 E30/)).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Export to AC"})).toHaveCount(0);
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await page.getByRole("button", {name: "Reset car"}).click();
  await openTuning(page);
  await expect(page.getByTestId("garage-mass")).toContainText("1275");
});

test("track selection and test drive stay in Showroom and use the selected skin", async ({page}) => {
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  await page.getByLabel("Garage car").selectOption("car_b");
  await page.getByLabel("Paint & livery").selectOption("team_blue");
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  const track = page.getByLabel("Test track");
  await expect(track).toBeVisible();
  const selected = await track.inputValue();
  for (const mode of ["Exploded", "Customize"]) {
    await action(mode).click();
    await expect(track).toHaveCount(0, {timeout: 2000});
    await expect(action("Test drive")).toHaveCount(0);
  }
  await action("Showroom").click();
  await expect(track).toHaveValue(selected);
  await action("Test drive").click();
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
  const ready = page.getByRole("button", {name: "Test drive"});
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
  await openTuning(page);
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

test("Showroom switches assembly views and keeps the inspector out of Customize", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  const tabs = page.getByRole("group", {name: "Garage view"});
  await expect(tabs.getByRole("button")).toHaveText(["Showroom", "Customize"]);
  await expect(action("Assembled")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Vehicle overview")).toBeVisible();
  await expect(action("GT")).toHaveCount(0);
  await expect(action("Test drive")).toBeEnabled();
  const view = page.getByTestId("garage-view");
  const assembled = await settledView(view);
  await action("Exploded").click();
  await expect(action("Showroom")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Car assemblies")).toBeVisible();
  await expect.poll(async () => (await view.screenshot()).equals(assembled)).toBe(false);
  await action("Assembled").click();
  await expect.poll(async () => (await view.screenshot()).equals(assembled)).toBe(true);
  await action("Exploded").click();
  await action("Customize").click();
  await expect(action("Exploded")).toHaveCount(0);
  await expect(page.getByLabel("Car assemblies")).toHaveCount(0);
  await expect(action("Wheels")).toBeVisible();
  await expect(page.getByRole("complementary",{name:"Garage inspector"})
    .getByRole("heading",{name:"Customize",exact:true})).toHaveCount(0,{timeout:1000});
  await action("Showroom").click();
  await expect(action("Assembled")).toHaveAttribute("aria-pressed", "true");
});

test("Exploded keeps the fitted wheels, cap, paint and tyre dimensions in the current build", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  const view = page.getByTestId("garage-view");
  for (const name of ["Customize","Wheels"]) await action(name).click();
  await page.getByLabel("Rim design").selectOption("car_b");
  await expect(action("Export to AC")).toBeEnabled();
  for (const name of ["Colour #CA1325","Caps","Plain cap","Size"]) await action(name).click();
  await page.getByRole("group",{name:"Front axle"}).getByRole("slider",{name:"Tyre width"}).press("ArrowRight");
  await expect(action("Export to AC")).toBeEnabled();
  await action("Showroom").click();
  await action("Reset").click();
  await action("Exploded").click();
  await expect(page.getByLabel("Parts inspector").getByRole("heading",{name:"Custom build"})).toBeVisible({timeout:1500});
  await action("Rims").click();
  await expect(page.getByLabel("Assembly pieces")).toContainText("Centre cap",{timeout:3000});
  await expect(page.getByLabel("Assembly pieces")).toContainText("Fitted rim");
  await action("Show all").click();
  await page.getByRole("slider",{name:"Exploded view"}).fill("0");
  const box = (await view.boundingBox())!;
  const car = () => page.screenshot({clip:{x:box.x+10,y:box.y+145,width:box.width-20,height:box.height-230}});
  await settledView(view);
  const exploded = await car();
  await action("Assembled").click();
  await expect.poll(async () => (await car()).equals(exploded),{timeout:3000}).toBe(true);
  await action("Compare stock").click();
  await expect.poll(async () => (await car()).equals(exploded)).toBe(false);
});

test("the parts view travels between vehicles and leaves the tuning build untouched", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await openTuning(page);
  await action("GT").click();
  await page.getByRole("button", {name: "Showroom", exact: true}).click();
  await action("Exploded").click();
  await expect(page.getByRole("slider", {name: "Exploded view"})).toBeVisible();
  await expect(action("Rear wing")).toBeVisible({timeout:3000});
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
  await action("Assembled").click();
  await openTuning(page);
  await expect(action("GT")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Export to AC")).toBeEnabled();
});

test("pick and reassign a connected piece, remembering only this model's correction", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Test drive")).toBeEnabled();
  await action("Exploded").click();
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
  if (await action("Assembled").getAttribute("aria-pressed") === "true") await action("Exploded").click();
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
  await expect(action("Exploded")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Body & trim")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(highlighted).toBe(true);
  expect((await view.boundingBox())!.width).toBe(width);
  await action("Hide assembly").click();
  await action("Assembled").click();
  await expect.poll(highlighted).toBe(false);
  await expect(panel.getByRole("button", {name: "Inspect Body & trim"})).toBeVisible();
  await page.getByLabel("Garage car").selectOption("car_a");
  await expect(panel).toBeVisible();
  await expect(panel.getByLabel("Dimensions in millimetres")).toHaveCount(0);
});

test("the inspector stays visible across cars and keeps tuning and part settings", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const panel = page.getByRole("complementary", {name: "Garage inspector"});
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await openTuning(page);
  await expect(panel.getByLabel("Vehicle analysis")).toBeVisible();
  await action("GT").click();
  await expect(panel).toContainText("Keeps the factory spoiler");
  const speed = page.getByRole("slider", {name: "Air speed"});
  await speed.fill("105");
  await expect(action("Hide inspector")).toHaveCount(0);
  await page.getByRole("button", {name: "Showroom", exact: true}).click();
  const diagram = panel.getByRole("img", {name: "Original position"});
  await expect.poll(() => diagram.evaluate((c: HTMLCanvasElement) => {
    const pixels = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    return pixels.some((channel, i) => i % 4 === 3 && channel > 0);
  }), {timeout: 2000}).toBe(true);
  await action("Exploded").click();
  await action("Body & trim").click();
  await expect(diagram).toBeVisible();
  const paint = () => diagram.evaluate((c: HTMLCanvasElement) => c.toDataURL());
  const before = await paint();
  await action("Isolate").click();
  await page.getByRole("slider", {name: "Exploded view"}).fill("90");
  expect(await paint()).toBe(before);
  await action("Assembled").click();
  await expect(panel.getByLabel("Vehicle overview")).toBeVisible();
  await action("Exploded").click();
  await expect(action("Isolate")).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByLabel("Parts inspector")).toContainText("Body & trim");
  await action("Assembled").click();
  await openTuning(page);
  await expect(speed).toHaveValue("105");
  await expect(action("GT")).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", {name: "Showroom", exact: true}).click();
  await page.getByLabel("Garage car").selectOption("car_b");
  await expect(panel.getByRole("heading", {name: "Vehicle overview"})).toBeVisible();
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await openTuning(page);
  await expect(panel.getByLabel("Vehicle analysis")).toBeVisible();
});

test("resizing the garage preserves a manual orbit and zoom", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Test drive")).toBeEnabled();
  await action("Exploded").click();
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
  await action("Exploded").click();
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
  await openTuning(page);
  await action("Club").click();
  await action("Body").click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toBeVisible();
  await expect(action("Body")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Paint surfaces")).toHaveCount(0);
  await expect(page.getByLabel("Paint over livery")).not.toBeChecked();
  const surfaces = page.getByRole("complementary",{name:"Garage inspector"}).getByRole("combobox", {name: "Body panels"});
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
  await action("Customize").click();
  await expect(hex).toHaveValue("#2D7BE1");
  await expect(action("Metallic")).toHaveAttribute("aria-pressed", "true");
  await action("Compare stock").click();
  await expect(action("Export to AC")).toBeDisabled();
  await action("Show build").click();
  const payload = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  await confirmPhysics(page);
  expect((await payload).postDataJSON()).toMatchObject({front: "club", paint: {layers: [
    {ids: [0], coat: {color: "#2D7BE1", gloss: 71, finish: "metallic"}},
  ]}});
  await expect(action("Test drive")).toBeVisible();
  await expect(page.getByRole("tab", {name: "Edited"})).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", {name: "Original"}).click();
  await action("Customize").click();
  await expect(hex).toHaveValue("#2D7BE1");
  await action("Reset paint").click();
  await action("Showroom").click();
  await openTuning(page);
  await expect(action("Club")).toHaveAttribute("aria-pressed", "true");
});

test("a showroom car can be painted by picking in 3D without carrying colour to other cars", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await page.getByLabel("Garage car").selectOption("car_b");
  await action("Customize").click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toBeVisible();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#FF0000");
  await page.getByLabel("Paint & livery").selectOption("team_blue");
  await expect(page.getByLabel("Hex colour")).toHaveValue("#0000FF");
  await page.getByTestId("garage-view").click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toHaveValue("body");
  await action("Satin").click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#0000FF");
  await expect(action("Export to AC")).toBeVisible();
  await page.getByLabel("Garage car").selectOption("bmw_m3_e30");
  await expect(page.getByRole("combobox",{name:"Body panels"})).toBeVisible();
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
  await action("Customize").click();
  await action("Matte").click();
  await action("Export to AC").click();
  await expect(page.getByRole("alert")).toContainText("original car");
});

test("the piece eyes keep the assembly isolated when the last piece is hidden and shown", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Exploded").click();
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
  await button("Customize").click();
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
  await button("Customize").click();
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
  await openTuning(page);
  await button("Club").click();
  await button("Export to AC").click();
  await confirmPhysics(page);
  await expect(car).toHaveValue(/^m2l_e30_/);
  const first = await car.inputValue();
  await page.getByRole("tab", {name: "Original"}).click();
  await openTuning(page);
  await button("Race").click();
  await button("Export to AC").click();
  await confirmPhysics(page);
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
  await openTuning(page);
  await expect(button("Race")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("tab", {name: "Edited"})).toBeDisabled();
});

// Paint and camera changes reach the canvas on the next animation frame.
async function settledView(view: import("@playwright/test").Locator) {
  await view.evaluate(() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok))));
  return view.screenshot();
}

// One material, uneven wheel counts, with the rear wheel first in the model.
// A centre click in a wheel close-up hits its little square cap.
function rimModel(noSidewall?: string) {
  const buffers: Buffer[] = [];
  let start = 0;
  const batches = (["RR", "LF", "LR", "RF"] as const).flatMap((corner, i) => {
    const side = corner[0] === "L" ? -1 : 1, z = corner[1] === "F" ? -1 : 1;
    const vertices: number[] = [], indices: number[] = [];
    function square(x: number, y: number, half: number) {
      const start = vertices.length/8;
      for (const [dy, dz] of [[-1,-1], [1,-1], [1,1], [-1,1]])
        vertices.push(side*x, .3+y+dy*half, z+side*dz*half, side,0,0, 0,0);
      indices.push(start,start+1,start+2, start,start+2,start+3);
    }
    const wheel = {corner, pivot: [.8*side,.3,z], radius: .3,
      size: {track:1500, rim:15, width:200, diameter:600, centre:.75*side, radius:.3, lip:.2, span:.2},
      sidewall: corner === noSidewall ? undefined : {inner: 67, radius: .3, centre: .75*side}};
    square(.79, 0, .3);
    buffers.push(Buffer.from(new Float32Array(vertices).buffer), Buffer.from(new Uint32Array(indices).buffer));
    const tyre = {material: 0, vertices: 4, indices: 6, pieces: [[6,"tyres","shape"]],
      wheel, paintStart: 9+i, paint: [[0,"tyres",[0,6]]]};
    vertices.length = indices.length = 0;
    square(.8, 0, .2);
    square(.81, 0, .04);
    if (corner === "LF") square(.81, .06, .01);
    const pieces = Array.from({length: indices.length/6}, () => [6, "rims", "shape"]);
    buffers.push(Buffer.from(new Float32Array(vertices).buffer), Buffer.from(new Uint32Array(indices).buffer));
    const rim = {material: 0, vertices: vertices.length/8, indices: indices.length, pieces,
      wheel, paintStart: start, paint: pieces.map((_, i) => [i,"rims",[6*i,6]])};
    start += pieces.length;
    return [tyre, rim];
  });
  const json = JSON.stringify(batches);
  const header = Buffer.from(json.padEnd(Math.ceil(json.length/4)*4));
  return Buffer.concat([Buffer.from(new Uint32Array([header.length]).buffer), header, ...buffers]);
}

test("rim paint skips the Part list and frames the whole wheel or a picked piece", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Customize").click();
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const view = page.getByTestId("garage-view");
  const original = await settledView(view);
  const surfaces = page.getByRole("group", {name: "Customization"});
  await expect(surfaces).toBeVisible({timeout:2000});
  await expect(surfaces.getByRole("button", {name: "Wheels"})).toContainText("4 wheels");
  await expect(surfaces.getByRole("button", {name: /Rims|Tyres/})).toHaveCount(0);
  await action("Wheels").click();
  await expect(action("Rims")).toHaveAttribute("aria-pressed", "true");
  const inspector = page.getByRole("complementary", {name: "Garage inspector"});
  const wheel = inspector.getByRole("combobox", {name: "Wheel", exact: true});
  await expect(wheel).toBeVisible({timeout: 2000});
  await expect(wheel.locator("option")).toHaveText(
    ["All wheels", "Front left", "Front right", "Rear left", "Rear right"]);
  const part = page.getByRole("combobox", {name: "Part", exact: true});
  await expect(part).toHaveCount(0, {timeout: 2000});
  await expect(page.getByText(/Select a wheel to list its pieces/)).toHaveCount(0);
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await expect(part).toHaveCount(0);
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(false);
  await action("Reset").click();
  await page.mouse.move(0, 0);
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(true);
  const cover = page.getByLabel("Paint over livery");
  await expect(cover).toBeChecked();
  await action("Matte").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("all");
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("RR");
  await expect(part).toHaveCount(0);
  await view.click();
  await expect(inspector.getByText(/Piece 2/)).toBeVisible();
  await cover.uncheck();
  await action("Solid").click();
  await expect(cover).not.toBeChecked();
  await expect(page.getByText(/If the original texture hides/)).toBeVisible();
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  expect((await request).postDataJSON().paint.layers).toMatchObject([
    {ids: [1], coat: {finish: "solid"}}, {ids: [2,3,4], coat: {finish: "matte", cover: true}},
  ]);
});

test("Wheels keeps the main tab selected and uses only the saved colour on rubber", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await expect(page.getByRole("group", {name:"Wheel surface"}).getByRole("button")).toHaveText(["Size", "Rims", "Rubber", "Brakes"]);
  await expect(action("Sidewall")).toHaveCount(0);
  for (const name of ["Colour #CA1325", "Metallic", "Save colour", "Restore", "Caps"]) await action(name).click();
  await expect(action("Rims")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Caps")).toHaveAttribute("aria-pressed", "true");
  await action("Rubber").click();
  await expect(action("Caps")).toHaveCount(0);
  await action("Sidewall").click();
  await expect(action("Rubber")).toHaveAttribute("aria-pressed", "true");
  await expect(action("Sidewall")).toHaveAttribute("aria-pressed", "true");
  await action("Colour").click();
  await action("Use saved #CA1325").click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  expect((await request).postDataJSON().paint.layers[0].coat).toEqual(
    {color:"#CA1325", finish:"matte", gloss:8, metal:0, flakes:0, clear:0});
});

test("rubber can be painted on one tyre independently of the rims", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Customize").click();
  await action("Wheels").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await action("Rubber").click();
  await expect(page.getByRole("combobox", {name: "Wheel", exact: true})).toHaveValue("LF");
  await expect(action("Colour")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", {name: "Finish"})).toHaveCount(0);
  await expect(action("Gloss")).toHaveCount(0);
  await expect(page.getByRole("slider", {name: "Clear coat"})).toHaveCount(0);
  await expect(page.getByLabel("Paint over livery")).toHaveCount(0);
  await action("Colour #CA1325").click();
  await action("Rims").click();
  await expect(page.getByLabel("Paint over livery")).toBeChecked();
  await expect(action("Restore")).toHaveCount(0);
  await expect(page.getByRole("combobox", {name: "Wheel", exact: true})).toHaveValue("LF");
  await action("Rubber").click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  expect((await request).postDataJSON().paint.layers).toMatchObject([
    {ids: [10], coat: {color: "#CA1325", finish: "matte"}},
  ]);
});

test("sidewall lettering and symbols stay on their tyre without repainting the rubber", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Customize").click();
  await action("Wheels").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await action("Rubber").click();
  await action("Sidewall").click();
  const result = page.waitForResponse("**/api/garage/sidewall");
  await action("Race").click();
  expect((await result).ok()).toBe(true);
  await page.getByLabel("Sidewall text").fill("APEX");
  await expect(page.getByRole("slider", {name:"Letter height"})).toBeVisible({timeout:2000});
  await page.getByRole("slider", {name:"Letter height"}).fill("125");
  await page.getByRole("slider", {name:"Letter spacing"}).fill("30");
  await expect(page.getByRole("combobox", {name: "Wheel", exact: true})).toHaveValue("LF");
  await page.getByLabel("Repeat around tyre").selectOption("4");
  await action("Bolt").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("RR");
  await expect(action("None")).toHaveAttribute("aria-pressed", "true");
  await action("Star").click();
  await expect(page.getByLabel("Sidewall text")).toHaveValue("");
  await action("None").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await expect(page.getByLabel("Sidewall text")).toHaveValue("APEX");
  await page.reload();
  await action("Customize").click();
  await action("Wheels").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await action("Rubber").click();
  await action("Sidewall").click();
  await expect(page.getByRole("slider", {name:"Letter height"})).toHaveValue("125");
  await expect(page.getByRole("slider", {name:"Letter spacing"})).toHaveValue("30");
  await expect(page.getByLabel("Repeat around tyre")).toHaveValue("4");
  await expect(action("Bolt")).toHaveAttribute("aria-pressed", "true");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const paint = (await request).postDataJSON().paint;
  expect(paint.layers).toEqual([]);
  expect(Object.keys(paint.sidewalls)).toEqual(["LF"]);
  expect(paint.sidewalls.LF).toMatchObject({style:"race", text:"APEX", repeat:4, symbol:"bolt", letterHeight:125, letterSpacing:30});
});

test("sidewall colour pickers stay inside the window and edit stripe and lettering separately", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  for (const name of ["Customize", "Wheels", "Rubber", "Sidewall", "Race"]) await action(name).click();
  await expect(page.getByRole("group", {name: "Sidewall design"}).getByRole("button")).toHaveText(
    ["None", "Whitewall", "Pinstripe", "Twin stripe", "Letters", "Race"]);
  for (const [name, hex] of [["Stripe colour", "#CA1325"], ["Lettering colour", "#1848BE"]]) {
    await expect(action(name)).toBeVisible({timeout: 2000});
    await action(name).click();
    const picker = page.getByRole("dialog", {name});
    for (const size of [{width: 1440, height: 900}, {width: 1024, height: 520}, {width: 360, height: 740}]) {
      await page.setViewportSize(size);
      await expect(picker).toBeInViewport({ratio: 1});
      await expect(picker.getByLabel("Hex colour")).toBeInViewport({ratio: 1});
      await expect(picker.getByRole("group", {name: "Colour palette"})).toBeInViewport({ratio: 1});
    }
    await expect(picker.getByLabel("Hex colour")).toHaveValue("#FFCE21");
    await picker.getByLabel("Hex colour").fill(hex);
    await picker.getByRole("button", {name: "Done"}).click();
    await expect(picker).toBeHidden();
  }
  await action("Stripe colour").click();
  await expect(page.getByRole("dialog").getByLabel("Hex colour")).toHaveValue("#CA1325");
  await page.keyboard.press("Escape");
  await action("Lettering colour").click();
  await expect(page.getByRole("dialog").getByLabel("Hex colour")).toHaveValue("#1848BE");
});

test("Wheels keeps Sidewall active and skips unsupported wheels without changing their rubber", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel("RF")}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  for (const name of ["Customize", "Wheels", "Rubber", "Sidewall"]) await action(name).click();
  await expect(page.getByRole("combobox", {name: "Wheel", exact: true}).locator('option[value="RF"]')).toBeDisabled({timeout: 2000});
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LR");
  await expect(action("Sidewall")).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("all");
  await action("Pinstripe").click();
  await action("Colour").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("RF");
  await expect(action("Sidewall")).not.toBeEnabled();
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const paint = (await request).postDataJSON().paint;
  expect(paint.layers).toEqual([]);
  expect(Object.keys(paint.sidewalls).sort()).toEqual(["LF", "LR", "RR"]);
});

test("wheel close-ups allow orbit and pan and keep the view across surface changes", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await action("Customize").click();
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const view = page.getByTestId("garage-view");
  const original = await settledView(view);
  await action("Wheels").click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(false);
  const box = (await view.boundingBox())!;
  const x = box.x + box.width/2, y = box.y + box.height/2;
  async function drag(dx: number, dy: number, button: "left" | "right") {
    const before = await settledView(view);
    await page.mouse.move(x, y);
    await page.mouse.down({button});
    await page.mouse.move(x+dx, y+dy, {steps: 5});
    await page.mouse.up({button});
    // Keep the hover tint out of the comparison so only camera motion counts.
    await page.mouse.move(0, 0);
    expect((await settledView(view)).equals(before)).toBe(false);
  }
  await drag(65, 0, "left");
  await drag(0, -18, "left");
  await drag(85, 40, "right");
  const moved = await settledView(view);
  for (const name of ["Rubber", "Sidewall", "Rims"]) {
    await action(name).click();
    await expect(page.getByRole("combobox", {name: "Wheel", exact: true})).toHaveValue("LF");
    await expect.poll(async () => (await view.screenshot()).equals(moved), {timeout: 2000}).toBe(true);
  }
  await action("Reset").click();
  await page.mouse.move(0, 0);
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(true);
});

test("hover previews just the pointed piece in Customize and Exploded without selecting or recolouring it", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  await expect(action("Test drive")).toBeEnabled();
  const view = page.getByTestId("garage-view");
  async function checkHover(position?: {x: number; y: number}) {
    await page.mouse.move(0, 0);
    const original = await settledView(view);
    await view.hover({position});
    await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(false);
    await page.mouse.move(0, 0);
    await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(true);
  }
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  await checkHover();
  await expect(action("Reset paint")).toHaveCount(0);
  await expect(page.getByText(/Piece 2/)).toHaveCount(0);
  await action("Colour #CA1325").click();
  await checkHover();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  await action("Showroom").click();
  await action("Exploded").click();
  await page.getByRole("slider", {name:"Exploded view"}).fill("0");
  await action("Side").click();
  const box = (await view.boundingBox())!;
  // The wheel-only fixture has empty space in the middle when seen from the side.
  await checkHover({x: box.width*.17, y: box.height*.53});
  await expect(page.getByLabel("Assign piece")).toHaveCount(0);
});

test("the sidewall library searches offline, imports artwork and restores custom colours", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact:true});
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  for (const name of ["Rubber", "Sidewall"]) await action(name).click();
  await expect(action("Decal library")).toBeVisible({timeout:2000});
  await action("Decal library").click();
  const gallery = page.getByRole("dialog", {name:"Decal library"});
  await expect(gallery).toBeInViewport({ratio:1});
  await gallery.getByRole("searchbox").fill("checkered");
  await action("Checkered flag").click();
  await action("Decal library").click();
  await action("Flags").click();
  await gallery.getByRole("searchbox").fill("Austria");
  const ready = page.waitForResponse(r => r.url().endsWith("/api/garage/sidewall") &&
    r.request().postDataJSON().design.symbol === "flag-at");
  await action("Austria").click();
  expect((await ready).ok()).toBe(true);
  await action("Decal library").click();
  const file = gallery.locator('input[type="file"]');
  await file.setInputFiles({name:"broken.png", mimeType:"image/png", buffer:Buffer.from("broken")});
  await expect(gallery.getByRole("alert")).toBeVisible();
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="13" fill="#33CC44"/></svg>';
  // User files can be larger than the entire bundled library.
  const source = svg.replace("<circle", " ".repeat(2*1024*1024)+"<circle");
  await file.setInputFiles({name:"Green dot.svg", mimeType:"image/svg+xml", buffer:Buffer.from(source)});
  await expect(gallery).toBeHidden();
  await action("Custom").click();
  await action("Symbol colour").click();
  await page.getByRole("dialog", {name:"Symbol colour"}).getByLabel("Hex colour").fill("#33AACC");
  await action("Done").click();
  await page.getByLabel("Symbol size").fill("120");
  await page.getByLabel("Symbol rotation").fill("45");
  await page.getByLabel("Sidewall text").fill("TEST");
  await action("After").click();
  await page.reload();
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await page.getByRole("combobox", {name: "Wheel", exact: true}).selectOption("LF");
  for (const name of ["Rubber", "Sidewall", "Decal library", "My symbols"]) await action(name).click();
  await expect(action("Green dot")).toBeVisible();
  expect(await page.evaluate(async () => {
    const db = await new Promise<IDBDatabase>(resolve => {
      const open = indexedDB.open("map2lap.garageDecals");
      open.onsuccess = () => resolve(open.result);
    });
    const result = await new Promise<number>(resolve => {
      const all = db.transaction("symbols").objectStore("symbols").getAll();
      all.onsuccess = () => resolve(all.result[0].original.size);
    });
    db.close();
    return result;
  })).toBe(source.length);
  await page.setViewportSize({width:390,height:700});
  await expect(gallery).toBeInViewport({ratio:1});
  await page.keyboard.press("Escape");
  await page.setViewportSize({width:1500,height:900});
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const walls = (await request).postDataJSON().paint.sidewalls;
  expect(Object.keys(walls)).toEqual(["LF"]);
  expect(walls.LF).toMatchObject({symbol:"upload", symbolInk:"#33AACC", position:"after", rotation:45, symbolSize:120});
  expect(walls.LF.image).toMatch(/^data:image\/png;base64,/);
});

test("wheel playback turns the selected tyre and pauses without editing the car", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Wheels"]) await action(name).click();
  await page.getByRole("combobox",{name:"Wheel",exact:true}).selectOption("LF");
  await page.getByLabel("Rim design").selectOption("car_b");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy","false");
  for (const name of ["Rubber","Sidewall","Race"]) await action(name).click();
  await expect(page.getByLabel("Repeat around tyre")).toHaveValue("2",{timeout:2000});
  await page.getByLabel("Repeat around tyre").selectOption("1");
  await page.waitForResponse("**/api/garage/sidewall");
  const view = page.getByTestId("garage-view");
  const draft = () => page.evaluate(() => localStorage.getItem("map2lap.paint.bmw_m3_e30"));
  const before = await draft();
  const still = await settledView(view);
  await action("Spin wheel").click();
  await expect.poll(async () => (await settledView(view)).equals(still)).toBe(false);
  await action("Pause wheel").click();
  const paused = await settledView(view);
  expect(paused.equals(still)).toBe(false);
  expect((await settledView(view)).equals(paused)).toBe(true);
  await action("Spin wheel").click();
  await action("Rims").click();
  await expect(action("Pause wheel")).toBeVisible();
  await action("Showroom").click();
  await action("Customize").click();
  await expect(action("Spin wheel")).toBeVisible();
  expect(await draft()).toBe(before);
});

for (const label of ["Rim design", "Tread source"]) {
  test(label+" previews arrow navigation before confirmation and Escape restores the wheel", async ({page, backend}) => {
    await backend.post("/__test/garage-rims");
    await page.route("**/api/cars", route => route.fulfill({json:{cars:[
      {id:"bmw_m3_e30", name:"BMW M3 E30"}, {id:"car_b", name:"Touring car B"},
    ]}}));
    await page.goto("/");
    await page.getByTestId("nav-garage").click();
    const action = (name:string) => page.getByRole("button",{name,exact:true});
    for (const name of ["Customize","Wheels"]) await action(name).click();
    await page.getByRole("combobox", {name:"Wheel", exact:true}).selectOption("LF");
    if (label === "Tread source") {
      await action("Rubber").click();
      await action("Tread").click();
    }
    const picker = page.getByLabel(label);
    await expect(picker.locator('option[value="car_b"]')).toHaveCount(1);
    const view = page.getByTestId("garage-view");
    await expect(view).toHaveAttribute("aria-busy","false");
    // Keep the open list's shadow and the loading message out of the comparison.
    const box = (await view.boundingBox())!;
    const wheel = () => page.screenshot({clip:{x:box.x+box.width/2-210, y:box.y+box.height/2-210, width:420, height:420}});
    await settledView(view);
    const original = await wheel();
    const draft = () => page.evaluate(() => localStorage.getItem("map2lap.paint.bmw_m3_e30"));
    const before = await draft();
    await picker.click();
    await page.keyboard.press("ArrowDown");
    await expect(picker).toHaveValue("car_b", {timeout:2000});
    await expect(view).toHaveAttribute("aria-busy","false");
    await expect.poll(async () => (await wheel()).equals(original)).toBe(false);
    expect(await draft()).toBe(before);
    await page.keyboard.press("ArrowUp");
    await expect(view).toHaveAttribute("aria-busy","false");
    await expect.poll(async () => (await wheel()).equals(original)).toBe(true);
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Escape");
    await expect(picker).toHaveValue("");
    await expect(view).toHaveAttribute("aria-busy","false");
    await expect.poll(async () => (await wheel()).equals(original)).toBe(true);
    expect(await draft()).toBe(before);
    await picker.press("ArrowDown");
    expect(await draft()).toBe(before);
    await page.keyboard.press("Enter");
    await expect(picker).toHaveValue("car_b");
    const saved = JSON.parse((await draft())!);
    if (label === "Rim design") expect(saved.rims).toEqual({LF:"car_b"});
    else expect(saved).toMatchObject({treadSources:{LF:"car_b"}, compound:{model:"car_b", index:0}});
    await picker.click();
    await page.getByRole("listbox",{name:"Available cars"}).getByRole("option",{name:/Original/}).click();
    await expect(picker).toHaveValue("");
    expect(await draft()).toBeFalsy();
  });
}

test("fitted rims follow the wheel dropdown and export without a rubber change", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact: true});
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  const wheel = page.getByRole("combobox", {name: "Wheel", exact: true}), rim = page.getByLabel("Rim design");
  await wheel.selectOption("LF");
  await expect(rim).toHaveValue("");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const view = page.getByTestId("garage-view");
  // Exclude the Compare stock button and changing title over the canvas.
  const box = (await view.boundingBox())!;
  const face = () => page.screenshot({clip: {x: box.x+box.width/2-120, y: box.y+box.height/2-120, width:240, height:240}});
  await settledView(view);
  const original = await face();
  await rim.selectOption("car_a");
  await expect(page.getByText(/Cannot fit these rims/)).toBeVisible();
  await expect(action("Export to AC")).toBeDisabled();
  await rim.selectOption("");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const fitting = page.waitForResponse("**/bmw_m3_e30/rims?*");
  await rim.selectOption("car_b");
  expect((await fitting).ok()).toBe(true);
  await expect(action("Export to AC")).toBeEnabled();
  await expect.poll(async () => (await face()).equals(original)).toBe(false);
  await action("Compare stock").click();
  await expect.poll(async () => (await face()).equals(original)).toBe(true);
  await action("Show build").click();
  await wheel.selectOption("RF");
  await expect(rim).toHaveValue("");
  await wheel.selectOption("all");
  await rim.selectOption("car_b");
  await wheel.selectOption("LR");
  await rim.selectOption("");
  await action("Rubber").click();
  await expect(rim).toHaveCount(0);
  await page.reload();
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await wheel.selectOption("LF");
  await expect(rim).toHaveValue("car_b");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const paint = (await request).postDataJSON().paint;
  expect(paint.rims).toEqual({LF:"car_b", RF:"car_b", RR:"car_b"});
  expect(paint.layers).toEqual([]);
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("fitted rim islands keep separate paint and accept a custom centre cap", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact:true});
  const wheel = page.getByRole("combobox", {name:"Wheel", exact:true});
  const view = page.getByTestId("garage-view");
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await wheel.selectOption("LF");
  await Promise.all([page.waitForResponse("**/bmw_m3_e30/rims?*"), page.getByLabel("Rim design").selectOption("car_b")]);
  await expect(action("Export to AC")).toBeEnabled();
  await view.click();
  await expect(page.getByText(/Hub · Piece 2/)).toBeVisible({timeout:3000});
  await action("Colour #CA1325").click();
  await action("Rims").click();
  await expect(page.getByText(/Mixed colours/)).toBeVisible();
  await wheel.selectOption("RF");
  await Promise.all([page.waitForResponse("**/bmw_m3_e30/rims?*"), page.getByLabel("Rim design").selectOption("car_b")]);
  await expect(action("Export to AC")).toBeEnabled();
  await wheel.selectOption("LF");
  await view.click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  await action("Caps").click();
  await action("Decal library").click();
  await action("Brands").click();
  const preview = page.waitForResponse("**/api/garage/caps");
  await action("Test motors").click();
  expect((await preview).ok()).toBe(true);
  await page.getByLabel("Cap diameter").fill("72");
  await page.reload();
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await wheel.selectOption("LF");
  await expect(action("Export to AC")).toBeEnabled();
  await action("Caps").click();
  await expect(page.getByLabel("Cap diameter")).toHaveValue("72");
  await action("Original cap").click();
  await action("Rims").click();
  await expect(action("Export to AC")).toBeEnabled();
  await view.click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  await action("Caps").click();
  await action("Plain cap").click();
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const paint = (await request).postDataJSON().paint;
  expect(paint.layers).toEqual([]);
  expect(paint.rimPaint.LF.layers).toMatchObject([{ids:[1], coat:{color:"#CA1325"}}]);
  expect(paint.caps.LF.color).toBe("#CA1325");
  expect(Object.keys(paint.caps)).toEqual(["LF"]);
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("the centre of an unmarked rim opens Caps, leaving the rest of the rim paintable", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact:true});
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await page.getByRole("combobox", {name:"Wheel", exact:true}).selectOption("LF");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const view = page.getByTestId("garage-view");
  await settledView(view);
  await view.click();
  await expect(action("Caps")).toHaveAttribute("aria-pressed", "true", {timeout:3000});
  await expect(action("Rims")).toHaveAttribute("aria-pressed", "true");
  await action("Plain cap").click();
  await expect(action("Export to AC")).toBeEnabled();
  const box = (await view.boundingBox())!;
  await view.click({position:{x:box.width/2+box.height*.14, y:box.height/2}});
  await expect(action("Rim paint")).toHaveAttribute("aria-pressed","true");
  await view.click();
  await expect(action("Caps")).toHaveAttribute("aria-pressed","true");
  await action("Original cap").click();
  await expect(action("Reset paint")).toHaveCount(0);
});

test("caps follow each rim or centre colour until a custom colour is chosen", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact:true});
  const wheel = page.getByRole("combobox", {name:"Wheel", exact:true});
  for (const name of ["Customize", "Wheels"]) await action(name).click();
  await wheel.selectOption("LF");
  await action("Colour #CA1325").click();
  await wheel.selectOption("all");
  await action("Caps").click();
  const preview = page.waitForRequest("**/api/garage/caps");
  await action("Plain cap").click();
  const caps = (await preview).postDataJSON().paint.caps;
  expect(caps.LF.color).toBe("#CA1325");
  expect(caps.RF.color).toBe("#C0C0C0");
  await wheel.selectOption("LF");
  await action("Cap colour").click();
  const picker = page.getByRole("dialog",{name:"Cap colour"});
  await picker.getByLabel("Hex colour").fill("#33AACC");
  await picker.getByRole("button",{name:"Done"}).click();
  await expect(action("Match rim")).toHaveAttribute("aria-pressed","false");
  await action("Rims").click();
  await action("Restore").click();
  await action("Caps").click();
  await action("Cap colour").click();
  await expect(picker.getByLabel("Hex colour")).toHaveValue("#33AACC");
  await picker.getByRole("button",{name:"Done"}).click();
  await action("Match rim").click();
  await expect(action("Export to AC")).toBeEnabled();
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  expect((await request).postDataJSON().paint.caps.LF.color).toBe("#C0C0C0");
});

test("Size edits each axle separately, keeps the rolling diameter and follows a rim swap", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name, exact:true});
  for (const name of ["Customize","Wheels","Size"]) await action(name).click({timeout:8000});
  const front = page.getByRole("group", {name:"Front axle"});
  const rear = page.getByRole("group", {name:"Rear axle"});
  await expect(front).toContainText("210/43 R15");
  await front.getByRole("slider", {name:"Rim diameter"}).press("ArrowRight");
  await expect(front).toContainText("210/37 R16");
  await expect(front).toContainText("560 mm");
  const offset = front.getByRole("slider", {name:"Offset change"});
  await offset.press("ArrowRight");
  await expect(front).toContainText("Track width 1414 mm");
  await offset.press("ArrowLeft");
  await expect(front).toContainText("Track width 1416 mm");
  await expect(rear).toContainText("260/32 R17");
  await rear.getByRole("slider", {name:"Tyre width"}).press("ArrowRight");
  await expect(rear).toContainText("265/32 R17");
  await expect(rear).toContainText("Estimated load response");
  await expect(front).not.toContainText("Estimated load response");
  await action("Rims").click();
  await page.getByLabel("Rim design").selectOption("car_b");
  await expect(action("Export to AC")).toBeEnabled();
  await page.reload();
  for (const name of ["Customize","Wheels","Size"]) await action(name).click();
  await expect(rear).toContainText("265/32 R17");
  await expect(front).toContainText("210/37 R16");
  await rear.getByRole("button",{name:"Reset"}).click();
  await expect(rear).toContainText("260/32 R17");
  await expect(rear).not.toContainText("Estimated load response");
  await action("Rims").click();
  await action("Colour #CA1325").click();
  await action("Reset paint").click();
  await expect(action("Reset paint")).toHaveCount(0);
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  await confirmPhysics(page);
  const paint = (await request).postDataJSON().paint;
  expect(paint.sizes).toEqual({F:{rim:1,width:0,diameter:0,offset:0}});
  expect(paint.rims.LF).toBe("car_b");
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("Size reports a capped estimate and follows the selected donor compound", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button", {name,exact:true});
  for (const name of ["Customize","Wheels","Size"]) await action(name).click();
  const front = page.getByRole("group",{name:"Front axle"});
  await front.getByRole("slider",{name:"Tyre width"}).press("End");
  await expect(front).toContainText("Estimated load response capped");
  await action("Rubber").click();
  await action("Tread").click();
  await page.getByLabel("Tread source").selectOption("car_b");
  await action("Size").click();
  await expect(front).toContainText("Width leaves the load response unchanged");
});

test("Reset car in Customize restores the current livery, both axles and the full kit across reload", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name,exact:true});
  await openTuning(page);
  await action("Club").click();
  await action("GT").click();
  await action("Short").click();
  await page.getByLabel("Paint & livery").selectOption("blue");
  for (const name of ["Wheels","Size"]) await action(name).click();
  for (const name of ["Front axle", "Rear axle"]) {
    await page.getByRole("group",{name}).getByRole("slider",{name:"Tyre width"}).press("ArrowRight");
  }
  await action("Rims").click();
  await page.getByLabel("Rim design").selectOption("car_b");
  await expect(action("Export to AC")).toBeEnabled();
  for (const name of ["Colour #CA1325","Save colour","Caps","Plain cap","Rubber","Sidewall","Race"]) await action(name).click();
  await action("Compare stock").click();
  await action("Reset car").click({timeout:3000});
  await expect(action("Show build")).toHaveCount(0);
  await expect(page.getByLabel("Paint & livery")).toHaveValue("blue");
  await expect(page.getByLabel("Paint & livery").getByText("Custom")).toHaveCount(0);
  await page.reload();
  await openTuning(page);
  await expect(action("Club")).toHaveAttribute("aria-pressed","false");
  await expect(action("GT")).toHaveAttribute("aria-pressed","false");
  await expect(action("Short")).toHaveAttribute("aria-pressed","false");
  await expect(page.getByLabel("Paint & livery")).toHaveValue("blue");
  await action("Wheels").click();
  await expect(page.getByLabel("Rim design")).toHaveValue("");
  await expect(page.getByRole("button",{name:/Use saved #CA1325/})).toBeVisible();
  await action("Size").click();
  await expect(page.getByRole("group",{name:"Front axle"})).toContainText("210/43 R15");
  await expect(page.getByRole("group",{name:"Rear axle"})).toContainText("260/32 R17");
  await expect(action("Compare stock")).toHaveCount(0);
});

test("a hovered tyre follows further size changes after an axle reset and a rim swap", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.route("**/bmw_m3_e30/geometry?*", route => route.fulfill({body: rimModel()}));
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name: string) => page.getByRole("button", {name,exact:true});
  for (const name of ["Customize","Wheels"]) await action(name).click();
  await page.getByRole("combobox",{name:"Wheel",exact:true}).selectOption("RF");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  const view = page.getByTestId("garage-view");
  const front = page.getByRole("group",{name:"Front axle"});
  const diameter = front.getByRole("slider",{name:"Outer diameter"});
  const resize = async () => {
    await action("Size").click();
    await diameter.press("Home");
    await action("View front wheel").click();
    await expect(action("Export to AC")).toBeEnabled();
    return settledView(view);
  };
  const small = await resize();
  await front.getByRole("button",{name:"Reset"}).click();
  await action("Rims").click();
  const original = await settledView(view);
  expect(original.equals(small)).toBe(false);
  const {width,height} = (await view.boundingBox())!;
  // The square tyre extends past its face by one sixth of the wheel diameter.
  await view.hover({position:{x:width/2+Math.min(width,height)*.27, y:height/2}});
  await expect.poll(async () => (await view.screenshot()).equals(original)).toBe(false);
  await page.mouse.move(0,0);
  const design = page.getByLabel("Rim design");
  await Promise.all([page.waitForResponse("**/bmw_m3_e30/rims?*"),design.selectOption("car_b")]);
  await expect(action("Export to AC")).toBeEnabled();
  await design.selectOption("");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy", "false");
  expect((await resize()).equals(small)).toBe(true);
});

test("Tread follows one wheel while Compound changes the AC default for the whole car", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button", {name, exact:true});
  const wheel = page.getByRole("combobox", {name:"Wheel", exact:true});
  const compound = page.getByRole("combobox", {name:"Compound", exact:true});
  for (const name of ["Customize", "Wheels", "Rubber"]) await action(name).click();
  await expect(action("Tread")).toBeVisible({timeout:2000});
  const source = page.getByLabel("Tread source");
  await wheel.selectOption("LF");
  const view = page.getByTestId("garage-view");
  // Only compare wheel pixels. The heading and comparison button change over the canvas.
  const box = (await view.boundingBox())!;
  const tyre = () => page.screenshot({clip:{x:box.x+box.width/2-210, y:box.y+box.height/2-210, width:420, height:420}});
  await settledView(view);
  const side = await tyre();
  await action("Tread").click();
  await settledView(view);
  const original = await tyre();
  expect(original.equals(side)).toBe(false);
  await expect(action("Rubber")).toHaveAttribute("aria-pressed","true");
  await expect(compound).toHaveValue("1");
  await compound.selectOption("0");
  await source.selectOption("car_b");
  await expect(compound.locator("option:checked")).toContainText("Vintage");
  await expect.poll(async () => (await tyre()).equals(original)).toBe(false);
  await action("Compare stock").click();
  await expect.poll(async () => (await tyre()).equals(original)).toBe(true);
  await action("Show build").click();
  await wheel.selectOption("RF");
  await expect(source).toHaveValue("");
  await expect(compound).toHaveValue("0");
  await action("Sidewall").click();
  await action("Race").click();
  await page.reload();
  for (const name of ["Customize", "Wheels", "Rubber", "Tread"]) await action(name).click();
  await wheel.selectOption("LF");
  await expect(source).toHaveValue("car_b");
  await expect(compound).toHaveValue("0");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  await confirmPhysics(page);
  const paint = (await request).postDataJSON().paint;
  expect(paint.treads).toEqual({LF:"car_b"});
  expect(paint.compound).toEqual({model:"car_b",index:0});
  expect(paint.sidewalls.RF.style).toBe("race");
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("a single-compound car can use another car's real tread and any of its compounds", async ({page, backend}) => {
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  await page.getByLabel("Garage car").selectOption("car_b");
  for (const name of ["Customize","Wheels","Rubber","Tread"]) await action(name).click();
  const compound = page.getByRole("combobox",{name:"Compound",exact:true});
  const source = page.getByLabel("Tread source");
  await expect(source).toBeVisible({timeout:3000});
  await expect(action("Rain")).toHaveCount(0);
  await source.selectOption("bmw_m3_e30");
  await expect(compound).toHaveValue("1");
  await compound.selectOption("0");
  await action("Colour").click();
  await action("Colour #CA1325").click();
  await page.reload();
  for (const name of ["Customize","Wheels","Rubber","Tread"]) await action(name).click();
  await expect(source).toHaveValue("bmw_m3_e30");
  await expect(compound).toHaveValue("0");
  const request = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  await confirmPhysics(page);
  const paint = (await request).postDataJSON().paint;
  expect(paint.compound).toEqual({model:"bmw_m3_e30",index:0});
  expect(paint.layers[0].coat.color).toBe("#CA1325");
});

test("Brakes fits a complete set, paints per wheel and offers experimental export", async ({page, backend}) => {
  await backend.post("/__test/garage-brakes");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Wheels"]) await action(name).click();
  await expect(action("Brakes")).toBeVisible({timeout:3000});
  await action("Brakes").click();
  const source = page.getByLabel("Brake set");
  await expect(source.locator('option[value="car_b"]')).toHaveCount(1);
  await expect(source.locator('option[value="car_a"]')).toHaveCount(0);
  await expect(page.getByText("2400 Nm")).toBeVisible();
  const loaded = page.waitForResponse("**/bmw_m3_e30/brakes?source=car_b");
  await source.click();
  await page.keyboard.press("ArrowDown");
  expect((await loaded).ok()).toBe(true);
  await expect(page.getByText("3100 Nm")).toBeVisible();
  expect((await page.getByText("3100 Nm").boundingBox())!.y).toBeLessThan((await source.boundingBox())!.y);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("garage-view")).toHaveAttribute("aria-busy","false");
  await action("Calipers").click();
  await action("Colour #CA1325").click();
  const wheel = page.getByRole("combobox",{name:"Wheel",exact:true});
  await wheel.selectOption("LR");
  await action("Discs").click();
  await action("Colour #B7BEC5").click();
  await action("Rims").click();
  await expect(page.getByLabel("Rim design")).toHaveValue("");
  await page.reload();
  for (const name of ["Customize","Wheels","Brakes"]) await action(name).click();
  await expect(source).toHaveValue("car_b");
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  await wheel.selectOption("LR");
  await action("Discs").click();
  await expect(page.getByLabel("Hex colour")).toHaveValue("#B7BEC5");
  await action("Export to AC").click();
  const dialog = page.getByRole("dialog",{name:"Export to Assetto Corsa"});
  await expect(dialog.getByRole("radio",{name:/Visuals only/})).toBeChecked();
  await expect(dialog).toContainText("brake torque");
  const request = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  const body = (await request).postDataJSON();
  expect(body.exportMode).toBe("physics");
  expect(body.paint.brakes).toEqual({source:"car_b",calipers:{LF:"#CA1325",RF:"#CA1325",LR:"#CA1325",RR:"#CA1325"},discs:{LR:"#B7BEC5"}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("Customize groups body panels and shows stock suspension without changing the build", async ({page, backend}) => {
  await backend.post("/__test/garage");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  await action("Customize").click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toBeVisible();
  await action("Suspension").click({timeout:4000});
  const tabs = page.getByRole("group",{name:"Suspension views"});
  await expect(tabs.getByRole("button")).toHaveText(["Stance","Suspension Kit","Setup"]);
  await page.getByText("Stock values",{exact:true}).click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toHaveCount(0);
  await expect(action("Suspension")).toHaveAttribute("aria-pressed","true");
  const table = page.getByRole("table", {name:"Stock suspension"});
  await expect(table.getByRole("row",{name:/Track width/})).toContainText("1416");
  await expect(table).toContainText("Strut");
  await expect(action("Export to AC")).toHaveCount(0);
  await action("Body").click();
  await expect(page.getByRole("combobox",{name:"Body panels"})).toBeVisible();
  await action("Satin").click();
  await action("Suspension").click();
  await expect(action("Export to AC")).toBeEnabled();
  await action("Body").click();
  await expect(action("Satin")).toHaveAttribute("aria-pressed","true");
});

test("Stance changes the preview per axle, survives reload and exports only on request",async ({page,backend})=>{
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Suspension","Side"]) await action(name).click();
  const front = page.getByRole("group",{name:"Front axle"});
  const rear = page.getByRole("group",{name:"Rear axle"});
  const height = front.getByRole("slider",{name:"Ride height"});
  await expect(height).toBeVisible({timeout:3000});
  const view = page.getByTestId("garage-view");
  await expect(view).toHaveAttribute("aria-busy","false");
  await settledView(view);
  const box = (await view.boundingBox())!;
  // Exclude the changing Compare stock / Show build button above the 3D car.
  const car = () => page.screenshot({clip:{x:box.x+10,y:box.y+145,width:box.width-20,height:box.height-230}});
  const original = await car();
  await height.fill("-30");
  await expect.poll(async () => (await car()).equals(original)).toBe(false);
  await action("Compare stock").click();
  await expect(height).toBeDisabled();
  await expect.poll(async () => (await car()).equals(original)).toBe(true);
  await action("Show build").click();
  await front.getByRole("slider",{name:"Camber"}).fill("-1.5");
  await front.getByRole("slider",{name:"Toe"}).fill("0.25");
  await rear.getByRole("slider",{name:"Ride height"}).fill("12");
  await rear.getByRole("button",{name:"Reset"}).click();
  await expect(height).toHaveValue("-30");
  await page.reload();
  for (const name of ["Customize","Suspension"]) await action(name).click();
  await expect(height).toHaveValue("-30");
  await action("Export to AC").click();
  await expect(page.getByRole("radio",{name:/Visuals only/})).toBeChecked();
  const req = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  expect((await req).postDataJSON().stance).toEqual({F:{height:-30,camber:-1.5,toe:.25}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
  await page.getByRole("tab",{name:"Original"}).click();
  await action("Customize").click();
  await action("Reset car").click();
  await action("Suspension").click();
  await expect(height).toHaveValue("0");
  await expect(action("Export to AC")).toHaveCount(0);
});

test("Springs adapt donor steps per axle, restore drafts and apply only with physics",async ({page,backend})=>{
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Suspension","Setup"]) await action(name).click({timeout:4000});
  const front = page.getByRole("group",{name:"Front axle"});
  const rear = page.getByRole("group",{name:"Rear axle"});
  const source = front.getByRole("combobox",{name:"Spring source"});
  await expect(front.getByRole("button",{name:"Springs"})).toHaveAttribute("aria-expanded","false");
  await expect(source).toBeHidden();
  await expect(front.getByRole("button",{name:"Springs"})).toContainText("23 N/mm",{timeout:2000});
  await expect(front.getByRole("button",{name:"Dampers"})).toContainText("2000 / 2500 N·s/m");
  await front.getByRole("button",{name:"Springs"}).click();
  await expect(front).toContainText("23 N/mm");
  await source.click();
  await page.keyboard.press("ArrowDown");
  await expect(front).toContainText("Progressive");
  expect((await front.getByText("Wheel rate",{exact:true}).boundingBox())!.y).toBeLessThan((await source.boundingBox())!.y);
  await page.keyboard.press("Enter");
  await expect(front).toContainText("Progressive");
  const rate = front.getByRole("slider",{name:"Wheel rate"});
  await expect(rate).toHaveAttribute("max","3");
  await rate.fill("3");
  await rear.getByRole("button",{name:"Springs"}).click();
  await rear.getByRole("combobox",{name:"Spring source"}).selectOption("car_b");
  await expect(rear).toContainText("Fixed");
  await expect(rear.getByRole("slider")).toHaveCount(0);
  await rear.getByRole("button",{name:"Reset"}).click();
  await page.reload();
  for (const name of ["Customize","Suspension","Setup"]) await action(name).click();
  await expect(rate).toHaveValue("3");
  await expect(source).toBeHidden();
  await expect(front).toContainText("Stock 23 N/mm");
  await front.getByRole("button",{name:"Springs"}).click();
  await action("Compare stock").click();
  await expect(source).toHaveValue("");
  await action("Show build").click();
  await action("Export to AC").click();
  await expect(page.getByRole("dialog")).toContainText("spring rates");
  const req = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  expect((await req).postDataJSON().springs).toEqual({F:{source:"car_b",step:3}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
  await page.getByRole("tab",{name:"Original"}).click();
  await action("Customize").click();
  await action("Reset car").click();
  await expect(action("Export to AC")).toHaveCount(0);
});

test("Damper and anti-roll bar choices are independent and require a physics export",async ({page,backend})=>{
  await backend.post("/__test/garage-rims");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Suspension","Setup"]) await action(name).click({timeout:4000});
  const front = page.getByRole("group",{name:"Front axle"});
  const rear = page.getByRole("group",{name:"Rear axle"});
  await front.getByRole("button",{name:"Dampers"}).click();
  const source = front.getByRole("combobox",{name:"Damper source"});
  await source.click();
  await page.keyboard.press("ArrowDown");
  await expect(front.getByRole("slider",{name:"Bump",exact:true})).toBeVisible();
  const menu = (await page.getByRole("listbox",{name:"Available cars"}).boundingBox())!;
  const field = (await source.boundingBox())!;
  expect(menu.y >= field.y+field.height || menu.x+menu.width <= field.x).toBe(true);
  await page.keyboard.press("Enter");
  await front.getByRole("slider",{name:"Bump",exact:true}).fill("3");
  await front.getByRole("slider",{name:"Rebound",exact:true}).fill("1");
  await expect(front).toContainText("Fast bump");
  await rear.getByRole("button",{name:"Anti-roll bars"}).click();
  await rear.getByRole("combobox",{name:"Bar source"}).selectOption("car_b");
  await rear.getByRole("slider",{name:"Bar rate"}).fill("0");
  await expect(rear).toContainText("Off");
  await page.reload();
  for (const name of ["Customize","Suspension","Setup"]) await action(name).click();
  await expect(front.getByRole("slider",{name:"Bump",exact:true})).toHaveValue("3");
  await expect(rear.getByRole("slider",{name:"Bar rate"})).toHaveValue("0");
  await front.getByRole("button",{name:"Dampers"}).click();
  await action("Compare stock").click();
  await expect(front.getByRole("combobox",{name:"Damper source"})).toHaveValue("");
  await action("Show build").click();
  await action("Export to AC").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("dampers");
  await expect(dialog).toContainText("anti-roll bars");
  await expect(dialog.getByRole("button",{name:"Export",exact:true})).toBeDisabled();
  const req = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  const data = (await req).postDataJSON();
  expect(data.dampers).toEqual({F:{source:"car_b",steps:{DAMP_BUMP:3,DAMP_REBOUND:1}}});
  expect(data.bars).toEqual({R:{source:"car_b",step:0}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
  await page.getByRole("tab",{name:"Original"}).click();
  await action("Customize").click();
  await action("Reset car").click();
  await expect(action("Export to AC")).toHaveCount(0);
});

test("Suspension kit fits matching hardware, then allows travel and heave changes",async ({page,backend})=>{
  await backend.post("/__test/garage-suspension");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Suspension","Suspension Kit"]) await action(name).click({timeout:4000});
  await page.getByRole("combobox",{name:"Suspension kit",exact:true}).selectOption("car_b");
  await action("Setup").click();
  const front=page.getByRole("group",{name:"Front axle"});
  await expect(front.getByRole("slider",{name:"Central spring"})).toBeVisible();
  await expect(front.getByRole("slider",{name:"Packer range"})).toBeVisible();
  await expect(front.getByRole("combobox",{name:"Travel source"})).toBeHidden();
  await front.getByRole("button",{name:"Travel"}).click();
  await expect(front.getByLabel("Travel source")).toHaveValue("car_b");
  await front.getByRole("slider",{name:"Packer range"}).fill("0");
  await front.getByRole("slider",{name:"Central spring"}).fill("3");
  await front.getByRole("button",{name:"Springs"}).click();
  await expect(front.getByLabel("Spring source")).toHaveValue("car_b");
  await page.reload();
  for (const name of ["Customize","Suspension","Setup"]) await action(name).click();
  await expect(front.getByRole("slider",{name:"Packer range"})).toHaveValue("0");
  await action("Export to AC").click();
  const req = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  const data = (await req).postDataJSON();
  for (const k of ["springs","dampers","bars","travel"]) expect(data[k].R.source).toBe("car_b");
  expect(data.travel.F.steps).toEqual({PACKER_RANGE:0});
  expect(data.heave).toEqual({F:{source:"car_b",steps:{SPRING_RATE:3}}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("Paint suspension parts by axle without recolouring the body",async ({page,backend})=>{
  await backend.post("/__test/garage-suspension");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const action = (name:string) => page.getByRole("button",{name,exact:true});
  for (const name of ["Customize","Suspension","Colour"]) await action(name).click({timeout:4000});
  await expect(page.getByRole("group",{name:"Suspension views"}).getByRole("button"))
    .toHaveText(["Stance","Suspension Kit","Setup","Colour"]);
  await page.getByRole("combobox",{name:"Suspension part",exact:true}).selectOption("Springs");
  await page.getByRole("combobox",{name:"Suspension axle",exact:true}).selectOption("F");
  await expect(page.getByLabel("Isolate selection")).toBeChecked();
  const view = page.getByTestId("garage-view");
  const stock = await settledView(view);
  await action("Colour #CA1325").click();
  await expect.poll(async () => (await view.screenshot()).equals(stock)).toBe(false);
  await page.getByRole("combobox",{name:"Suspension axle",exact:true}).selectOption("R");
  await expect(page.getByLabel("Hex colour")).not.toHaveValue("#CA1325");
  await page.reload();
  for (const name of ["Customize","Suspension","Colour"]) await action(name).click();
  await page.getByRole("combobox",{name:"Suspension part",exact:true}).selectOption("Springs");
  await page.getByRole("combobox",{name:"Suspension axle",exact:true}).selectOption("F");
  await expect(page.getByLabel("Hex colour")).toHaveValue("#CA1325");
  await action("Body").click();
  await action("Satin").click();
  await action("Suspension").click();
  await action("Colour").click();
  const req = page.waitForRequest("**/api/garage/export");
  await action("Export to AC").click();
  const data = (await req).postDataJSON();
  expect(data.paint.layers.find((l:{coat:{color:string}})=>l.coat.color==="#CA1325").ids).toHaveLength(1);
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
});

test("Engine compares stock and donor curves, tunes the draft and exports only with physics",async ({page,backend})=>{
  await backend.post("/__test/garage-engine");
  await page.goto("/");
  await page.getByTestId("nav-garage").click();
  const button = (name:string)=>page.getByRole("button",{name,exact:true});
  const slider = (name:string)=>page.getByRole("slider",{name,exact:true});
  for (const name of ["Customize","Engine"]) await button(name).click({timeout:5000});
  const source = page.getByRole("combobox",{name:"Engine source"});
  const graph = page.getByRole("img",{name:"Engine curves"});
  await expect(graph).toBeVisible();
  await expect(page.getByText("150 Nm",{exact:true}).first()).toBeVisible();
  await button("Factory").click();
  await expect(page.getByText("300 Nm",{exact:true}).first()).toBeVisible();
  await button("Physics").click();
  await source.click();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByText("200 Nm",{exact:true}).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button("Export to AC")).toHaveCount(0);
  await source.selectOption("car_b");
  await expect(page.getByRole("alert")).toContainText("180 Nm",{timeout:3000});
  await page.getByRole("checkbox",{name:/Use donor clutch/}).check();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await slider("Torque scale").fill("110");
  await slider("Rev limiter").fill("5800");
  await slider("Wastegate").fill("125");
  await page.getByText("Edit torque points",{exact:true}).click();
  await page.getByRole("combobox",{name:"Curve point"}).selectOption("5000");
  await slider("Point torque").fill("120");
  await expect(page.getByText("240 Nm",{exact:true}).first()).toBeVisible();
  await page.reload();
  for (const name of ["Customize","Engine"]) await button(name).click();
  await expect(source).toHaveValue("car_b");
  await expect(slider("Torque scale")).toHaveValue("110");
  await button("Compare stock").click();
  await expect(source).toHaveValue("");
  await expect(slider("Wastegate")).toHaveCount(0);
  await button("Show build").click();
  await expect(slider("Wastegate")).toHaveValue("125");
  await button("Export to AC").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("engine");
  await expect(dialog.getByRole("button",{name:"Export",exact:true})).toBeDisabled();
  const req = page.waitForRequest("**/api/garage/export");
  await confirmPhysics(page);
  expect((await req).postDataJSON().engine).toEqual({source:"car_b",clutch:true,torque:110,limiter:5800,boost:125,points:{"5000":120}});
  await expect(page.getByLabel("Garage car")).toHaveValue(/^m2l_e30_/);
  await page.getByRole("tab",{name:"Original"}).click();
  await button("Customize").click();
  await button("Reset car").click();
  await button("Engine").click();
  await expect(source).toHaveValue("");
  await expect(button("Export to AC")).toHaveCount(0);
});
