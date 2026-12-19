import {expect, test} from "bun:test";
import * as THREE from "three";
import {GarageHover} from "./garageHover";
import {Spray} from "./garageSpray";

test("wheel groups use the model hub and the painted triangles, even inside one piece", () => {
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute([
    1, 0, 0, 1, .5, 0, 1, 0, .5,
    1, .25, .25, 1, .26, .25, 1, .25, .26,
    1, .45, .25, 1, .46, .25, 1, .45, .26,
  ], 3));
  shape.setIndex([0,1,2, 3,4,5, 6,7,8]);
  const source = new THREE.Mesh(shape, new THREE.MeshStandardMaterial());
  const spray = new Spray();
  spray.add(source, 0, 0, [[0,"rims",[0,3]], [0,"rims",[3,3]], [1,"rims",[6,3]]],
    {corner:"RR", pivot:[1,.25,.25], radius:.32});
  spray.add(source, 0, 2, [[0,"rims",[0,3,6,3]]]);
  expect(spray.regions.map(r => [r.corner, r.area])).toEqual([
    ["RR","main"], ["RR","hub"], ["RR","outer"], [undefined,undefined],
  ]);
  expect(spray.bounds([1]).min.toArray()).toEqual([1,.25,.25]);
  expect(spray.bounds([1,2]).max.y).toBeCloseTo(.46);
  expect(spray.bounds([1]).max.y).toBeCloseTo(.26);
  const tyre = spray.focus([2], new THREE.Vector3(2,0,0));
  expect(tyre.box.getCenter(new THREE.Vector3()).toArray()).toEqual([1,.25,.25]);
  expect(tyre.box.getSize(new THREE.Vector3()).y).toBeCloseTo(.64);
  expect(tyre.box).toEqual(spray.focus([0,1,2], new THREE.Vector3()).box);
  spray.dispose();
});

test("the hover tint uses only the requested paint triangles and leaves the original indices intact", () => {
  const shape = new THREE.BoxGeometry();
  const mesh = new THREE.Mesh(shape, new THREE.MeshStandardMaterial());
  const spray = new Spray(), hover = new GarageHover();
  spray.add(mesh, 0, 0, [[0, "rims", [0,3,9,3]], [1, "rims", [3,6]]]);
  const original = shape.index!.array.slice();
  spray.preview([0], hover);
  const overlay = hover.group.children[0] as THREE.Mesh;
  expect(overlay.geometry.drawRange.count).toBe(6);
  expect([...overlay.geometry.index!.array.slice(0,6)]).toEqual([...original.slice(0,3), ...original.slice(9,12)]);
  hover.clear();
  expect(hover.group.children).toHaveLength(0);
  spray.preview([0,1], hover);
  expect(hover.group.children).toEqual([overlay]);
  expect(overlay.geometry.drawRange.count).toBe(12);
  expect(shape.index!.array).toEqual(original);
  hover.dispose();
  spray.dispose();
});

test("clearing hover during a rim swap releases only the overlay index, leaving the live rubber buffer attached", () => {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
  const hover = new GarageHover();
  hover.add(mesh, mesh.geometry.index!.array);
  const overlay = hover.group.children[0] as THREE.Mesh;
  const source = mesh.geometry.attributes.position;
  expect(overlay.geometry.attributes.position).toBe(source);
  const released: THREE.BufferGeometry[] = [];
  overlay.geometry.addEventListener("dispose", () => released.push(overlay.geometry));
  hover.clear();
  hover.reset();
  expect(released).toHaveLength(1);
  expect(released[0].attributes.position).toBeUndefined();
  expect(released[0].index).not.toBeNull();
  expect(mesh.geometry.attributes.position).toBe(source);
});

test("the brake view hides both a painted wheel and its unpainted hardware, then restores them", () => {
  const spray = new Spray();
  const rim = new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());
  const bolt = new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());
  const rims = new Map([[rim,"LF"],[bolt,"LF"]] as const);
  spray.add(rim,0,0,[[0,"rims",[0,36]]]);
  const coats = {0:{color:"#F00000", finish:"gloss" as const, gloss:80,metal:0,clear:30,flakes:0}};
  spray.apply(coats,[],false,rims,true);
  expect([rim.visible,bolt.visible,spray.group.children[0].visible]).toEqual([false,false,false]);
  spray.apply(coats,[],false,rims,false);
  expect([rim.visible,bolt.visible,spray.group.children[0].visible]).toEqual([false,true,true]);
});

test("a spring painted over its livery keeps the winding cutouts", () => {
  const spray = new Spray();
  const map = new THREE.Texture();
  const spring = new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({map,alphaTest:.4}));
  spray.add(spring,0,0,[[0,"suspension",[0,36],"Springs","F"]]);
  const coats = {0:{color:"#F00000", finish:"satin" as const, gloss:20,metal:0,clear:30,flakes:0,cover:true}};
  spray.apply(coats,[],false,new Map(),false);
  const painted = spray.painted.get(spring)!.materials[1];
  expect(painted.alphaTest).toBe(.4);
  const shader = {uniforms:{},fragmentShader:"#include <map_fragment>"};
  painted.onBeforeCompile(shader as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  expect(shader.fragmentShader).toContain("sampledDiffuseColor.rgb");
  expect(painted.map).toBe(map);
  spray.dispose();
});
