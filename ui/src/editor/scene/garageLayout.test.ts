import {expect, test} from "bun:test";
import * as THREE from "three";
import {PartLayout, partSize, assemblySpread, type Inspection} from "./garageLayout";
import {Spray} from "./garageSpray";
import {presets} from "./garagePaint";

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

test("a fitted rim keeps separate hardware meshes without any paint ranges", () => {
  const {source, layout, initial} = sample();
  layout.reset();
  layout.rim(source, [], "LF");
  layout.apply({...initial, spread:1});
  expect(layout.profile.map(piece => piece.role)).toEqual(["rims"]);
  expect((layout.group.children[0] as THREE.Mesh).geometry.index!.count).toBe(9);
  layout.dispose();
});

test("a tread or print follows each visible island of the tyre, including isolation", () => {
  const {source, layout, initial} = sample();
  const overlay = new THREE.Mesh(source.geometry.toNonIndexed(), new THREE.MeshStandardMaterial());
  layout.overlay(source,overlay,[0,3,6]);
  layout.apply({...initial, solo:true, picked:1, spread:1});
  const visible = layout.group.children.filter(m => m.visible) as THREE.Mesh[];
  expect(visible).toHaveLength(2);
  expect(visible[0].position.toArray()).toEqual(visible[1].position.toArray());
  expect([...visible[1].geometry.index!.array]).toEqual([3,4,5]);
  layout.apply({...initial, hidden:new Set([1])});
  expect(layout.group.children.every(m => !(m as THREE.Mesh).geometry.index!.array.includes(4))).toBe(true);
  layout.dispose();
});

test("exploded paint follows the original triangles even when one piece spans two coats", () => {
  const {source, layout, initial} = sample();
  layout.reset();
  layout.add(source, [[6,"body","shape"],[3,"hood","shape"]], 0);
  const spray = new Spray();
  spray.add(source, 0, 0, [[0,"body",[3,3]],[1,"hood",[6,3]]]);
  spray.apply({0:{...presets.gloss,color:"#ff0000"},1:{...presets.matte,color:"#00ff00"}},[]);
  layout.paint(spray.painted);
  layout.apply({...initial, solo:true, selected:"body"});
  const meshes = layout.group.children.filter(m => m.visible) as THREE.Mesh[];
  expect(meshes).toHaveLength(2);
  const coat = (spray.group.children[0] as THREE.Mesh).material as THREE.Material[];
  expect(meshes.find(m => m.geometry.index!.getX(0) === 0)?.material).toBe(source.material);
  expect(meshes.find(m => m.geometry.index!.getX(0) === 3)?.material).toBe(coat[1]);
  layout.group.updateMatrixWorld(true);
  for (const y of [.35,2.35]) expect(layout.pick(new THREE.Raycaster(
    new THREE.Vector3(0,y,1),new THREE.Vector3(0,0,-1)))).toBe(0);
  const hit = layout.hit(new THREE.Raycaster(new THREE.Vector3(0,2.35,1),new THREE.Vector3(0,0,-1)));
  expect(hit?.surface).toBe(source);
  expect(hit?.offset).toBe(3);
  spray.apply({},[]);
  layout.paint(spray.painted);
  layout.apply(initial);
  expect(layout.group.children.every(m => (m as THREE.Mesh).material === source.material)).toBe(true);
  layout.dispose();
  spray.dispose();
});

test("the same visible bar or the part behind a grille hole is picked in either layout and in paint", () => {
  const layout = new PartLayout(), spray = new Spray();
  const shape = new THREE.PlaneGeometry();
  const plate = new THREE.Mesh(shape, new THREE.MeshStandardMaterial());
  const grid = new THREE.Mesh(shape.clone().translate(0,0,.1), new THREE.MeshStandardMaterial({alphaTest:.5}));
  const stock = new THREE.Group().add(plate,grid);
  for (const [i,mesh] of [plate,grid].entries()) {
    layout.add(mesh,[[6,"front_bumper","name"]],i);
    spray.add(mesh,i,i,undefined,undefined,0,undefined,{start:i,rows:[[0,"front_mesh",[0,6]]]});
  }
  const rgba = new THREE.DataTexture(new Uint8Array([0,0,0,0, 0,0,0,255]),2,1);
  const block = new Uint8Array(16);
  block[1] = 255;
  for (let i=0;i<16;i++) if (i%4>=2) block[2+(3*i>>3)] |= 1<<(3*i%8);
  const dxt = new THREE.CompressedTexture([{data:block,width:4,height:4}],4,4,THREE.RGBA_S3TC_DXT5_Format);
  for (const map of [rgba,dxt]) {
    grid.material.map = map;
    for (const spread of [0,.5]) {
      layout.apply({spread,hidden:new Set(),solo:false,edits:{}});
      layout.group.updateMatrixWorld(true);
      for (const [id,x] of [[0,-.25],[1,.25]]) {
        const ray = new THREE.Raycaster(new THREE.Vector3(x,0,2),new THREE.Vector3(0,0,-1));
        expect(spray.pick(ray,stock,new Map(),new THREE.Group())).toBe(id);
        const shift = layout.group.children[0].position;
        ray.ray.origin.add(shift);
        expect(layout.pick(ray)).toBe(id);
        expect(layout.hit(ray,true)?.id).toBe(id);
      }
    }
  }
  layout.dispose();
  spray.dispose();
});

test("the wheel hub stays at the canvas centre across portrait and landscape resizes", () => {
  const layout = new PartLayout();
  const camera = new THREE.PerspectiveCamera();
  camera.position.z = 2;
  camera.updateMatrixWorld();
  layout.closeUp(camera,800,900,1,2);
  for (const [width,height] of [[800,900],[430,800],[1040,540]]) {
    layout.resize(camera,width,height);
    const hub = new THREE.Vector3().project(camera);
    expect(hub.x).toBeCloseTo(0);
    expect(hub.y).toBeCloseTo(0);
  }
  layout.dispose();
});
