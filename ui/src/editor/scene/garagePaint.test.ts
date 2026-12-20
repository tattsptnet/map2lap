import {expect, test} from "bun:test";
import {asHex, asHsv, changeCoats, fittedCoats, readPaint, fromHsv, inRange, layersOf, panelParts, paintValues, presets, savedCoats,
  separateCoats, type Finish, type PaintRegion} from "./garagePaint";

const blue: Finish = {...presets.metallic, color: "#3760BF"};
const white: Finish = {...presets.satin, color: "#FFFFFF"};

test("precision colours survive HSV and RGB editing, including black, white and primaries", () => {
  for (const hex of ["#000000", "#FFFFFF", "#2B0037", "#0064F2", "#42AB3C", "#FE08D3", "#FFEB01", "#0000FF"]) {
    expect(fromHsv(...asHsv(hex))).toBe(hex);
  }
  expect(asHex([256, -8, 217])).toBe("#FF00D9");
  expect(inRange(51, 0, 100)).toBe(51);
});

test("saved colours include the finish and only known controls survive", () => {
  expect(savedCoats("not json")).toEqual([]);
  expect(savedCoats(JSON.stringify([blue, {...white, metal: -1}, null, {color: "red"}, white]))).toEqual([blue, white]);
  expect(paintValues(presets.matte).roughness).toBeGreaterThan(paintValues(presets.gloss).roughness);
});

test("group coats form nonoverlapping layers in the order of the car's paint regions", () => {
  expect(layersOf({0: blue, 6: white, 8: {...blue}})).toEqual([{coat: blue, ids: [0, 8]}, {coat: white, ids: [6]}]);
});

test("fitted paint follows the local piece even when another rim shifts the scene indices", () => {
  const wheel: PaintRegion = {piece:0, zone:"rims", corner:"RF", material:1};
  const face = {...wheel, fitted:{index:0, revision:"r"}};
  const hub = {...wheel, fitted:{index:1, revision:"r"}};
  const regions = [wheel, face, hub];
  const coats = fittedCoats(regions, {0:blue}, {});
  expect(coats).toEqual({0:blue, 1:blue, 2:blue});
  const {stock, rimPaint} = separateCoats(regions, [2], {...coats, 2:white}, {});
  expect(stock).toEqual({0:blue});
  expect(fittedCoats([wheel, {...face, corner:"LF"}, face, hub], stock, rimPaint)).toEqual({0:blue, 2:blue, 3:white});
  expect(fittedCoats([wheel], stock, rimPaint)).toEqual(stock);
});

test("a standalone centre cap survives reload and enforces the manual diameter range", () => {
  const restore = (diameter: number) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[],
    caps:{LF:{symbol:"star", color:"#012345", diameter}}}), "g", 2, "red", ["red"]);
  for (const mm of [0,20,120]) expect(restore(mm)?.caps.LF?.diameter).toBe(mm);
  for (const mm of [-1,19,80.5,121]) expect(restore(mm)).toBeNull();
});

test("a finish change keeps different panel colours and leaves the other surfaces alone", () => {
  const source = {1: blue, 3: white};
  const updated = changeCoats(source, [0, 1], () => white, presets.matte);
  expect(updated[1]).toEqual({...blue, ...presets.matte});
  expect(updated[0]).toEqual({...white, ...presets.matte});
  expect(updated[3]).toEqual(white);
  expect(changeCoats(updated, [0, 1], () => white)).toEqual({3: white});
  expect(source[1]).toEqual(blue);
});

test("sidewall-only drafts keep their base skin and reject invalid wheel controls", () => {
  const design = {style:"race", stripe:"#FFCC00", ink:"#FFFFFF", text:"APEX", symbol:"star", repeat:3, width:12} as const;
  const restore = (sidewalls: object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[], sidewalls}),
    "g", 2, "blue", ["red","blue"]);
  expect(restore({LF: design})?.sidewalls).toEqual({LF:design});
  for (const style of ["redline", "goldline"]) {
    expect(restore({LF: {...design, style}})?.sidewalls.LF).toEqual({...design, style:"pinstripe"});
  }
  expect(restore({LF: design})?.skin).toBe("red");
  expect(restore({LF: {...design,repeat:5}})).toBeNull();
  expect(restore({LF: {...design,letterHeight:151}})).toBeNull();
  expect(restore({LF: {...design,letterSpacing:-11}})).toBeNull();
  expect(restore({xx: design})).toBeNull();
});

