import {expect, test} from "bun:test";
import * as THREE from "three";
import {PartLayout, partSize, assemblySpread, type Inspection} from "./garageLayout";

function sample() {
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute([
    -1, 0, 0, 1, 0, 0, 0, 1, 0, -1, 2, 0, 1, 2, 0, 0, 3, 0, -1, 4, 0, 1, 4, 0, 0, 5, 0,
  ], 3));
  shape.setIndex([0, 1, 2, 3, 4, 5, 6, 7, 8]);
  const source = new THREE.Mesh(shape, new THREE.MeshStandardMaterial());
  const layout = new PartLayout();
  layout.add(source, [[3, "body", "other"], [3, "rear_wing", "shape"], [3, "body", "other"]], 7);
  const initial: Inspection = {spread: 0, hidden: new Set(), solo: false, edits: {}};
  return {source, layout, initial};
}

test("the inspector measures only its original pieces, without including the exploded offsets", () => {
  const {layout, initial} = sample();
  const [, blade] = layout.profile;
  expect(blade.material).toBe(7);
  expect(partSize([blade])).toEqual([2000, 1000, 0]);
  expect(partSize(layout.profile)).toEqual([2000, 5000, 0]);
  layout.apply({...initial, spread: 1, hidden: new Set([0])});
  expect(partSize(layout.profile.slice(1))).toEqual([2000, 3000, 0]);
  expect(partSize([blade])).toEqual([2000, 1000, 0]);
  expect(partSize([])).toBeUndefined();
  layout.dispose();
});

test("the car, including its outboard wheels, fits beside the inspector and below the title", () => {
  const {layout, initial} = sample();
  const camera = new THREE.PerspectiveCamera(33, 1, .035, 45);
  const offset = new THREE.Vector3(0, .35, 0);
  camera.position.set(6, 6, -6);
  camera.lookAt(0, 2.4, 0);
  const state: Inspection = {...initial, spread: 1, edits: {0: "tyres", 2: "splitter"}};
  layout.apply(state);
  for (const [width, height] of [[485, 880], [1010, 590]]) {
    layout.frame(camera, offset, width, height, state);
    for (const mesh of layout.group.children as THREE.Mesh[]) {
      const {attributes: {position}, index} = mesh.geometry;
      for (const id of index!.array) {
        const point = new THREE.Vector3().fromBufferAttribute(position, id).add(mesh.position).add(offset).project(camera);
        expect(Math.abs(point.x)).toBeLessThan(.95);
        expect((1-point.y)*height/2).toBeGreaterThan(85);
        expect((1+point.y)*height/2).toBeGreaterThan(45);
      }
    }
  }
  layout.dispose();
});

test("a single material can contain separate pieces and repeated parts, ray hits keep their IDs", () => {
  const {source, layout, initial} = sample();
  layout.apply(initial);
  layout.group.updateMatrixWorld(true);
  for (let i=0; i<3; i++) {
    const ray = new THREE.Raycaster(new THREE.Vector3(0, .35 + 2*i, 1), new THREE.Vector3(0, 0, -1));
    expect(layout.pick(ray)).toBe(i);
  }
  layout.apply({...initial, spread: 1, selected: "rear_wing", solo: true});
  const wing = layout.group.children.filter(child => child.visible);
  expect(wing).toHaveLength(1);
  expect(wing[0].position.z).toBeGreaterThan(0);
  expect(source.position.length()).toBe(0);
  expect(source.geometry.index!.count).toBe(9);
  layout.dispose();
});

test("reassignment and visibility select just the intended triangles", () => {
  const {layout, initial} = sample();
  const indices = () => layout.group.children.filter(c => c.visible)
    .flatMap(c => Array.from((c as THREE.Mesh).geometry.index!.array)).sort();
  layout.apply({...initial, hidden: new Set([1])});
  expect(indices()).toEqual([0, 1, 2, 6, 7, 8]);
  layout.apply({...initial, edits: {2: "rear_wing"}, selected: "body", solo: true});
  expect(indices()).toEqual([0, 1, 2]);
  layout.apply({...initial, picked: 2, selected: "body", solo: true});
  expect(indices()).toEqual([6, 7, 8]);
  layout.apply({...initial, hidden: new Set([0])});
  expect(indices()).toEqual([3, 4, 5, 6, 7, 8]);
  layout.apply(initial);
  expect(indices()).toEqual([0,1,2,3,4,5,6,7,8]);
  layout.dispose();
});

test("rebuilding Parts slices keeps the live car's shared vertex buffers out of disposal", () => {
  const {source, layout, initial} = sample();
  layout.apply(initial);
  const slice = layout.group.children[0] as THREE.Mesh;
  const position = source.geometry.attributes.position;
  expect(slice.geometry.attributes.position).toBe(position);
  let released: string[] | undefined;
  slice.geometry.addEventListener("dispose", () => { released = Object.keys(slice.geometry.attributes); });
  layout.apply({...initial, hidden:new Set([0])});
  expect(released).toEqual([]);
  expect(source.geometry.attributes.position).toBe(position);
  layout.dispose();
});

test("showroom parts ease between the current gap and the requested gap in either direction", () => {
  expect(assemblySpread(0, .8, 0)).toBe(0);
  expect(assemblySpread(0, .8, .25)).toBeLessThan(.2);
  const mid = assemblySpread(0, .8, .5);
  expect(mid).toBeCloseTo(.4);
  expect(assemblySpread(mid, 0, 0)).toBe(mid);
  expect(assemblySpread(mid, 0, .5)).toBeCloseTo(.2);
  expect(assemblySpread(mid, 0, 1)).toBe(0);
  expect(assemblySpread(0, .8, 1.5)).toBe(.8);
});
