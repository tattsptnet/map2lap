import {expect, test} from "bun:test";
import * as THREE from "three";
import {RollerBench, rollerFit, stopped} from "./garageBench";
import type {Wheel} from "./raceCarAssets";

test("two drums touch the tyre at the same lift for different radii",()=>{
  for (const tyre of [.22,.32,.46]) {
    const {radius,offset,height,lift}=rollerFit(tyre);
    expect(offset).toBeGreaterThan(radius);
    expect(height).toBeGreaterThan(radius);
    expect(Math.hypot(offset,lift+tyre-height)).toBeCloseTo(tyre+radius,6);
  }
});

test("live wheel speeds turn the rollers across telemetry updates and stop at rest",()=>{
  const rig=new RollerBench([{corner:"LR",radius:.3,pivot:[0,0,0]} as Wheel],new THREE.Group());
  rig.set({speed:36,spin:[0,0,20,20]});
  rig.advance(0);
  rig.advance(100);
  rig.set({speed:36,spin:[0,0,20,20]});
  expect(rig.advance(200).get("LR")).toBeCloseTo(-4);
  rig.set(stopped);
  expect(rig.moving).toBe(false);
  expect(rig.advance(300).get("LR")).toBeCloseTo(-4);
  rig.dispose();
});
