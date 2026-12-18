import {expect, test} from "bun:test";
import * as THREE from "three";
import {seeThrough} from "./collision";

test("a wall of its own is drawn see-through on a copy, its source material untouched", () => {
  const source = new THREE.MeshStandardMaterial({color: 0x808080});
  const wall = seeThrough(source) as THREE.MeshStandardMaterial;
  expect(wall).not.toBe(source);
  expect([wall.transparent, wall.opacity, wall.depthWrite]).toEqual([true, 0.35, false]);
  expect([source.transparent, source.opacity, source.depthWrite]).toEqual([false, 1, true]);
});
