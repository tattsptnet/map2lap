import type * as THREE from "three";

/** AC never draws a collision wall; an imported Kunos layout's walls of their own (kunosobjects) are drawn at this opacity so
    they can be seen, picked, moved and deleted without hiding what stands behind them. */
export const WALL_OPACITY = 0.35;

/** A see-through copy of material for a wall of its own. Pure. */
export function seeThrough(material: THREE.Material): THREE.Material {
  const wall = material.clone();
  wall.transparent = true;
  wall.opacity = WALL_OPACITY;
  wall.depthWrite = false;
  return wall;
}
