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

test("selection reaches paint through decal films and picks suspension hardware, while respecting glass", () => {
  const shape = new THREE.PlaneGeometry();
  const mesh = new THREE.Mesh(shape, new THREE.MeshStandardMaterial());
  const film = new THREE.Mesh(shape, new THREE.MeshStandardMaterial({name:"EXT_Decals"}));
  film.position.z = .002;
  const stock = new THREE.Group().add(mesh, film);
  const spray = new Spray();
  spray.add(mesh,0,0,[[0,"suspension",[0,6],"Arms","F"]]);
  const ray = new THREE.Raycaster(new THREE.Vector3(0,0,1),new THREE.Vector3(0,0,-1));
  const pick = () => spray.pick(ray,stock,new Map(),new THREE.Group());
  expect(pick()).toBe(0);
  film.material.name = "glass";
  expect(pick()).toBeUndefined();
  film.material.name = "logo";
  film.position.z = .3;
  expect(pick()).toBeUndefined();
  spray.dispose();
});

test("carbon keeps its diffuse mask and the source weave at the original scale", () => {
  const spray = new Spray();
  const map = new THREE.Texture(), weave = new THREE.Texture();
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial({map}));
  spray.add(floor,0,0,[[0,"carbon",[0,6]]]);
  const coats = {0:{color:"#194DCC", finish:"satin" as const, gloss:20,metal:0,clear:30,flakes:15}};
  const spec = {detail:"carbon.dds",shader:"ksPerPixelMultiMap",baseColor:"#404040",repeat:20,weave};
  spray.apply(coats,[spec]);
  const painted = spray.painted.get(floor)!.materials[1];
  expect(painted.map).toBe(map);
  const shader = {uniforms:{},fragmentShader:"#include <map_fragment>"};
  painted.onBeforeCompile(shader as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  expect(shader.uniforms).toMatchObject({weaveMap:{value:weave},weaveRepeat:{value:20}});
  expect(shader.fragmentShader).toContain("sampledDiffuseColor.a");
  spray.apply({0:{...coats[0],cover:true,flakes:50}},[spec]);
  const solid = spray.painted.get(floor)!.materials[1];
  expect(solid.map).toBeInstanceOf(THREE.DataTexture);
  expect(solid.map!.repeat.x).toBeCloseTo(46);
  spray.apply(coats,[spec]);
  expect(spray.painted.get(floor)!.materials[1].map).toBe(map);
  spray.dispose();
});

test("the remaining inspector pieces share the original draw and retain see-through material properties", () => {
  const spray = new Spray();
  const map = new THREE.Texture();
  const material = new THREE.MeshStandardMaterial({map,name:"lamp",transparent:true,opacity:.6,depthWrite:false,alphaTest:.3,roughness:.7});
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(),material);
  spray.add(mesh,0,0,[[0,"body",[0,3]]],undefined,0,undefined,{start:1,rows:[[1,"trim:front_lights",[3,3]]]});
  expect(spray.regions[1]?.piece).toBe(1);
  expect(spray.resolve(mesh,3,new Map(),new THREE.Vector3())).toBe(1);
  spray.apply({1:{color:"#194DCC",finish:"satin",gloss:20,metal:0,clear:30,flakes:15,cover:true}},[]);
  const painted = spray.painted.get(mesh)!;
  expect([...painted.slots]).toEqual([0,0,0,1,1,1]);
  expect(painted.materials[1].map).toBe(map);
  expect(painted.materials[1]).toMatchObject({transparent:true,opacity:.6,depthWrite:false,alphaTest:.3,roughness:.7});
  spray.dispose();
});

test("painted trim uses the grain contrast instead of multiplying the colour by black leather", () => {
  const spray = new Spray(), map = new THREE.Texture(), grain = new THREE.Texture();
  const base = new THREE.MeshStandardMaterial({map,name:"int_leather"});
  base.onBeforeCompile = shader => { shader.fragmentShader += "// stock detail multiply"; };
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(),base);
  spray.add(mesh,0,0,undefined,undefined,0,undefined,{start:0,rows:[[0,"trim:cockpit",[0,6]]]});
  const coat = {color:"#EF0D0D",finish:"satin" as const,gloss:20,metal:0,clear:30,flakes:0};
  const spec = {detail:"leather.dds",weave:grain,shader:"ksPerPixelMultiMap_NMDetail",repeat:24,detailMid:42/255};
  spray.apply({0:coat},[spec]);
  const painted = spray.painted.get(mesh)!.materials[1];
  const shader = {uniforms:{},fragmentShader:"#include <map_fragment>"};
  painted.onBeforeCompile(shader as THREE.WebGLProgramParametersWithUniforms, {} as THREE.WebGLRenderer);
  expect(shader.fragmentShader).not.toContain("stock detail multiply");
  expect(shader.uniforms).toMatchObject({grainMid:{value:42/255},grainRepeat:{value:24},grainMap:{value:grain}});
  expect(shader.fragmentShader).toContain("sampledDiffuseColor.a");
  expect(painted.map).toBe(map);
  spray.dispose();
});

test("a seam inside a welded piece picks its own appended paint ID", () => {
  const geometry = new THREE.PlaneGeometry();
  const mesh = new THREE.Mesh(geometry,new THREE.MeshStandardMaterial());
  const spray = new Spray();
  spray.add(mesh,0,0,[[0,"body",[0,3]], [0,"body",[3,3],null,null,{id:2,parent:0}]],undefined,0);
  expect(spray.resolve(mesh,3,new Map(),new THREE.Vector3())).toBe(2);
  expect(spray.regions[2].parent).toBe(0);
});

test("one continuous roof keeps its two old IDs linked but a hatch is independent", () => {
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1,1,2),new THREE.MeshStandardMaterial());
  const spray = new Spray();
  spray.add(mesh,0,0,[[0,"roof",[0,3]], [0,"roof",[3,3],null,null,{paired:true}], [0,"roof",[6,6],null,null,{id:2,parent:1}]]);
  expect(spray.regions.map(r => r.peer)).toEqual([1,0,undefined]);
});
