import {expect, test} from "bun:test";
import {emptyRates, standingPose, type Sets} from "./GarageRates";
import type {SuspensionAxle} from "../editor/scene/garage";
import {originalSize} from "../editor/scene/garageSize";

const strut:SuspensionAxle = {
  type:"STRUT", controls:["height","camber","toe"],setup:{}, values:{ROD_LENGTH:.1},
  geometry:{type:"STRUT",camber:-1,toe:0,bottomFront:[.3,0,.15],bottomRear:[.3,0,-.15],
    bottom:[0,0,0],strutCar:[0,.4,0],strutTyre:[0,0,0],rack:[.3,0,.1],steer:[0,0,.1]},
};
const row={mass:400,rate:20,steps:[30],central:false,auxiliary:false,progressive:0};
const sets:Sets={car:{F:row,R:row}};
const data={front:strut,rear:strut};
const input={car:"car",rates:emptyRates,stance:{},sizes:{}};

test("the showroom and export resolve targets again after wheel and spring changes",()=>{
  const first=standingPose(input,sets,data);
  expect(first.physics).toEqual({});
  expect(first.preview).toEqual({});
  const edit={height:60,camber:0,toe:0,target:{camber:0,toe:.2}};
  const car={...input,stance:{R:edit}};
  const pose=standingPose(car,sets,data);
  const changed=standingPose({...car,sizes:{R:{...originalSize,offset:-30}},
    rates:{...emptyRates,springs:{R:{source:"car",step:0}}}},sets,data);
  expect(changed.physics.R!.camber).not.toBeCloseTo(pose.physics.R!.camber,3);
  expect(changed.physics.R!.target).toEqual(edit.target);
  expect(changed.angles.R!.camber).toBeCloseTo(0,5);
  expect(changed.angles.R!.toe).toBeCloseTo(.2,5);
  expect(changed.preview.R!.camber).toBeCloseTo(-first.angles.R!.camber,5);
  expect(changed.preview.R!.height).toBe(60);
  expect(standingPose(car,undefined,data).unresolved).toBe(true);
});

test("legacy deltas stay relative and deliberately selecting zero stays fixed",()=>{
  const edit={height:80,camber:-1,toe:.5};
  const before=standingPose({...input,stance:{F:edit}},sets,data);
  expect(before.physics.F).toEqual(edit);
  expect(before.angles.F!.camber).not.toBeCloseTo(-1,3);
  const after=standingPose({...input,stance:{F:{...edit,target:{camber:0}}}},sets,data);
  expect(after.physics.F!.toe).toBe(.5);
  expect(after.angles.F!.camber).toBeCloseTo(0,5);
  expect(after.physics.R).toBeUndefined();
});

test("the standing pose resolves freely tuned spring positions like equivalent AC clicks",()=>{
  const front={...row,tuning:{SPRING_RATE:{min:10,max:50,street:15,sport:25,race:30}}};
  const tuned=standingPose({...input,rates:{...emptyRates,springs:{F:{source:"car",tune:{SPRING_RATE:.5}}}}},
    {car:{F:front,R:row}},data);
  const clicked=standingPose({...input,rates:{...emptyRates,springs:{F:{source:"car",step:0}}}},sets,data);
  expect(tuned.preview.F).toEqual(clicked.preview.F!);
  expect(tuned.angles.F).toEqual(clicked.angles.F!);
});
