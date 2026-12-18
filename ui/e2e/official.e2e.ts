// My tracks → Official: the site's catalog, Install, Update, Play and Delete; never edited or rebuilt.
import {button, card, expect, startDriving, test} from "./fixtures";
import type {Page} from "@playwright/test";

async function openOfficial(page: Page) {
  await page.goto("/");
  await page.getByTestId("nav-my-tracks").click();
  await button(page, "Map2Lap").click();
}

const list = (page: Page) => page.locator("#pane-mine button");
const actions = (page: Page) => page.locator("#actions");

test("an official track installs from the list and then plays, without build or Editor controls", async ({page, backend}) => {
  await openOfficial(page);
  await expect(list(page)).toHaveText([/Delta Official.*Not installed/]);
  await expect(card(page)).toContainText("A short climb for the tests.");
  await expect(card(page)).toContainText("Not installed");
  await expect(actions(page).getByRole("button", {name: /▶ Play/})).toHaveCount(0);
  await actions(page).getByRole("button", {name: /^Install/}).click();
  await expect(list(page)).toHaveText([/Delta Official.*v1/]);
  await expect(card(page)).toContainText("Map2Lap");
  for (const name of ["Edit", "Rebuild", "Build as copy"]) await expect(actions(page).getByRole("button", {name, exact: true})).toHaveCount(0);
  await expect(page.getByTestId("build-options")).toHaveCount(0);
  await expect(card(page).getByRole("textbox", {name: "Track code"})).toHaveCount(0);
  await actions(page).getByRole("button", {name: "▶ Play"}).click();
  await startDriving(page);
  await expect.poll(backend.calls).toContainEqual(["play", "m2l_delta"]);

  await button(page, "Built").click();
  await expect(list(page).filter({hasText: "Delta Official"})).toHaveCount(0);
  await page.getByTestId("nav-editor").click();
  await expect(page.locator("#edit-track option", {hasText: "Delta Official"})).toHaveCount(0);
  await page.locator("#editor").getByRole("button", {name: "Map2Lap", exact: true}).click();
  await page.locator("#edit-track").selectOption("m2l_delta");
  await expect(page.locator("#edit-status")).toContainText("parts loaded");
  await expect(page.locator("#edit-save")).toHaveCount(0);
  expect((await page.request.get("/api/editor/m2l_delta/edits")).ok()).toBe(false);
});

test("a newer version shows as an update and replaces the installed one", async ({page, backend}) => {
  expect((await page.request.post("/api/official/install", {data: {id: "delta"}})).ok()).toBe(true);
  await expect.poll(async () => (await (await page.request.get("/api/official/progress")).json()).state).toBe("done");
  await backend.post("/__test/official", {version: 2});
  await openOfficial(page);
  await expect(list(page)).toHaveText([/Delta Official.*Update to v2/]);
  await expect(card(page)).toContainText("Update available");
  await actions(page).getByRole("button", {name: /^Update/}).click();
  await expect(list(page)).toHaveText([/Delta Official.*v2/]);
  await expect(card(page)).not.toContainText("Update available");
});

test("an installed official track is deleted like any other", async ({page}) => {
  expect((await page.request.post("/api/official/install", {data: {id: "delta"}})).ok()).toBe(true);
  await expect.poll(async () => (await (await page.request.get("/api/official/progress")).json()).state).toBe("done");
  await openOfficial(page);
  await actions(page).getByRole("button", {name: "Delete track"}).click();
  await expect(list(page)).toHaveText([/Delta Official.*Not installed/]);
});

test("offline the last list read is shown with a note", async ({page, backend}) => {
  await openOfficial(page);
  await expect(list(page)).toHaveCount(1);
  await backend.post("/__test/official", {offline: true});
  await page.reload();
  await expect(list(page)).toHaveText([/Delta Official/]);
  await expect(page.getByTestId("official-note")).toContainText("could not be reached");
});

test("Install waits until Assetto Corsa is closed", async ({page, backend}) => {
  await backend.post("/__test/ac-running", {running: true});
  await openOfficial(page);
  await actions(page).getByRole("button", {name: /^Install/}).click();
  await expect(card(page)).toContainText("Close Assetto Corsa first");
  await expect(list(page)).toHaveText([/Not installed/]);
});
