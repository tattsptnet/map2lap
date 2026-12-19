import {expect, test} from "bun:test";
import * as THREE from "three";
import {StancePreview, readStance} from "./garageStance";
import {WheelSizing, clearance, measureWheels, originalSize} from "./garageSize";
import type {Wheel} from "./raceCarAssets";

const edit = {height:-30, camber:-3, toe:1};
const left:Wheel = {corner:"LF",pivot:[-.7,.3,-1],radius:.3};

test("stance moves rims, lettering, caps and uprights together while the wheel still spins", () => {
  const view = new StancePreview(), group = new THREE.Group(), caps = new THREE.Group();
  const rim = new THREE.Mesh(), brake = new THREE.Mesh(), cap = new THREE.Mesh(), right = new THREE.Mesh();
  const rear = new THREE.Mesh();
  group.add(rim,brake,right,rear);
  cap.name = "LF";
  cap.position.fromArray(left.pivot);
  cap.rotation.y = -Math.PI/2;
  caps.add(cap);
  rim.pivot = new THREE.Vector3(...left.pivot);
  view.mount(rim,left);
  view.mount(brake,left);
  view.mount(right,{corner:"RF",pivot:[.7,.3,-1]});
  const print = new THREE.Mesh();
  print.pivot = rim.pivot;
  group.add(print);
  view.set({F:edit});
  view.apply(caps,[group]);
  const top = new THREE.Vector3(-.7,.6,-1);
  expect(rim.localToWorld(top.clone()).x).toBeGreaterThan(-.7);
  expect(right.localToWorld(new THREE.Vector3(.7,.6,-1)).x).toBeLessThan(.7);
  expect(rim.localToWorld(new THREE.Vector3(-.7,.3,-1.3)).x).toBeLessThan(-.7);
  const pivot = () => rim.localToWorld(new THREE.Vector3(...left.pivot));
  expect(pivot().y).toBeCloseTo(.33,6);
  expect(cap.getWorldPosition(new THREE.Vector3()).distanceTo(pivot())).toBeCloseTo(0);
  expect(brake.matrix.equals(rim.matrix)).toBe(true);
  expect(print.matrix.equals(rim.matrix)).toBe(true);
  expect(rear.matrix.equals(new THREE.Matrix4())).toBe(true);
  rim.rotation.x = Math.PI;
  view.apply(caps,[group]);
  expect(pivot().y).toBeCloseTo(.33,6);
  expect(rim.localToWorld(top.clone()).y).toBeLessThan(.33);
  expect(brake.localToWorld(top.clone()).y).toBeGreaterThan(.33);
  view.set({});
  view.apply(caps,[group]);
  expect(pivot().y).toBeCloseTo(.30,6);
  expect(brake.matrix.equals(new THREE.Matrix4())).toBe(true);
});

test("stock and lowered tyre clearance use the same arch samples with the actual wheel dimensions", () => {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute([-.7,.62,-1],3));
  const size = {diameter:600,width:210,rim:16,lip:.21,radius:.3,span:.21,centre:-.7};
  measureWheels([{geometry},{geometry,wheel:{...left,size}}]);
  expect(clearance(size,originalSize)).toBeCloseTo(20);
  expect(clearance(size,originalSize,{...edit,camber:0,toe:0})).toBeCloseTo(-10);
  expect(clearance(size,{...originalSize,diameter:10},{...edit,camber:0,toe:0})).toBeCloseTo(-15);
});

test("stance drafts reject unsupported keys and out-of-range values", () => {
  expect(readStance(JSON.stringify({F:edit}))).toEqual({F:edit});
  for (const raw of ["null","oops",'{"LF":{}}',JSON.stringify({R:{...edit,camber:25}})]) expect(readStance(raw)).toEqual({});
});

test("fitted and re-opened axles rest on the tyre shoulders even with different ride heights",()=>{
  const sizing = new WheelSizing();
  const car = new THREE.Group();
  for (const [hub,y] of [[left,.03],[{...left,corner:"LR",pivot:[-.7,.3,1]},0]] as const) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position",new THREE.Float32BufferAttribute([-.8,y,hub.pivot[2],-.6,y,hub.pivot[2]],3));
    sizing.add(geometry,hub as Wheel,true);
  }
  sizing.ground(car,0,{},true);
  expect(car.localToWorld(new THREE.Vector3(-.7,.03,-1)).y).toBeCloseTo(0,5);
  expect(car.localToWorld(new THREE.Vector3(-.7,0,1)).y).toBeCloseTo(0,5);
  sizing.ground(car,0,{F:edit});
  const p = new THREE.Vector3(-.6,.03,-1).sub(new THREE.Vector3(...left.pivot))
    .applyAxisAngle(new THREE.Vector3(0,0,1),-3*Math.PI/180).add(new THREE.Vector3(-.7,.33,-1));
  expect(car.localToWorld(p).y).toBeCloseTo(0,4);
});
