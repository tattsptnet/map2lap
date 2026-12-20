import * as THREE from "three";
import type {Wheel} from "./raceCarAssets";

type Selection = Wheel["corner"] | "all" | null;

/** A preview in car space. Mesh copies share the wheel pivot, including paint and hover overlays. */
export class WheelSpin {
  private hubs = new Map<Wheel["corner"], THREE.Vector3>();
  private corners = new Map<THREE.Vector3, Wheel["corner"]>();
  private selection: Selection = null;
  private angle = 0;
  private last?: number;
  private reset = false;
  playing = false;

  mount(mesh: THREE.Mesh, wheel: Pick<Wheel,"corner" | "pivot">) {
    const hub = this.hubs.get(wheel.corner) ?? new THREE.Vector3(...wheel.pivot);
    this.hubs.set(wheel.corner, hub);
    this.corners.set(hub,wheel.corner);
    mesh.pivot = hub;
  }

  select(selection: Selection, playing: boolean) {
    if (this.selection !== selection) {
      this.reset ||= this.angle !== 0;
      this.angle = 0;
    }
    this.last = undefined;
    this.selection = selection;
    this.playing = !!selection && playing;
  }

  update(time: number, caps: THREE.Group, groups: THREE.Group[], bench?:ReadonlyMap<Wheel["corner"],number>) {
    if (bench) {
      for (const group of groups) for (const mesh of group.children) {
        if (mesh.pivot) mesh.rotation.x=bench.get(this.corners.get(mesh.pivot)!) ?? 0;
      }
      for (const cap of caps.children) cap.rotation.x=bench.get(cap.name as Wheel["corner"]) ?? 0;
      this.reset=true;
      return;
    }
    if (this.playing) {
      // One turn in six seconds keeps the lettering readable. Forward is negative Z.
      this.angle = (this.angle - (time-(this.last ?? time))*Math.PI/3000) % (2*Math.PI);
      this.last = time;
    }
    if (!this.angle && !this.reset) return;
    this.reset = false;
    const all = this.selection === "all";
    const hub = this.selection && this.selection !== "all" && this.hubs.get(this.selection);
    for (const group of groups) for (const mesh of group.children) {
      if (mesh.pivot) mesh.rotation.x = all || mesh.pivot === hub ? this.angle : 0;
    }
    // Caps are modelled in local coordinates at the centre of the hub.
    for (const cap of caps.children) cap.rotation.x = all || cap.name === this.selection ? this.angle : 0;
  }
}
