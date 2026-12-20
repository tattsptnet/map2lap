import {expect, test} from "bun:test";
import * as THREE from "three";
import {WheelSizing, fitWidths, validSizes, sizeRange, measureWheels, clearance, originalSize, tyreLabel} from "./garageSize";
import type {Wheel} from "./raceCarAssets";

const size = {diameter:630, width:225, rim:17, lip:.22, radius:.315, span:.225, centre:-.8};
const wheel: Wheel = {corner:"LF", pivot:[-.8,.2,0], radius:.315, size};

test("rim and rubber share the bead, with an independent rolling diameter and a reversible preview", () => {
  const shape = () => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position",new THREE.Float32BufferAttribute([-.9,.42,0,-.8,.515,0],3));
    g.setAttribute("normal",new THREE.Float32BufferAttribute([1,0,0,0,1,0],3));
    return g;
  };
  const sizing = new WheelSizing(), rubber = shape(), rim = shape();
  sizing.add(rubber, wheel, true);
  sizing.add(rim, wheel, false);
  const changes = {F:{...originalSize,rim:1,offset:-10}};
  sizing.apply(changes);
  sizing.apply(changes);
  expect(rubber.attributes.position.getY(0)).toBeCloseTo(.4327);
  expect(rim.attributes.position.getY(0)).toBeCloseTo(.4327);
  expect(rubber.attributes.position.getY(1)).toBeCloseTo(.515);
  expect(rim.attributes.position.getX(0)).toBeCloseTo(-.91);
  sizing.apply({});
  expect(rubber.attributes.position.getY(0)).toBeCloseTo(.42);
  expect(rim.attributes.position.getX(0)).toBeCloseTo(-.9);
});

test("tyre label changes automatically and nearby body samples warn when the wheel grows", () => {
  expect(tyreLabel(size, originalSize)).toBe("225/44 R17");
  expect(tyreLabel(size, {...originalSize,rim:1})).toBe("225/38 R18");
  expect(clearance(size, originalSize)).toBeUndefined();
  const measured = {...size, samples:[0,.335]};
  expect(clearance(measured, originalSize)).toBeCloseTo(20);
  expect(clearance(measured, {...originalSize,diameter:50})).toBeLessThan(0);
});

test("the sidewall stays outside the rim after increasing diameter and then reducing it again", () => {
  const change = {...originalSize, rim:4, diameter:50};
  const thin = {...size, lip:.28};
  const {min} = sizeRange("diameter",[thin],change);
  expect(min).toBeGreaterThan(0);
  expect(thin.radius+min/2000).toBeGreaterThan(thin.lip+change.rim*.0127);
});

test("a rotating brake disc can limit a smaller rim even when the body is clear", () => {
  const body = new THREE.BufferGeometry(), brake = new THREE.BufferGeometry();
  body.setAttribute("position",new THREE.Float32BufferAttribute([-.8,.58,0],3));
  brake.setAttribute("position",new THREE.Float32BufferAttribute([-.8,.39,0],3));
  const measured = {...size};
  const hub = {...wheel,size:measured};
  measureWheels([{geometry:body},{geometry:brake,wheel:hub,pieces:[[3,"brakes","shape"]]}]);
  expect(clearance(measured,originalSize)).toBeCloseTo(30);
  expect(clearance(measured,{...originalSize,rim:-3})).toBeLessThan(0);
});

test("offset and width move both beads while the hub, brake-facing spokes and cap stay seated", () => {
  for (const sign of [-1,1]) {
    const centre = sign*.8;
    const hub: Wheel = {...wheel, corner:sign<0?"LF":"RF", size:{...size,centre,guard:.17}};
    const rim = new THREE.BufferGeometry();
    const x = centre+sign*.08;
    rim.setAttribute("position",new THREE.Float32BufferAttribute([x,.2,0,x,.36,0,x,.39,0,x,.42,0],3));
    rim.setAttribute("normal",new THREE.Float32BufferAttribute([sign,0,0,sign,0,0,sign,0,0,sign,0,0],3));
    const rubber = rim.clone(), donor = new THREE.Mesh(rim.clone());
    const caps = new THREE.Group(), cap = new THREE.Mesh();
    cap.name = hub.corner;
    cap.position.x = x;
    caps.add(cap);
    const sizing = new WheelSizing();
    sizing.add(rim,hub,false);
    sizing.add(rubber,hub,true);
    sizing.replace([{mesh:donor,corner:hub.corner}]);
    for (const offset of [60,-60,0]) {
      sizing.apply({F:{...originalSize,width:20,offset}});
      sizing.caps(caps);
      expect(cap.position.x).toBeCloseTo(x);
      expect(cap.scale.z).toBe(1);
      const bead = x+sign*(.08*.02/size.span-offset/1000);
      expect(rubber.attributes.position.getX(3)).toBeCloseTo(bead);
      for (const g of [rim,donor.geometry]) {
        const {position,normal} = g.attributes;
        expect(position.getX(0)).toBeCloseTo(x);
        expect(position.getX(1)).toBeCloseTo(x);
        expect(position.getX(3)).toBeCloseTo(bead);
        expect(position.getX(2)).toBeGreaterThan(Math.min(x,bead));
        expect(position.getX(2)).toBeLessThan(Math.max(x,bead));
        expect(Math.sign(normal.getY(2))).toBe(Math.sign(sign*(x-bead)));
        expect(Math.hypot(normal.getX(2),normal.getY(2))).toBeCloseTo(1);
      }
    }
  }
});

test("a saved diameter is applied when the tyre loads after the settings",()=>{
  const sizing=new WheelSizing(), tyre=new THREE.BufferGeometry();
  tyre.setAttribute("position",new THREE.Float32BufferAttribute([-.8,.515,0],3));
  tyre.setAttribute("normal",new THREE.Float32BufferAttribute([0,1,0],3));
  const setup={F:{...originalSize,diameter:60}};
  sizing.apply(setup);
  sizing.add(tyre,wheel,true);
  expect(tyre.attributes.position.getY(0)).toBeCloseTo(.545,5);
  sizing.apply({});
  expect(tyre.attributes.position.getY(0)).toBeCloseTo(.515,5);
});

test("width ends at 445 mm even for narrow tyres and non-standard factory widths", () => {
  for (const width of [135,210,345,355,432]) {
    const {min,max,step} = sizeRange("width",[{...size,width}],originalSize);
    expect(width+max).toBe(445);
    expect((max-min)%step).toBe(0);
    expect(validSizes({F:{...originalSize,width:max}})).toBe(true);
    expect(step).toBe(width%5 ? 1 : 5);
  }
  expect(validSizes({R:{...originalSize,width:-101}})).toBe(false);
  expect(validSizes({F:{...originalSize,width:445}})).toBe(false);
});

test("a wider local compound limits only the edited axle above 445 and leaves the saved edit intact",()=>{
  const sizes={F:{...originalSize,width:235,rim:1},R:{...originalSize,width:20}};
  const fitted=fitWidths(sizes,{F:{width:230},R:{width:260}});
  expect(fitted.F).toEqual({...sizes.F,width:215});
  expect(fitted.R).toEqual(sizes.R);
  expect(sizes.F.width).toBe(235);
});
