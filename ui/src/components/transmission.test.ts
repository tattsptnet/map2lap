import {expect, test} from "bun:test";
import {gearSpeeds, readTransmission, swapGearbox, shiftPoint} from "./transmission";

test("gearbox selection replaces the gear tune and retains independent clutch and differential",()=>{
  const edited = {source:"a",ratios:[3,2],clutch:400,final:4,driveSource:"c",clutchSource:"d",upMs:200,diff:{POWER:.3}};
  expect(swapGearbox("b",edited)).toEqual({source:"b",clutch:400,driveSource:"c",clutchSource:"d",diff:{POWER:.3}});
  expect(readTransmission(JSON.stringify(edited))).toEqual(edited);
  expect(readTransmission('{"source":"a","clutchSource":""}')).toBeUndefined();
  expect(readTransmission('{"source":"a","final":-2}')).toBeUndefined();
  expect(readTransmission('{"source":"a","diff":null}')).toBeUndefined();
});
test("limiter speeds follow the driven tyre diameter, selected gears and rev limit",()=>{
  const speeds = gearSpeeds([3,1.5],4,6000,600);
  expect(speeds[0]).toBeCloseTo(56.549);
  expect(speeds[1]).toBeCloseTo(speeds[0]*2);
  expect(shiftPoint(5500,6000,7250)).toBe(6646);
  expect(shiftPoint(6000,6000,5000)).toBe(4999);
});
