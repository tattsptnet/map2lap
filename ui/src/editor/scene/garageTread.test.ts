import {expect, test} from "bun:test";
import * as THREE from "three";
import {treadGeometry} from "./garageTread";

test("the selected tread wraps the bottom seam locally without altering sidewall faces", () => {
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position",new THREE.Float32BufferAttribute([1,0,0, .9,-.3,-.01, 1.1,-.3,-.01, 1.1,-.3,.01],3));
  shape.setAttribute("normal",shape.attributes.position.clone());
  shape.setIndex([0,1,2, 1,2,3]);
  const band = treadGeometry(shape,[1,0,0],{runs:[3,3],width:.2,start:.9,turns:10});
  const uv = band.attributes.uv;
  expect(uv.count).toBe(3);
  expect(uv.getX(0)).toBeCloseTo(0);
  expect(uv.getX(1)).toBeCloseTo(1);
  expect(Math.abs(uv.getY(2)-uv.getY(1))).toBeLessThan(.2);
  expect(shape.index!.count).toBe(6);
});