test("catalogue symbols keep independent placement and ink and reject invalid image references", () => {
  const design = {style:"race", stripe:"#FFCC00", ink:"#FFFFFF", text:"APEX", symbol:"flag-at", repeat:3, width:12,
    rotation:45, symbolSize:125, position:"after", symbolInk:"#9FBB22"} as const;
  const restore = (edits: object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[],
    sidewalls:{RF:{...design,...edits}}}), "g", 2, "blue", ["red","blue"]);
  expect(restore({})?.sidewalls.RF).toEqual(design);
  for (const change of [{symbol:"flag-../private"}, {symbol:"upload",image:"https://bad"}, {rotation:190},
    {symbolInk:"invalid"}, {symbolSize:0}, {position:"above"}]) expect(restore(change)).toBeNull();
});

test("only the old default cap colour follows the rim when reopening saved designs", () => {
  const cap = {symbol:"none", color:"#20252C", diameter:0};
  const paint = readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[],
    caps:{LF:cap, RF:{...cap,color:"#ABCDEF"}, RR:{...cap,matchRim:false}}}), "g", 2, "red", ["red"]);
  expect(paint?.caps.LF?.matchRim).toBe(true);
  expect(paint?.caps.RF?.matchRim).toBeFalsy();
  expect(paint?.caps.RR?.matchRim).toBe(false);
});

test("size alone survives a reload, with axle pairs only", () => {
  const size = {rim:1, width:10, diameter:0, offset:-5};
  const restore = (sizes: object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[], sizes}),
    "g", 2, "red", ["red"]);
  expect(restore({F:size})?.sizes).toEqual({F:size});
  expect(restore({RF:size})).toBeNull();
  expect(restore({R:{...size,rim:1.5}})).toBeNull();
});

test("tread-only and compound-zero drafts survive reloading and reject unknown options", () => {
  const draft = (extra: object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[], ...extra}), "g", 1, "red", ["red"]);
  expect(draft({compound:0})?.compound).toBe(0);
  expect(draft({treadSources:{LF:"car_b"}})?.treads).toEqual({LF:"car_b"});
  expect(draft({compound:-1})).toBeNull();
  expect(draft({treadSources:{ZZ:"car_b"}})).toBeNull();
  expect(draft({treadSources:{LF:""}})).toBeNull();
});

test("foreign tyre choices keep the source car and an integer pair index", () => {
  const draft = (compound: object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[], compound}),"g",1,"red",["red"]);
  const source = {model:"donor",index:0};
  expect(draft(source)?.compound).toEqual(source);
  expect(draft({model:"",index:1})).toBeNull();
  expect(draft({model:"donor",index:-1})).toBeNull();
});

test("brake-only drafts keep both the full set and separate corner colours", () => {
  const restore = (brakes:object) => readPaint(JSON.stringify({version:1, geometry:"g", skin:"red", layers:[], brakes}),
    "g", 2, "red", ["red"]);
  const set = {source:"tourer",discs:{LF:"#343840"},calipers:{RR:"#CA1325"}};
  expect(restore(set)?.brakes).toEqual(set);
  for (const bad of [{calipers:{LF:"red"}},{discs:{xx:"#343840"}},{source:42},{torque:1000}])
    expect(restore(bad)).toBeNull();
});

test("body panels keep large surfaces separate and group fasteners without changing paint IDs", () => {
  const regions = [.03,.8,.02,1.3,.7,.04].map(span=>({span,material:0,piece:0,zone:"rear_wing" as const}));
  expect(panelParts([0,1,2,3,4,5],regions)).toEqual({large:[3,1,4],small:[0,2,5]});
  expect(panelParts([1,0,3],regions)).toEqual({large:[3,1,0],small:[]});
});

test("grille slats can be selected as a set without either surround", () => {
  const regions = [.41,.12,.15,.41,.13,.14].map((span,piece):PaintRegion=>({
    zone:"grille", material:3, piece, span, slat:span<.2,
  }));
  expect(panelParts(regions.map(r=>r.piece),regions)).toEqual({large:[0,3], small:[1,2,4,5]});
});

test("older coats extend across new panel seams until the first independent edit", () => {
  const regions: PaintRegion[] = [{piece:0,zone:"body",material:0}, {piece:0,zone:"body",material:0,parent:0}];
  const draft = {version:1,geometry:"car",layers:layersOf({0:blue})};
  const load = (data:object) => readPaint(JSON.stringify(data),"car",2,"red",["red"],regions)?.coats;
  expect(load(draft)).toEqual({0:blue,1:blue});
  expect(load({...draft,panelVersion:1})).toEqual({0:blue});
});
