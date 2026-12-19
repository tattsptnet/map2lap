import * as THREE from "three";
import {lacquer} from "./garageSpray";
import type {Coats, Corner, Treads} from "./garagePaint";
import {fetchBytes} from "./requests";
import {makeTexture} from "./texture";

export type Band = {start: number; width: number; turns: number; runs: number[]};

/** Map the measured crown like garagetread._wrap. Keep independent UVs at the angular seam. Pure. */
export function treadGeometry(source: THREE.BufferGeometry, pivot: number[], band: Band, offsets?: number[]) {
  const {position, normal} = source.attributes;
  const {runs, start, width, turns} = band;
  const points: number[] = [], normals: number[] = [], uv: number[] = [];
  for (let k=0; k<runs.length; k+=2) {
    for (let i=runs[k]; i<runs[k]+runs[k+1]; i+=3) {
      offsets?.push(i);
      const face = [0,1,2].map(j => source.index!.getX(i+j));
      const phase = face.map(j => Math.atan2(position.getZ(j)-pivot[2], position.getY(j)-pivot[1])/(2*Math.PI));
      const seam = Math.max(...phase)-Math.min(...phase) > .5;
      face.forEach((j,n) => {
        points.push(position.getX(j), position.getY(j), position.getZ(j));
        normals.push(normal.getX(j), normal.getY(j), normal.getZ(j));
        uv.push((position.getX(j)-start)/width, (phase[n]+Number(seam && phase[n]<0))*turns);
      });
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(points,3));
  geometry.setAttribute("normal",new THREE.Float32BufferAttribute(normals,3));
  geometry.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
  return geometry;
}

export class TyreTreads {
  readonly group = new THREE.Group();
  private meshes: {corner: Corner; region: number; mesh: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>}[] = [];
  private patterns = new Map<string, Promise<THREE.Texture>>();
  private revision = 0;

  add(geometry: THREE.BufferGeometry, corner: Corner, region: number) {
    const material = new THREE.MeshStandardMaterial({roughness:.85, polygonOffset:true, polygonOffsetFactor:-1, polygonOffsetUnits:-2});
    const mesh = new THREE.Mesh(geometry,material);
    mesh.visible = false;
    mesh.receiveShadow = true;
    this.group.add(mesh);
    this.meshes.push({corner,region,mesh});
    return mesh;
  }

  async apply(sources: Treads, coats: Coats, signal: AbortSignal, render: () => void, report: (error:string) => void) {
    const revision = ++this.revision;
    const used = new Set<string>();
    report("");
    try {
      await Promise.all(this.meshes.map(async ({corner,region,mesh}) => {
        const model = sources[corner];
        if (!model) { mesh.visible = false; return; }
        const url = "/api/garage/"+encodeURIComponent(model)+"/tread?corner="+corner;
        used.add(url);
        let pending = this.patterns.get(url);
        if (!pending) {
          mesh.visible = false;
          report("Fitting tyre tread…");
          pending = fetchBytes(url,signal,{tries:1}).then(bytes => makeTexture(bytes,"tread.png",8))
            .catch(error => { this.patterns.delete(url); throw error; });
          this.patterns.set(url,pending);
        }
        const texture = await pending;
        if (signal.aborted || revision !== this.revision) return;
        const coat = coats[region];
        mesh.material.dispose();
        mesh.material = coat ? lacquer(coat,texture,false,true) :
          new THREE.MeshStandardMaterial({roughness:.85, color:0xb6b6b6, map:texture});
        mesh.material.polygonOffset = true;
        mesh.material.polygonOffsetFactor = -1;
        mesh.material.polygonOffsetUnits = -2;
        mesh.visible = true;
      }));
      if (signal.aborted || revision !== this.revision) return;
      this.releaseUnused(used);
      report("");
      render();
    } catch {
      if (!signal.aborted && revision === this.revision) {
        report("Could not load the tread. Choose another source.");
        render();
      }
    }
  }

  private releaseUnused(used: Set<string>) {
    for (const [url,pending] of this.patterns) if (!used.has(url)) {
      this.patterns.delete(url);
      void pending.then(texture => {
        if (texture.image instanceof ImageBitmap) texture.image.close();
        texture.dispose();
      }, () => {});
    }
  }

  dispose() {
    this.releaseUnused(new Set());
    for (const {mesh} of this.meshes) {
      mesh.material.dispose();
      mesh.geometry.dispose();
    }
    this.group.clear();
  }
}
