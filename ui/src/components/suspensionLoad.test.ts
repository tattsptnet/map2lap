import {expect, test} from "bun:test";
import {damperScale, loadCase} from "./suspensionLoad";

test("damper preview matches the selected wheel or heave rate",()=>{
  expect(damperScale(25,21)).toBeCloseTo(Math.sqrt(25/21));
  expect(damperScale(90,80)).toBeCloseTo(Math.sqrt(90/80));
  expect(damperScale(0,0)).toEqual(1);
});

test("one extra static load compresses both the spring and any engaged stop",()=>{
  const setup = {mass:200,stock:20,rate:20,packer:75,stop:40,compression:110};
  const result = loadCase(setup,0)!;
  expect(result.drop).toBeCloseTo(0);
  expect(result.rest).toBeCloseTo(981/20);
  expect(loadCase(setup,-80)!.rest).toBeCloseTo(30);
  expect(result.bump).toBeCloseTo(75+(1962-75*20)/60-981/20);
  expect(result.limited).toBe(false);
  const low = loadCase(setup,-40)!;
  expect(low.limited).toBe(true);
  expect(low.bump).toBeCloseTo(70-981/20);
  expect(loadCase({...setup,rate:40},0)!.drop).toBeCloseTo(-981/40);
  expect(loadCase({...setup,mass:0},0)).toBeUndefined();
});

test("excessive lift warns about rebound and impossible compression stays finite",()=>{
  const setup = {mass:200,stock:20,rate:20,compression:60,rebound:0};
  expect(loadCase(setup,60)!.overextended).toBe(true);
  const result = loadCase(setup,-80)!;
  expect(result.limited).toBe(true);
  expect(result.bump).toBe(0);
});
