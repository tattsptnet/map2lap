import * as THREE from "three";
import {fetchJson} from "./requests";
import {paintValues, type Caps, type Corner, type Rims} from "./garagePaint";

type Preview = {centre: [number, number, number]; radius: number; image: string;
  segments: number; profile: [number, number, number][]};

/** Revolve the exported cap profile, using the same normals and planar UVs as garagecaps._disc. */
function face({segments, radius, profile}: Preview) {
  const geometry = new THREE.RingGeometry(0, radius, segments, profile.length-1);
  const {position, normal, uv} = geometry.attributes;
  profile.forEach(([r, height, slope], row) => {
    const length = Math.hypot(slope, 1);
    for (let i=0; i<=segments; i++) {
      const a = i*2*Math.PI/segments, x = Math.cos(a), y = Math.sin(a);
      const index = row*(segments+1)+i;
      position.setXYZ(index, radius*r*x, radius*r*y, radius*height);
      normal.setXYZ(index, slope*x/length, slope*y/length, 1/length);
      uv.setXY(index, .5+.5*r*x, .5+.5*r*y);
    }
  });
  return geometry;
}

export class CentreCaps {
  readonly group = new THREE.Group();
  private meshes: THREE.Mesh<THREE.RingGeometry, THREE.MeshPhysicalMaterial>[] = [];
  private pending?: AbortController;
  private timer?: ReturnType<typeof setTimeout>;
  private previous = "";

  private clear() {
    this.group.clear();
    for (const mesh of this.meshes) {
      mesh.geometry.dispose();
      mesh.material.map?.dispose();
      mesh.material.dispose();
    }
    this.meshes = [];
  }

  apply(model: string, rims: Rims, caps: Caps, render: () => void, status: (text: string) => void) {
    const body = Object.keys(caps).length ? JSON.stringify({model, paint:{rims, caps}}) : "";
    if (this.previous === body) return;
    this.previous = body;
    this.pending?.abort();
    clearTimeout(this.timer);
    if (!body) {
      this.clear();
      status("");
      render();
      return;
    }
    const controller = this.pending = new AbortController();
    status("Fitting centre caps…");
    this.timer = setTimeout(async () => {
      try {
        const result = await fetchJson<Record<string, Preview>>("/api/garage/caps", controller.signal, {
          method:"POST", headers:{"Content-Type":"application/json"}, body,
        });
        const items = await Promise.all(Object.entries(result).map(async ([corner, item]) => {
          const image = new Image();
          image.src = item.image;
          await image.decode();
          return {corner, item, image};
        }));
        if (controller.signal.aborted) return;
        this.clear();
        for (const {corner, item, image} of items) {
          const map = new THREE.Texture(image);
          map.colorSpace = THREE.SRGBColorSpace;
          map.needsUpdate = true;
          const coat = caps[corner as Corner]?.coat;
          const material = new THREE.MeshPhysicalMaterial({map, ...coat && paintValues(coat)});
          const mesh = new THREE.Mesh(face(item), material);
          mesh.name = corner;
          mesh.rotation.y = corner[0] === "L" ? -Math.PI/2 : Math.PI/2;
          mesh.position.fromArray(item.centre);
          this.group.add(mesh);
          this.meshes.push(mesh);
        }
        status("");
        render();
      } catch {
        if (!controller.signal.aborted) status("Cannot fit the centre cap. Try Original cap.");
      }
    }, 100);
  }

  dispose() {
    this.pending?.abort();
    clearTimeout(this.timer);
    this.clear();
  }
}
