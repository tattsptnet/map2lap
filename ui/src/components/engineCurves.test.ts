import {expect, test} from "bun:test";
import {curve, readEngine, motorControls, readControls, pedalCurve, type Motor} from "./engineCurves";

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
test("300 percent triples base PS and Nm without extending boost or compounding point overrides",()=>{
  const edit={source:"car",torque:300,points:{"3000":225,"5000":300}};
  expect(readEngine(JSON.stringify(edit))).toEqual(edit);
  const tuned=curve(motor,edit);
  expect(tuned.torque.slice(0,3)).toEqual([[0,100],[3000,337.5],[5000,600]]);
  expect(tuned.power[2][1]).toBeCloseTo(curve(motor,{source:"car"}).power[2][1]*3);
  for (const patch of [{torque:301},{points:{"5000":301}},{boost:151}])
    expect(readEngine(JSON.stringify({...edit,...patch}))).toBeUndefined();
});
test("engine drafts reject corrupt manual settings",()=>{
  expect(readEngine('{"source":"test","torque":1}')).toBeUndefined();
  expect(readEngine('{"source":"test","points":{"5000":false}}')).toBeUndefined();
  expect(readEngine('{"source":"test","boost":120}')).toEqual({source:"test",boost:120});
});

test("engine changes take available aids, keep unrelated choices and retain stock full throttle",()=>{
  const donor = {...motor,tc:{hz:135,slip:.1,minimum:50}};
  expect(motorControls({abs:"other",gears:[40,80]},"b",donor)).toEqual({abs:"other",tc:"b",gears:[40,80]});
  expect(readControls('{"tc":"b","gears":[30,90],"pedal":25}')).toEqual({tc:"b",gears:[30,90],pedal:25});
  expect(readControls('{"gears":[-1]}')).toBeUndefined();
  expect(pedalCurve(25).filter(([x])=>x%50===0)).toEqual([[0,0],[50,25],[100,100]]);
});

test("aid setup is scoped to its source and restores only supported values",()=>{
  const edited = {tc:"a",tcOff:true,tcSetup:{hz:135,minimum:20,slip:.08},absSetup:{hz:220,slip:.115}} as const;
  expect(readControls(JSON.stringify(edited))).toEqual(edited);
  expect(readControls('{"absSetup":{"minimum":20}}')).toBeUndefined();
  expect(readControls('{"tcSetup":{"hz":0}}')).toBeUndefined();
  expect(readControls('{"absSetup":{"slip":11.5}}')).toBeUndefined();
  const donor = {...motor,tc:{hz:150,slip:.1,minimum:40}};
  expect(motorControls(edited,"b",donor)).toEqual({tc:"b",absSetup:edited.absSetup});
});

test("standalone aids reopen and keep their settings on an engine swap",()=>{
  const edited = {tc:true,tcSetup:{minimum:10},abs:true,absOff:true} as const;
  expect(readControls(JSON.stringify(edited))).toEqual(edited);
  expect(readControls('{"tc":false}')).toBeUndefined();
  expect(motorControls(edited,"b",{...motor,tc:{hz:135,slip:.1,minimum:50}})).toEqual(edited);
});
