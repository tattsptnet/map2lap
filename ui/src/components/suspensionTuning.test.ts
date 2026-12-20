import {expect,test} from "bun:test";
import {autoTune,readRates} from "./suspensionTuning";
import {emptyRates} from "./GarageRates";

const row={rate:20,steps:[],central:false,auxiliary:false,progressive:0};
const span={min:10,max:50,street:15,sport:20,race:40};
const car={...row,tuning:{SPRING_RATE:span},dampers:{DAMP_BUMP:{rate:1000,steps:[]}}};
const kit={...car,tuning:{SPRING_RATE:span,DAMP_BUMP:{min:0,max:2000,street:750,sport:1000,race:1400}}};
const sets={car:{F:car,R:car},kit:{F:kit,R:kit}};

test("tuning one axle keeps individual sources, compensates scaled dampers once and leaves the other axle intact",()=>{
  const rates={...emptyRates,dampers:{F:{source:"kit"}},springs:{R:{source:"car",tune:{SPRING_RATE:.25}}}};
  const next=autoTune(sets,"car",rates,["F"],"race");
  expect(next.springs.R).toEqual(rates.springs.R);
  expect(next.springs.F).toEqual({source:"car",tune:{SPRING_RATE:.75}});
  expect(next.dampers.F?.source).toBe("kit");
  expect(next.dampers.F!.tune!.DAMP_BUMP!*2000*Math.sqrt(2)).toBeCloseTo(1400);
  expect(autoTune(sets,"car",next,["F"],"race")).toEqual(next);
  expect(readRates(JSON.stringify(next.springs),"springs")).toEqual(next.springs);
});

test("saved AC clicks coexist with manual adjustments on other fields",()=>{
  const mixed={R:{source:"kit",steps:{DAMP_BUMP:1},tune:{DAMP_REBOUND:.4}}};
  expect(readRates(JSON.stringify(mixed),"dampers")).toEqual(mixed);
});
