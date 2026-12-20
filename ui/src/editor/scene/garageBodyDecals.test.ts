import {expect, test} from "bun:test";
import * as THREE from "three";
import {Spray} from "./garageSpray";
import {projectPanels} from "./garageBodyDecals";

test("one decal continues across a door seam without covering nearby glass, tyres or reverse faces",()=>{
  const spray = new Spray();
  for (const [i,zone] of (["door_l","fenders","tyres","body","glass"] as const).entries()) {
    const shape = new THREE.PlaneGeometry(1,1);
    if (i===3) shape.rotateY(Math.PI);
    shape.translate(i===0 ? -.504 : i===1 ? .504 : 0,0,0);
    const mesh = new THREE.Mesh(shape,new THREE.MeshStandardMaterial());
    if (zone==="glass") spray.add(mesh,i,i,[],undefined,i,undefined,{start:i,rows:[[0,"trim:glass",[0,6]]]});
    else spray.add(mesh,i,i,[[0,zone,[0,6]]]);
  }
  const map = new THREE.Texture();
  map.image = {width:400,height:80};
  const ink = projectPanels(spray,{region:0,point:[-.1,0,0],normal:[0,0,1],right:[1,0,0],
    size:800,angle:0,text:"RACING",symbol:"none",ink:"#ffffff"},map,0);
  expect(ink.map(p=>p.patch.id)).toEqual([0,1]);
  for (const {geometry} of ink) {
    const {position,uv} = geometry.attributes;
    for (let i=0;i<position.count;i++) expect(uv.getX(i)).toBeCloseTo(.5+(position.getX(i)+.1)/.8,5);
    geometry.dispose();
  }
  spray.dispose();
});
