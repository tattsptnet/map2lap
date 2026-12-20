import {expect, test} from "bun:test";
import {tuneGearing, type GearingInput} from "./gearTune";

const ratios = [2.8461,2.0625,1.8235,1.6111,1.4736,1.32,1.2083];
const swap:GearingInput = {
  ratios,original:ratios,final:6.2,diameter:744,mass:1571,frontShare:.5,drive:"RWD",grip:[1.8,1.8],
  launch:[4300,4900],idle:4000,limiter:18800,up:18500,down:9000,upMs:15,inertia:.04,clutch:700,
  torque:[[0,100],[4000,98],[5000,113],[6000,121],[7000,198],[8000,265],[9000,309],
    [10000,307],[12000,302],[15000,298],[18000,293],[18500,291],[18800,290]],
};

test("a high-rev engine in a heavy car gets a shorter launch and usable following gears",()=>{
  const result=tuneGearing(swap)!;
  expect(result.ratios[0]).toBeGreaterThan(3.5);
  expect(result.ratios[1]).toBeGreaterThan(2.0625);
  expect(result.ratios.at(-1)).toBe(ratios.at(-1)!);
  expect(result.ratios.length).toBe(ratios.length);
  for (const [i,r] of result.ratios.entries()) if (i) {
    expect(r).toBeLessThan(result.ratios[i-1]);
    expect(18500*r/result.ratios[i-1]).toBeGreaterThan(9000);
  }
  expect(tuneGearing({...swap,ratios:result.ratios})).toBeUndefined();
  expect(ratios[0]).toBe(2.8461);
});

test("the acceleration comparison preserves upper gears it cannot evaluate, including manual edits",()=>{
  const edited=[...ratios.slice(0,4),1.49,1.3,1.195];
  const result=tuneGearing({...swap,ratios:edited})!;
  expect(result.ratios.slice(3)).toEqual(edited.slice(3));
});

test("a tall launch that changes how many gears are reached settles in one pass",()=>{
  const original=[4.11,2.315,1.542,1.179,1,.846];
  const converted:GearingInput={...swap,ratios:original,original,final:3.154,diameter:494,mass:545,frontShare:.4,
    grip:[1.3,1.3],launch:[1200,1800],idle:900,limiter:7200,up:7000,down:3000,upMs:250,inertia:.178,
    torque:[[0,100],[1500,208],[1750,242],[4500,243],[5500,208],[7000,159]]};
  const proposed=tuneGearing(converted)!;
  expect(proposed.ratios[0]).toBeLessThan(original[0]);
  expect(tuneGearing({...converted,...proposed})).toBeUndefined();
});

test("stock and manually shifted sets can be tuned, even with no automatic shift data",()=>{
  const stock:GearingInput = {...swap,ratios:[2,1.6,1.2,1],original:[2,1.6,1.2,1],launch:undefined,
    idle:900,limiter:7000,up:undefined,down:undefined,upMs:250,diameter:620,final:3.6,
    torque:[[0,50],[1000,90],[3000,165],[5000,195],[7000,160]]};
  const proposed=tuneGearing(stock)!;
  expect(proposed.ratios[0]).toBeGreaterThan(2);
  expect(tuneGearing({...stock,up:stock.limiter})).toEqual(proposed);
});

test("wheel size, traction, mass and per-gear torque caps inform the recommendation",()=>{
  const first=(x:Partial<GearingInput>)=>tuneGearing({...swap,...x})?.ratios[0] ?? ratios[0];
  expect(first({mass:545,frontShare:.4,diameter:494})).toBeLessThan(first({}));
  expect(first({mass:605})).toBeLessThan(first({}));
  expect(first({diameter:494})).toBeLessThan(first({}));
  expect(first({grip:[1,1]})).toBeLessThan(first({}));
  expect(first({tyreSetup:{R:{DX_REF:1}}})).toBe(first({grip:[1,1]}));
  expect(first({tyreSetup:{F:{DX_REF:1},R:{DY_REF:1}}})).toBe(first({}));
  expect(first({limits:[45,100,100,100,100,100,100]})).not.toBe(first({}));
});

test("incomplete inputs, unusable shifts and already traction-limited setups keep their gears",()=>{
  for (const patch of [{ratios:[1],original:[1]},{diameter:0},{mass:NaN},{torque:[]},
    {down:18500},{grip:[.01,.01] as [number,number]},{up:3000},{final:0}]) {
    expect(tuneGearing({...swap,...patch})).toBeUndefined();
  }
});
