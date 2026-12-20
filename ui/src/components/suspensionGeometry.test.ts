import {expect, test} from "bun:test";
import {alignmentCorrection, suspensionAngles, type SuspensionGeometry} from "./suspensionGeometry";

const strut: SuspensionGeometry = {
  type:"STRUT", camber:-1, toe:0,
  bottomFront:[.3,0,.15], bottomRear:[.3,0,-.15], bottom:[0,0,0],
  strutCar:[0,.4,0], strutTyre:[0,0,0], rack:[.3,0,.1], steer:[0,0,.1],
};

const dwb: SuspensionGeometry = {
  type:"DWB", camber:0, toe:0,
  bottomFront:[.15,-.12,.4], bottomRear:[.21,-.12,.03], bottom:[.056,-.127,.019],
  topFront:[.25,-.08,.04], topRear:[.25,-.09,-.04], top:[.066,-.074,-.005],
  rack:[.21,-.12,.105], steer:[.056,-.127,.045],
};

test("short unequal arms produce camber and bump steer even with both edits zero",()=>{
  // Independent solutions for the five rigid links, in degrees per wheel.
  const stock = suspensionAngles(dwb,-14.5,0,0,0)!;
  expect(stock.camber).toBeCloseTo(1.619,3);
  expect(stock.toe).toBeCloseTo(-.031,3);
  const lifted = suspensionAngles(dwb,-94.5,0,0,0)!;
  expect(lifted.camber).toBeCloseTo(14.539,3);
  expect(lifted.toe).toBeCloseTo(1.024,3);
  const wide = suspensionAngles(dwb,-94.5,-60,-2,0)!;
  expect(wide.camber).toBeCloseTo(12.044-2,3);
  expect(wide.toe).toBeCloseTo(.550,3);
});

test("a strut slides along its axis, with absolute camber including stock and edit",()=>{
  // The bottom joint swings on a 300 mm circle and the strut points to the tower.
  const angle = Math.atan((300-Math.sqrt(300**2-70**2))/(400-70))*180/Math.PI;
  const result = suspensionAngles(strut,70,0,-.3,0)!;
  expect(result.camber).toBeCloseTo(-1-.3+angle,5);
  expect(result.toe).toBeCloseTo(0,5);
});

test("toe-out maps to a tie rod length and works for leading and trailing arms",()=>{
  for (const z of [.1,-.1]) {
    const side: SuspensionGeometry = {...strut, rack:[.3,0,z], steer:[0,0,z]};
    const stock = suspensionAngles({...side,toe:.001},0,0,0,0)!;
    expect(stock.toe*Math.sign(z)).toBeCloseTo(.573,3);
    expect(suspensionAngles(side,0,0,0,.75)!.toe).toBeCloseTo(.75,5);
    expect(suspensionAngles(side,0,0,0,-.5)!.toe).toBeCloseTo(-.5,5);
  }
});

test("unknown, singular and unreachable suspensions have no angle estimate",()=>{
  expect(suspensionAngles(undefined,0,0,0,0)).toBeUndefined();
  expect(suspensionAngles({...dwb,topRear:dwb.topFront},0,0,0,0)).toBeUndefined();
  expect(suspensionAngles(strut,350,0,0,0)).toBeUndefined();
  // The algebra also admits an upside-down strut if the hub passes the tower.
  expect(suspensionAngles({...strut,strutCar:[0,.05,0]},65,0,0,0)).toBeUndefined();
  expect(suspensionAngles(dwb,NaN,0,0,0)).toBeUndefined();
});

test("alignment restores both resting angles on raised unequal arms without undoing height or offset",()=>{
  const stock=suspensionAngles(dwb,-14.5,0,0,0)!;
  const correction=alignmentCorrection(dwb,-94.5,-60,stock)!;
  expect(correction.camber).toBeLessThan(-6);
  const result=suspensionAngles(dwb,-94.5,-60,correction.camber,correction.toe)!;
  expect(result.camber).toBeCloseTo(stock.camber,5);
  expect(result.toe).toBeCloseTo(stock.toe,5);
  expect(alignmentCorrection(dwb,-14.5,0,stock)).toEqual({camber:0,toe:0});
  expect(alignmentCorrection(strut,350,0,stock)).toBeUndefined();
});

test("target angles hold through a change in sag or offset, including zero and either tilt limit",()=>{
  for (const camber of [-30,0,30]) for (const travel of [-94.5,-14.5,35]) {
    const target = {camber,toe:0};
    const edit = alignmentCorrection(dwb,travel,-60,target)!;
    const angle = suspensionAngles(dwb,travel,-60,edit.camber,edit.toe)!;
    expect(angle.camber).toBeCloseTo(camber,5);
    expect(angle.toe).toBeCloseTo(0,5);
  }
  const partial = alignmentCorrection(dwb,-60,15,{camber:0},{camber:2,toe:.75})!;
  expect(partial.toe).toBe(.75);
  expect(suspensionAngles(dwb,-60,15,partial.camber,partial.toe)!.camber).toBeCloseTo(0,5);
});
