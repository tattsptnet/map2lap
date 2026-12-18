import {expect, test} from "bun:test";
import {planetAxes, skyDay} from "./songSky";

test("a song's sky is dark at 21:00, in between at 19:00 and day at noon", () => {
  expect(skyDay(21)).toBe(0);
  expect(skyDay(19)).toBeCloseTo(.5);
  expect(skyDay(12)).toBe(1);
  expect(skyDay(3)).toBe(0);
});

test("a planet's axes stand on its pole, also on one that points straight up", () => {
  for (const pole of [[0, 1, 0], [.6, .8, 0], [0, -1, 0]] as [number, number, number][]) {
    const {east, north} = planetAxes({pole, spin: 1.2});
    const dot = (v: {x: number; y: number; z: number}) => v.x * pole[0] + v.y * pole[1] + v.z * pole[2];
    expect(dot(east)).toBeCloseTo(0); expect(dot(north)).toBeCloseTo(0);
    expect(east.dot(north)).toBeCloseTo(0);
    expect(east.length()).toBeCloseTo(1); expect(north.length()).toBeCloseTo(1);
  }
});
