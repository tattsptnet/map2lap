import * as THREE from "three";
import type {Wheel} from "./raceCarAssets";
import type {Axle} from "./garageSize";

export type Adjustment = {height:number; camber:number; toe:number};
export type Stance = Partial<Record<Axle, Adjustment>>;
export const standard: Adjustment = {height:0, camber:0, toe:0};
// Match the server's rigid preview limits. These are deltas, not homologated setup ranges.
export const bounds = {height:80, camber:6, toe:1.5};
export const fields = Object.keys(bounds) as (keyof Adjustment)[];

export function readStance(raw:string): Stance {
  try {
    const data = JSON.parse(raw);
    if (data && typeof data === "object" && !Array.isArray(data) && Object.keys(data).every(a => {
      const row = data[a];
      return (a === "F" || a === "R") && row && Object.keys(row).length === fields.length &&
        fields.every(k => Number.isFinite(row[k]) && Math.abs(row[k]) <= bounds[k]);
    })) return data;
  } catch { /* An incomplete local draft opens at stock. */ }
  return {};
}

type Corner = Wheel["corner"];
type Hub = Pick<Wheel,"corner"|"pivot">;

/** Compose stance outside the wheel spin. Each draw keeps its original local pose, including caps. */
export class StancePreview {
  private hubs = new Map<Corner,THREE.Vector3>();
  private spinning = new Map<THREE.Vector3,Corner>();
  private transforms = new Map<Corner,THREE.Matrix4>();
  private edits: Stance = {};

  mount(mesh:THREE.Mesh, hub:Hub) {
    mesh.userData.corner = hub.corner;
    if (mesh.pivot) this.spinning.set(mesh.pivot,hub.corner);
    if (!this.hubs.has(hub.corner)) {
      this.hubs.set(hub.corner,new THREE.Vector3(...hub.pivot));
      this.set(this.edits);
    }
  }

  set(edits:Stance) {
    this.edits = edits;
    this.transforms.clear();
    for (const [corner,hub] of this.hubs) {
      const edit = edits[corner[1] as Axle];
      if (!edit) continue;
      const sign = corner[0] === "L" ? 1 : -1;
      const turn = new THREE.Matrix4().makeRotationY(sign*THREE.MathUtils.degToRad(edit.toe));
      turn.multiply(new THREE.Matrix4().makeRotationZ(sign*THREE.MathUtils.degToRad(edit.camber)));
      const offset = hub.clone().sub(hub.clone().applyMatrix4(turn));
      offset.y -= edit.height/1000;
      this.transforms.set(corner,turn.setPosition(offset));
    }
  }

  focus(centre:THREE.Vector3,corner:Corner) {
    const pose = this.transforms.get(corner);
    if (pose) centre.applyMatrix4(pose);
  }

  apply(caps:THREE.Group, groups:THREE.Group[]) {
    for (const group of [...groups,caps]) for (const mesh of group.children) {
      const corner = group === caps ? mesh.name as Corner : mesh.userData.corner ?? (mesh.pivot && this.spinning.get(mesh.pivot));
      if (!corner) continue;
      const pose = this.transforms.get(corner);
      if (!pose && mesh.matrixAutoUpdate) continue;
      mesh.matrixAutoUpdate = !pose;
      mesh.updateMatrix();
      if (pose) mesh.matrix.premultiply(pose);
    }
  }
}
