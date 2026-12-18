import {expect, test} from "bun:test";
import {asHex, asHsv, changeCoats, fromHsv, inRange, layersOf, paintValues, presets, savedCoats, type Finish} from "./garagePaint";

const blue: Finish = {...presets.metallic, color: "#3760BF"};
const white: Finish = {...presets.satin, color: "#FFFFFF"};

test("precision colours survive HSV and RGB editing, including black, white and primaries", () => {
  for (const hex of ["#000000", "#FFFFFF", "#2B0037", "#0064F2", "#42AB3C", "#FE08D3", "#FFEB01", "#0000FF"]) {
    expect(fromHsv(...asHsv(hex))).toBe(hex);
  }
  expect(asHex([256, -8, 217])).toBe("#FF00D9");
  expect(inRange(51, 0, 100)).toBe(51);
});

test("saved colours include the finish and only known controls survive", () => {
  expect(savedCoats("not json")).toEqual([]);
  expect(savedCoats(JSON.stringify([blue, {...white, metal: -1}, null, {color: "red"}, white]))).toEqual([blue, white]);
  expect(paintValues(presets.matte).roughness).toBeGreaterThan(paintValues(presets.gloss).roughness);
});

test("group coats form nonoverlapping layers in the order of the car's paint regions", () => {
  expect(layersOf({0: blue, 6: white, 8: {...blue}})).toEqual([{coat: blue, ids: [0, 8]}, {coat: white, ids: [6]}]);
});

test("a finish change keeps different panel colours and leaves the other surfaces alone", () => {
  const source = {1: blue, 3: white};
  const updated = changeCoats(source, [0, 1], () => white, presets.matte);
  expect(updated[1]).toEqual({...blue, ...presets.matte});
  expect(updated[0]).toEqual({...white, ...presets.matte});
  expect(updated[3]).toEqual(white);
  expect(changeCoats(updated, [0, 1], () => white)).toEqual({3: white});
  expect(source[1]).toEqual(blue);
});
