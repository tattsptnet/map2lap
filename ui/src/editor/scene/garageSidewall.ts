import * as THREE from "three";
import type {Wheel} from "./raceCarAssets";
import type {Sidewalls} from "./garagePaint";
import {fetchBytes} from "./requests";
import {makeTexture} from "./texture";

/** Project from outside each wheel, as in garagesidewall._overlay. Pure. */
function printGeometry(source: THREE.BufferGeometry, wheel: Wheel) {
  const {centre, radius} = wheel.sidewall!, side = wheel.corner[0] === "L" ? -1 : 1;
  const {index, attributes: {position, normal}} = source;
  const indices: number[] = [], offsets: number[] = [];
  for (let i=0; i<index!.count; i+=3) {
    const a = index!.getX(i), b = index!.getX(i+1), c = index!.getX(i+2);
    if (((position.getX(a)+position.getX(b)+position.getX(c))/3-centre)*side > 0) {
      indices.push(a,b,c);
      offsets.push(i);
    }
  }
  if (!indices.length) return;
  const uv = new THREE.BufferAttribute(new Float32Array(position.count*2), 2);
  for (let i=0; i<position.count; i++) {
    uv.setXY(i, .5-side*(position.getZ(i)-wheel.pivot[2])/(2*radius), .5-(position.getY(i)-wheel.pivot[1])/(2*radius));
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setIndex(indices);
  geometry.setAttribute("position", position);
  geometry.setAttribute("normal", normal);
  geometry.setAttribute("uv", uv);
  return {geometry, offsets};
}

function release(texture: THREE.Texture) {
  if (texture.image instanceof ImageBitmap) texture.image.close();
  texture.dispose();
}

/** One texture per unique artwork and bead ratio, even on a four-wheel edit. */
export class SidewallPrints {
  readonly group = new THREE.Group();
  private meshes: {mesh: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>; wheel: Wheel}[] = [];
  private pending?: AbortController;
  private timer?: ReturnType<typeof setTimeout>;
  private maps = new Map<string, THREE.Texture>();
  private previous = "";

  add(source: THREE.BufferGeometry, wheel: Wheel) {
    const print = printGeometry(source, wheel);
    if (!print) return;
    const material = new THREE.MeshStandardMaterial({alphaTest: .5, roughness: .8,
      polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -2});
    const mesh = new THREE.Mesh(print.geometry, material);
    mesh.visible = false;
    mesh.receiveShadow = true;
    this.group.add(mesh);
    this.meshes.push({mesh, wheel});
    return {mesh, offsets:print.offsets};
  }

  apply(designs: Sidewalls, render: () => void, report: (error: string) => void) {
    const signature = JSON.stringify(designs);
    if (signature === this.previous) return;
    this.previous = signature;
    this.pending?.abort();
    clearTimeout(this.timer);
    report("");
    const next = new Map<string, typeof this.meshes>();
    for (const {mesh, wheel} of this.meshes) {
      const design = designs[wheel.corner];
      if (!design) { mesh.visible = false; continue; }
      const key = JSON.stringify({design, inner: wheel.sidewall!.inner});
      if (!next.has(key)) next.set(key, []);
      next.get(key)!.push({mesh, wheel});
    }
    render();
    const controller = this.pending = new AbortController();
    const {signal} = controller;
    // Coalesce rapid text and colour input before rasterising a full tyre texture.
    this.timer = setTimeout(async () => {
      for (const [body, targets] of next) {
        try {
          let map = this.maps.get(body);
          if (!map) {
            const bytes = await fetchBytes("/api/garage/sidewall", signal, {tries: 1,
              init: {method: "POST", headers: {"Content-Type":"application/json"}, body}});
            map = await makeTexture(bytes, "print.png", 4);
            if (signal.aborted) { release(map); return; }
            this.maps.set(body, map);
          }
          for (const {mesh} of targets) {
            mesh.material.map = map;
            mesh.material.needsUpdate = true;
            mesh.visible = true;
          }
          render();
        } catch {
          if (!signal.aborted) report("Could not preview the sidewall. Change the design to retry.");
          return;
        }
      }
      for (const [key, texture] of this.maps) if (!next.has(key)) {
        release(texture);
        this.maps.delete(key);
      }
    }, 100);
  }

  dispose() {
    clearTimeout(this.timer);
    this.pending?.abort();
    for (const texture of this.maps.values()) release(texture);
    for (const {mesh} of this.meshes) {
      mesh.material.dispose();
      mesh.geometry.dispose();
    }
    this.group.clear();
  }
}
