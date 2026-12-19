import {expect, test} from "bun:test";
import {curve, readEngine, type Motor} from "./engineCurves";

const motor:Motor = {idle:900,limiter:6000,minRpm:3000,maxRpm:7000,
  curve:[[0,100],[3000,150],[5000,200],[7000,100]],factory:null,
  maxBoost:150,gates:[],controlled:false,hybrid:false};

test("engine plot interpolates torque at the limiter and derives metric PS from base torque",()=>{
  const base = curve(motor,{source:"car"});
  expect(base.torque.at(-1)).toEqual([6000,150]);
  expect(base.power.at(-1)![1]).toBeCloseTo(128.14,1);
  const tuned = curve(motor,{source:"car",limiter:5500,torque:110,points:{"5000":120}});
  expect(tuned.torque.map(([x,y])=>[x,Math.round(y)])).toEqual([[0,100],[3000,165],[5000,240],[5500,208]]);
  expect(motor.curve[2][1]).toBe(200);
});
test("engine drafts reject corrupt manual settings",()=>{
  expect(readEngine('{"source":"test","torque":1}')).toBeUndefined();
  expect(readEngine('{"source":"test","points":{"5000":false}}')).toBeUndefined();
  expect(readEngine('{"source":"test","boost":120}')).toEqual({source:"test",boost:120});
});
