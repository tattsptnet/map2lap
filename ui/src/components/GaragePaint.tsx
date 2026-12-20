import {useCallback, useEffect, useMemo, useState} from "react";
import {get} from "../api";
import {useStored} from "../hooks/useStored";
import type {Appearance, Compound} from "../editor/scene/garage";
import {names, type Assignments, type Role} from "../editor/scene/garageLayout";
import {panelParts, changeCoats, fittedCoats, matchedCaps, separateCoats, layersOf, presets, readPaint, savedCoats,
  type TyreSetup, type PaintPick, type BrakePart, type Brakes, type Treads, type Coats, type Corner, type Cap, type Caps, type RimPaint, type Rims, type Sidewall, type Sidewalls, type Finish, type PaintRegion, type PaintZone} from "../editor/scene/garagePaint";
import {bodyTools, GarageBodyDecals, useDecalTool} from "./GarageBodyDecals";
import {GarageHardware, type HardwareProps} from "./GarageHardware";
import {GarageBrakes} from "./GarageBrakes";
import {GarageSource} from "./GarageSource";
import {GarageTyres} from "./GarageTyres";
import {GarageSize} from "./GarageSize";
import {fitWidths, type Axle, type Sizes, type SizeChange} from "../editor/scene/garageSize";
import {GarageColour} from "./GarageColour";
import {GarageCap, GarageSidewall} from "./GarageSidewall";
import {OptionSwitch} from "./OptionSwitch";
import styles from "./GaragePaint.module.css";

const labels = {...names, front_mesh: "Front mesh", rear_mesh: "Rear mesh", body: "Bodywork", carbon: "Carbon", grille: "Grille", trunk: "Boot lid", roof: "Roof", mirrors: "Mirror caps", all: "Whole body"};
function panelLabel(zone: PaintZone | "all") {
  if (zone.startsWith("trim:")) {
    const role = zone.slice(5) as Role;
    if (role==="suspension") return "Suspension trim";
    return role === "body" ? "Exterior trim" : order.includes(role) ? names[role]+" trim" : names[role];
  }
  return labels[zone as keyof typeof labels];
}
const order: PaintZone[] = ["body", "carbon", "grille", "front_mesh", "rear_mesh", "hood", "roof", "door_l", "door_r", "trunk", "front_bumper", "rear_bumper",
  "skirts", "fenders", "mirrors", "rims", "tyres", "splitter", "diffuser", "front_wing", "rear_wing"];
const finishes = {solid: "Solid", gloss: "Gloss", satin: "Satin", matte: "Matte", metallic: "Metallic"};
const knobs = {gloss: "Gloss", metal: "Metallic amount", flakes: "Flake size", clear: "Clear coat"};
const wheels = {all: "All wheels", LF: "Front left", RF: "Front right", LR: "Rear left", RR: "Rear right", other: "Other"};
const areas = {main: "Rim", hub: "Hub", outer: "Outer rim"};
type Wheel = keyof typeof wheels;
type Choice = PaintZone | "all" | number | {zone: PaintZone; small?:boolean; wheel?: Wheel; braking?: boolean; treading?: boolean; printing?: boolean; capping?: boolean; sizing?: boolean};

/** Count each wheel once, even when a model supports only some surfaces on that wheel. Pure. */
function wheelGroups(rims: number[], tyres: number[], regions: PaintRegion[]) {
  const wheelIds = [...rims, ...tyres];
  const cornerOf = (id: number) => regions[id].corner ?? "other";
  const byWheel = new Set<Wheel>(wheelIds.map(cornerOf));
  const count = byWheel.size - Number(byWheel.has("other"));
  const label = count + (count === 1 ? " wheel" : " wheels") + (byWheel.has("other") ? " + other" : "");
  const available = (ids: number[]) => new Set<Wheel>(ids.length ? ["all", ...ids.map(cornerOf)] : []);
  const surfaces = {rims: available(rims), tyres: available(tyres),
    tread: available(tyres.filter(id => regions[id].corner && regions[id].tread)),
    sidewall: available(tyres.filter(id => regions[id].corner && regions[id].sidewall))};
  return {wheelIds, cornerOf, byWheel: count ? byWheel : undefined, wheelLabel: count ? label : undefined, surfaces};
}

/** Expand a paint selection into the original region IDs, including manual assignments. Pure. */
function selection(choice: Choice, zones: PaintZone[], groups: Map<PaintZone | "all", number[]>, regions: PaintRegion[]) {
  // Two legacy IDs can now describe a single continuous roof sheet.
  if (typeof choice === "number") choice = Math.max(choice, regions[choice]?.peer ?? choice);
  const key = typeof choice === "number" ? zones[choice] : typeof choice === "object" ? choice.zone : choice;
  // A Wheels click can arrive before the first mesh report. Resolve it against the loaded car.
  const zone = groups.has(key) || (regions===pendingRegions && key==="tyres") ? key :
    key==="tyres" && groups.has("rims") ? "rims" : groups.keys().next().value ?? "all";
  const group = groups.get(zone) ?? [];
  const picked = typeof choice === "number" && group.includes(choice) ? choice : undefined;
  const {wheelIds, cornerOf, byWheel, wheelLabel, surfaces} =
    wheelGroups(groups.get("rims") ?? [], groups.get("tyres") ?? [], regions);
  const wheelZone = zone === "rims" || zone === "tyres" ? zone : undefined;
  const corner = typeof choice === "object" ? choice.wheel ?? "all" : picked != null ? cornerOf(picked) : "all";
  const wheel = wheelZone && byWheel && surfaces[wheelZone].has(corner) ? corner : "all";
  const members = wheel === "all" ? group : group.filter(id => cornerOf(id) === wheel);
  const braking = !!wheelZone && typeof choice === "object" && !!choice.braking;
  const sizing = !!wheelZone && typeof choice === "object" && !!choice.sizing;
  const capping = zone === "rims" && typeof choice === "object" && !!choice.capping;
  // Opening Wheels starts on Tread. Picking the rubber in 3D still opens its paint.
  const treading = zone === "tyres" && surfaces.tread.has(wheel) &&
    (typeof choice === "string" || (typeof choice === "object" && !!choice.treading));
  const printing = zone === "tyres" && surfaces.sidewall.has(wheel) && typeof choice === "object" && !!choice.printing;
  // A tyre can have separate tread and sidewall meshes. Pick the entire rubber on that wheel.
  const single = zone === "tyres" && wheel !== "other" && byWheel ? undefined : picked;
  const small = typeof choice === "object" && choice.small && !wheelZone ? panelParts(members,regions).small : [];
  const selected = single != null ? [single] : small.length ? small : members;
  const ids = selected.flatMap(id => regions[id].peer == null ? [id] : [id,regions[id].peer]);
  const area = zone === "rims" && single != null ? regions[single].area : undefined;
  const detail = single != null && members.length > 1
    ? (area ? areas[area]+" · " : "")+"Piece "+(members.indexOf(single)+1) : "";
  const label = zone === "tyres" ? printing ? "Sidewall" : "Rubber" : panelLabel(zone);
  const title = wheelZone && byWheel ? label+" · "+wheels[wheel] : label;
  const focus = choice !== "all" && wheelZone ? ids : null;
  return {zone, single, smallGroup:!!small.length, members, wheelIds, wheelLabel, byWheel: wheelZone ? byWheel : undefined, wheelZone, wheel,
    ids, focus, surfaces, treading, printing, capping, sizing, braking,
    title: detail ? title+" · "+detail : title};
}

const pendingRegions: PaintRegion[] = [];
const originalPaint: Coats = {};
const originalTreads: Treads = {};
const originalWalls: Sidewalls = {};
const originalRims: Rims = {};
const originalSizes: Sizes = {};
const originalCaps: Caps = {};
const originalRimPaint: RimPaint = {};

/** Replace the donor on just the selected wheels. An empty model restores stock. Pure. */
function withSource(sources: Rims | Treads, corners: Corner[], model: string) {
  const next = {...sources};
  for (const corner of corners) {
    if (model) next[corner] = model;
    else delete next[corner];
  }
  return next;
}

export function useGaragePaint(car: string, info: Appearance | undefined, assignments: Assignments, edited: () => void,
                               storageKey = "map2lap.paint."+car, initial = "") {
  const geometry = info?.geometry ?? "";
  const [regions, report] = useState<PaintRegion[]>(pendingRegions);
  const [raw, save] = useStored<string>(storageKey, initial);
  // Only wheel picks and explicit wheel controls request a close-up.
  const [request, setChoice] = useState<{choice: Choice; keepView?: boolean; viewAxle?: Axle}>({choice: "all"});
  const [preview, setPreview] = useState<{rims?: Rims; treads?: Treads; treadSource?:string}>();
  const [brakePreview, previewBrakes] = useState<string>();
  const [brakePart, selectBrake] = useState<BrakePart>("calipers");
  const [hideRims, setHideRims] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [miss, showMiss] = useState(false);
  const stockCount = useMemo(() => regions.filter(r => !r.fitted).length, [regions]);
  const draft = useMemo(() => info && readPaint(raw, info.geometry, stockCount, info.skin, info.skins, regions),
    [raw, info, stockCount, regions]);
  const active = draft?.active && draft.skin === info?.skin && regions.length ? draft : null;
  const savedPaint = useMemo(() => initial && info && stockCount ?
    readPaint(initial,info.geometry,stockCount,info.skin,info.skins,regions) : null,[initial,info,stockCount,regions]);
  const stock = useMemo(() => {
    const saved = active?.coats ?? originalPaint;
    // Drafts from before solid panel detection can have colour hidden under
    // an opaque mask. An explicit opt-out must survive later edits and reloads.
    let result = saved;
    for (const [id,coat] of Object.entries(saved)) {
      const region = regions[Number(id)];
      if (coat.cover != null || !region?.solid || !info?.materials[region.material]?.embeddedMask) continue;
      if (result === saved) result = {...saved};
      result[Number(id)] = {...coat, cover:true};
    }
    return result;
  }, [active,regions,info]);
  const caps = active?.caps ?? originalCaps;
  const rimPaint = active?.rimPaint ?? originalRimPaint;
  const coats = useMemo(() => fittedCoats(regions, stock, rimPaint), [regions, stock, rimPaint]);
  const treads = active?.treads ?? originalTreads;
  const compound = typeof active?.compound === "number" && !info?.compounds?.[active.compound] ? undefined : active?.compound;
  const tyreSetup = active?.tyreSetup;
  const localIndex = typeof compound === "number" ? compound : info?.compound;
  const nominal = localIndex != null ? info?.compounds?.[localIndex]?.sizes : undefined;
  const sizes = useMemo(()=>fitWidths(active?.sizes ?? originalSizes,nominal),[active?.sizes,nominal]);
  const decals = active?.decals;
  const sidewalls = active?.sidewalls ?? originalWalls;
  const rims = active?.rims ?? originalRims;
  const zones = useMemo(() => regions.map(({piece, zone, fitted, tint, hardware}) => {
    if (zone === "suspension") return hardware ? zone : "trim:suspension";
    if (tint) return zone.startsWith("trim:") && assignments[piece] ? `trim:${assignments[piece]}` as const : zone;
    if (fitted || zone === "grille" || zone === "carbon") return zone;
    const override = assignments[piece];
    return override && order.includes(override) ? override : zone;
  }), [regions, assignments]);
  const groups = useMemo(() => {
    const table = new Map<PaintZone | "all", number[]>();
    const fitted = new Set(regions.filter(r => r.fitted).map(r => r.corner));
    const body: number[] = [];
    const byZone = new Map<PaintZone,number[]>();
    zones.forEach((zone,i) => {
      if ((regions[i].peer ?? i) > i) return;
      if (zone === "rims" && !regions[i].fitted && fitted.has(regions[i].corner)) return;
      if (!regions[i].tint && !zone.startsWith("trim:") && !["rims","tyres","carbon","grille","suspension"].includes(zone)) body.push(i);
      if (!byZone.has(zone)) byZone.set(zone,[]);
      byZone.get(zone)!.push(i);
    });
    if (body.length) table.set("all",body);
    for (const zone of order) {
      if (zone !== "rims" && zone !== "tyres" && byZone.has(zone)) table.set(zone,byZone.get(zone)!);
    }
    if (byZone.has("suspension")) table.set("suspension",byZone.get("suspension")!);
    for (const [zone,ids] of byZone) if (zone.startsWith("trim:")) table.set(zone,ids);
    for (const zone of ["tyres","rims"] as const) if (byZone.has(zone)) table.set(zone,byZone.get(zone)!);
    return table;
  }, [zones, regions]);
  const displayedCaps = useMemo(() => matchedCaps(caps, groups.get("rims") ?? [], regions, coats, info?.materials ?? []),
    [caps, groups, regions, coats, info]);
  const pick = useCallback((id?: PaintPick) => {
    showMiss(id == null);
    if (id == null) return;
    setPlaying(false);
    if (typeof id === "object") {
      selectBrake(id.brake);
      setHideRims(false);
      const zone = groups.get("rims")?.some(i=>regions[i].corner===id.corner) ? "rims" : "tyres";
      setChoice({choice:{zone, wheel:id.corner, braking:true}, keepView:true});
    } else if (typeof id === "string") setChoice({choice:{zone:"rims", wheel:id, capping:true}});
    else setChoice({choice:id,keepView:!regions[id].corner || (zones[id] !== "rims" && zones[id] !== "tyres")});
  }, [groups,regions,zones]);
  const target = useMemo(() => selection(request.choice, zones, groups, regions), [request, zones, groups, regions]);
  const previewIds = useCallback((id: number) => regions[id].hardware ? [id] : selection(id, zones, groups, regions).ids, [zones, groups, regions]);
  const focus = useMemo(() => {
    if (!request.viewAxle) return target.focus;
    const axle = request.viewAxle;
    return target.wheelIds.filter(id => regions[id].corner?.[1] === axle);
  }, [regions, request, target]);
  const {ids} = target;
  const current = coats[ids[0]];
  const mixed = ids.some(id => JSON.stringify(coats[id]) !== JSON.stringify(current));
  function original(id: number): Finish {
    const region = regions[id], material = info?.materials[region?.material];
    if (region?.solid && material?.embeddedMask)
      return {...(region.zone === "grille" ? presets.satin : presets.gloss), color:region.solid, cover:true};
    const color = region?.fitted?.color ?? material?.baseColor ?? "#929E9D";
    if (region?.tint || zones[id] === "grille") return {...presets.satin, color, cover:true};
    if (zones[id] === "tyres") return {...presets.matte, color};
    if (zones[id] === "rims") return {...presets.gloss, color, cover: true};
    return {...presets.gloss, color};
  }
  const coat = current ?? original(ids[0]);
  const corners = [...new Set(ids.flatMap(id => {
    const {corner, sidewall} = regions[id];
    return target.zone === "tyres" && corner && sidewall ? [corner] : [];
  }))];
  const rimCorners = [...new Set(target.members.flatMap(id => regions[id].zone === "rims" && regions[id].corner
    ? [regions[id].corner] : []))];
  const selectedDesigns = new Set(rimCorners.map(c => rims[c] ?? ""));
  const rimDesign = selectedDesigns.size > 1 ? "*" : rims[rimCorners[0]] ?? "";
  const treadCorners = [...new Set(ids.flatMap(id => regions[id].tread && regions[id].corner ? [regions[id].corner] : []))];
  const brakes = active?.brakes;
  const painted = !!brakes?.discs || !!brakes?.calipers || [stock, rimPaint, sidewalls, caps].some(group => Object.keys(group).length > 0);
  const changed = !!decals || !!tyreSetup || !!brakes || compound != null || !!Object.keys(treads).length || painted || !!Object.keys(sizes).length || !!Object.keys(rims).length;
  function choose(value: Choice) {
    showMiss(false);
    if (typeof value !== "object") setPlaying(false);
    setChoice({choice: value});
  }
  function switchSurface(surface: "rims" | "tyres" | "caps" | "sidewall" | "tread") {
    const zone = surface === "rims" || surface === "caps" ? "rims" : "tyres";
    showMiss(false);
    setChoice({choice: {zone, wheel: target.wheel, treading: surface === "tread",
      printing: surface === "sidewall", capping: surface === "caps"}, keepView: surface !== "tread" && !target.treading});
  }
  const settings = {decals, brakes, sidewalls, rims, rimPaint, caps, sizes, treads, compound, tyreSetup};
  function store(next: Coats, skin: string, active: boolean, changes: Partial<typeof settings> = {}) {
    const layers = layersOf(next);
    const options = {...settings, ...changes};
    const hasEdits = options.decals || options.tyreSetup || options.brakes || layers.length || options.compound != null ||
      [options.sizes, options.sidewalls, options.rims, options.caps, options.treads].some(group => Object.keys(group).length);
    const {treads:treadSources, ...rest} = options;
    save(hasEdits ? JSON.stringify({version: 1, panelVersion:1, geometry, skin, active, layers, ...rest, treadSources}) : "");
  }
  const decalTool = useDecalTool(decals ?? [], next=>{
    if (!info) return;
    store(stock,info.skin,true,{decals:next.length ? next : undefined});
    edited();
  });
  function selectSkin(value: string) {
    if (draft) {
      const {coats, skin, active: wasActive, ...options} = draft;
      if (wasActive !== !value) store(coats, skin, !value, options);
    }
    showMiss(false);
    return value || draft?.skin || "";
  }
  function apply(next?: Partial<Finish>) {
    if (!info || !ids.length) return;
    showMiss(false);
    const updated = changeCoats(coats, ids, original, next);
    const separate = separateCoats(regions, ids, updated, rimPaint);
    store(separate.stock, info.skin, true, {rimPaint:separate.rimPaint});
    edited();
  }
  function paintHardware(selected:number[], color?:string) {
    if (!info || !selected.length || selected.some(i=>!regions[i]?.hardware)) return;
    const updated = changeCoats(stock,selected,original,color ? {...presets.satin,cover:true,color} : undefined);
    store(updated,info.skin,true,{});
    edited();
  }
  function previewSource(model?: string) {
    if (model == null) return setPreview(undefined);
    if (target.treading) setPreview({treadSource:model, treads:withSource(treads, treadCorners, model)});
    else {
      // A replacement may have a completely different set of paintable pieces.
      if (target.single != null) switchSurface("rims");
      setPreview({rims:withSource(rims, rimCorners, model)});
    }
  }
  function fitRims(model: string) {
    if (!info) return;
    const pieces = {...rimPaint};
    for (const corner of rimCorners) if (rims[corner] !== model) delete pieces[corner];
    store(stock, info.skin, true, {rims:withSource(rims, rimCorners, model), rimPaint:pieces});
    switchSurface("rims");
    edited();
  }
  function resize(axle: Axle, edit?: SizeChange) {
    if (!info) return;
    if (request.viewAxle !== axle) showSize(axle);
    const updated = {...sizes};
    if (edit && Object.values(edit).some(n => n !== 0)) updated[axle] = edit;
    else delete updated[axle];
    store(stock, info.skin, true, {sizes:updated});
    edited();
  }
  function showSize(axle?: Axle) {
    if (!target.wheelZone) return;
    setPlaying(false);
    setChoice({choice:{zone:target.wheelZone, wheel:target.wheel, sizing:true}, keepView:!axle, viewAxle:axle});
  }
  function setBrakes(value: Brakes) {
    if (!info) return;
    store(stock, info.skin, true, {brakes:value.source || value.calipers || value.discs ? value : undefined});
    edited();
  }
  function setTread(model: string, index?: number) {
    if (!info || !treadCorners.length || (model && index == null)) return;
    const next = model && index != null ? {model,index} : undefined;
    const same = next ? typeof compound==="object" && compound.model===next.model && compound.index===next.index : compound==null;
    store(stock, info.skin, true, {treads:withSource(treads, treadCorners, model),
      compound:next, tyreSetup:same ? tyreSetup : undefined});
    edited();
  }
  function setCompound(index: number) {
    if (!info) return;
    const next = typeof compound === "object" ? {...compound,index} : index === info.compound ? undefined : index;
    store(stock, info.skin, true, {compound:next, tyreSetup:undefined});
    edited();
  }
  function setTyreSetup(next:TyreSetup) {
    if (!info) return;
    store(stock, info.skin, true, {tyreSetup:Object.keys(next).length ? next : undefined});
    edited();
  }
  function mark(value?: Sidewall) {
    if (!info || !corners.length) return;
    const updated = {...sidewalls};
    for (const corner of corners) {
      if (value) updated[corner] = value;
      else delete updated[corner];
    }
    store(stock, info.skin, true, {sidewalls:updated});
    edited();
  }
  function setCap(value?: Partial<Cap>) {
    if (!info) return;
    const updated = {...caps};
    for (const corner of rimCorners) {
      if (value) {
        const cap = caps[corner] ?? {color:coat.color, matchRim:true, symbol:"none", diameter:0};
        updated[corner] = {...cap, ...value};
      } else delete updated[corner];
    }
    store(stock, info.skin, true, {caps:updated});
    edited();
  }
  function resetPaint() {
    if (!info) return;
    store({}, info.skin, true, {sidewalls:{}, rimPaint:{}, caps:{}, brakes:brakes?.source ? {source:brakes.source} : undefined});
    choose("all");
    edited();
  }
  function reset() {
    decalTool.clear();
    save("");
    choose("all");
    edited();
  }
  const hasBody = [...groups.keys()].some(zone => zone !== "rims" && zone !== "tyres");
  return {decals, decalTool, decaling:decalTool.tab!=="Paint" && !target.wheelZone, car, report, groups, awaitingParts:regions===pendingRegions, hasBody, materials:info?.materials, paintHardware, ...target, preview, previewSource, playing, setPlaying, focus, coats, coat, mixed, corners, sidewalls, mark, rims, rimDesign, rimCorners, fitRims, pick, choose, apply, reset, miss,
    brakes, setBrakes, brakePart, selectBrake, brakePreview, previewBrakes, hideRims, setHideRims,
    treads, treadCorners, setTread, compound, tyreSetup, setTyreSetup, compounds:info?.compounds, defaultCompound:info?.compound, setCompound,
    regions, sizes, resize, showSize, caps: displayedCaps, setCap, switchSurface, keepView: request.keepView, previewIds,
    activePaint:active && sizes!==active.sizes ? {...active,sizes} : active, savedPaint, acceptPaint:save,
    changed, painted, resetPaint, custom: !!draft, selectSkin, layers: changed ? {geometry, decals, layers: layersOf(stock),
      brakes, compound, tyreSetup, treads: Object.keys(treads).length ? treads : undefined,
      sizes: Object.keys(sizes).length ? sizes : undefined,
      rimPaint: Object.keys(rimPaint).length ? rimPaint : undefined,
      caps: Object.keys(displayedCaps).length ? displayedCaps : undefined,
      sidewalls: Object.keys(sidewalls).length ? sidewalls : undefined,
      rims: Object.keys(rims).length ? rims : undefined} : undefined};
}

type Shop = ReturnType<typeof useGaragePaint>;

function ResetPaint({shop}: {shop: Shop}) {
  return shop.painted && <button className={styles.reset} onClick={shop.resetPaint}
    title="Restore paint on all parts, including wheels">Reset paint</button>;
}

function BodyPanels({shop}: {shop: Shop}) {
  const {groups, members, single, zone, regions} = shop;
  const {large,small} = useMemo(() => panelParts(members,regions),[members,regions]);
  const slats = zone === "grille";
  const details = shop.smallGroup || single != null && small.includes(single);
  function option(id:number) {
    const {centreX=0,span=0} = regions[id];
    // Centred panels can be slightly asymmetric around the centreline.
    const side = Math.abs(centreX) <= .01 ? "" : centreX < 0 ? "Left · " : "Right · ";
    const floor = zone === "carbon" && id === large[0] &&
      /fondo_?scocca|under_?body|floor|bottom/i.test(shop.materials?.[regions[id].material]?.name ?? "");
    const name = regions[id].tint && shop.materials?.[regions[id].material]?.name
      .replace(/^(CAR|EXT|INT)_/i,"").replaceAll("_"," ");
    const label = name ? side+name+" · "+(members.indexOf(id)+1) : slats ? side+(regions[id].slat ? "Slat " : "Frame ")+((small.includes(id) ? small : large).indexOf(id)+1)
      : floor ? "Underfloor" : id === large[0] && zone === "body" && span > 2*(regions[large[1]]?.span ?? 0)
      ? "Main body" : side+"Piece "+(members.indexOf(id)+1);
    return <option value={id} key={id}>{label} · {Math.round(1000*span)} mm</option>;
  }
  return <div className={styles.panels}>
    <label>Body panels
      <select value={zone} onChange={e => shop.choose(e.target.value as PaintZone | "all")}>
        {[...groups.keys()].map(key => key !== "tyres" && key !== "rims" &&
          <option value={key} key={key}>{panelLabel(key)}</option>)}
      </select>
    </label>
    {zone !== "all" && zone !== "suspension" && members.length > 1 && <>
      <label>Part
        <select value={details ? "small" : single ?? "all"} onChange={e => {
          const value = e.target.value;
          shop.choose(value === "all" ? zone : value === "small" ? {zone,small:true} : Number(value));
        }}>
          <option value="all">All parts</option>
          {large.map(option)}
          {!!small.length && <option value="small">{slats ? "Slats" : "Small parts"} ({small.length})</option>}
        </select>
      </label>
      {details && <label>Detail
        <select value={single ?? "small"} onChange={e=>shop.choose(e.target.value === "small" ? {zone,small:true} : Number(e.target.value))}>
          <option value="small">All {small.length} {slats ? "slats" : "small parts"}</option>
          {small.map(option)}
        </select>
      </label>}
    </>}
    <ResetPaint shop={shop}/>
  </div>;
}

function Saved({coat, use, rubber}: {coat: Finish; use: (c: Finish) => void; rubber: boolean}) {
  const [raw, write] = useStored<string>("map2lap.savedPaint", "");
  const items = savedCoats(raw);
  const same = items.some(item => rubber ? item.color === coat.color : JSON.stringify(item) === JSON.stringify(coat));
  return <div className={styles.saved}>
    <div className={styles.head}><b>Saved colours</b>
      <button disabled={same} onClick={() => write(JSON.stringify([coat, ...items]))}>{same ? "Saved" : "Save colour"}</button>
    </div>
    {items.map((item, i) => {
      const name = rubber ? item.color : item.color+" "+finishes[item.finish];
      return <div key={i}>
        <button aria-label={"Use saved "+name} onClick={() => use(item)}><i style={{background: item.color}}/>{name}</button>
        <button aria-label={"Remove saved "+name} onClick={() => write(JSON.stringify(items.filter((_, n) => n !== i)))}>×</button>
      </div>;
    })}
  </div>;
}

type BodyKit = {front:string; rear:string};

export function PaintEditor({shop, kit, hardware, disabled, donors, separated}: HardwareProps & {
  kit:BodyKit;
  separated:boolean;
  disabled: boolean; donors: {id: string; name: string}[];
}) {
  const {coat, coats, ids, mixed, title, apply, corners, sidewalls, mark} = shop;
  const {byWheel, wheel, wheelZone, treading, printing, capping, sizing, braking, surfaces} = shop;
  const selectedCompound = typeof shop.compound === "number" ? shop.compound : shop.defaultCompound;
  const local = selectedCompound != null ? shop.compounds?.[selectedCompound] : undefined;
  const donor = typeof shop.compound === "object" ? shop.compound : undefined;
  const catalogue = useTyreCatalogue(treading || (sizing && !!donor));
  const bodyTabs = !wheelZone && <div className={styles.surface} role="group" aria-label="Body tools">
    {bodyTools.map(tab=><button key={tab} aria-pressed={shop.decalTool.tab===tab}
      onClick={()=>shop.decalTool.open(tab)}>{tab}</button>)}
  </div>;
  if (shop.decaling) return <fieldset className={styles.editor} disabled={disabled} aria-label={shop.decalTool.tab+" editor"}>
    {bodyTabs}
    <GarageBodyDecals tool={shop.decalTool}/>
  </fieldset>;
  if (shop.zone==="suspension") return <fieldset className={styles.editor} disabled={disabled} aria-label="Paint editor">
    {bodyTabs}
    <BodyPanels shop={shop}/>
    <GarageHardware hardware={hardware} shop={shop} disabled={disabled}/>
  </fieldset>;
  const widthLimits = donor ? catalogue?.[donor.model]?.widthLimits[donor.index] : local?.widthLimits;
  const design = sidewalls[corners[0]];
  const varied = corners.some(corner => JSON.stringify(sidewalls[corner]) !== JSON.stringify(design));
  const rubber = wheelZone === "tyres";
  const tint = !!shop.regions[ids[0]]?.tint;
  const set = (color: string) => apply(rubber ? {...presets.matte, color, cover: undefined} : {color});
  return <fieldset className={styles.editor} disabled={disabled} aria-label="Paint editor">
    {bodyTabs}
    {!wheelZone && <BodyPanels shop={shop}/>}
    {shop.miss && <p className={styles.note}>This surface has no editable paint. Pick a painted panel, rim or tyre.</p>}
    {wheelZone && <div className={styles.surface} role="group" aria-label="Wheel surface">
      {surfaces.tyres.size > 0 && <button aria-pressed={wheelZone === "tyres" && !sizing && !braking} disabled={!surfaces.tyres.has(wheel)}
        onClick={() => shop.switchSurface(surfaces.tread.has(wheel) ? "tread" : "tyres")}>Rubber</button>}
      {surfaces.rims.size > 0 && <button aria-pressed={wheelZone === "rims" && !sizing && !braking} disabled={!surfaces.rims.has(wheel)}
        onClick={() => shop.switchSurface("rims")}>Rims</button>}
      {byWheel && <button aria-pressed={sizing} onClick={() => shop.showSize()}>Size</button>}
      {byWheel && <button aria-pressed={braking} disabled={wheel === "other"}
        onClick={() => shop.choose({zone:wheelZone, wheel, braking:true})}>Brakes</button>}
    </div>}
    {byWheel && wheelZone && !sizing && <div className={styles.wheels}>
      <div className={styles.wheelRow}>
        <label>Wheel
          <select value={wheel} onChange={e => shop.choose({zone: wheelZone, wheel: e.target.value as Wheel, printing, capping, treading, braking})}>
            {(Object.keys(wheels) as Wheel[]).map(key => (key === "all" || byWheel.has(key)) &&
              <option key={key} value={key} disabled={(braking || capping) && key === "other" || !surfaces[printing ? "sidewall" : treading ? "tread" : wheelZone].has(key)}>{wheels[key]}</option>)}
          </select>
        </label>
        {!separated && wheel !== "other" && <button className={styles.play} aria-label={shop.playing ? "Pause wheel" : "Spin wheel"}
          title={shop.playing ? "Pause wheel" : "Spin wheel"} onClick={() => shop.setPlaying(!shop.playing)}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <path fill="currentColor" d={shop.playing ? "M3 2H7V14H3Z M9 2H13V14H9Z" : "M4 2L14 8L4 14Z"}/>
          </svg>
        </button>}
      </div>
      {!braking && wheelZone === "rims" && wheel !== "other" && <div className={styles.subTabs} role="group" aria-label="Rim options">
        <button aria-pressed={!capping} onClick={() => shop.switchSurface("rims")}>Rim paint</button>
        <button aria-pressed={capping} onClick={() => shop.switchSurface("caps")}>Caps</button>
      </div>}
      {!braking && rubber && (surfaces.sidewall.size > 0 || surfaces.tread.size > 0) && <div className={styles.subTabs} role="group" aria-label="Rubber options">
        {surfaces.tread.size > 0 && <button aria-pressed={treading} disabled={!surfaces.tread.has(wheel)}
          onClick={() => shop.switchSurface("tread")}>Tread</button>}
        {surfaces.sidewall.size > 0 && <button aria-pressed={printing} disabled={!surfaces.sidewall.has(wheel)}
          onClick={() => shop.switchSurface("sidewall")}>Sidewall</button>}
        <button aria-pressed={!printing && !treading} onClick={() => shop.switchSurface("tyres")}>Color</button>
      </div>}
      {!braking && wheelZone === "rims" && !capping && shop.rimCorners.length > 0 && <GarageSource label="Rim design" commitOnBlur
        value={shop.rimDesign} original="Original rims" mixed="Mixed designs" cars={donors}
        preview={shop.previewSource} choose={shop.fitRims}/>}
    </div>}
    {braking ? <GarageBrakes separated={separated} part={shop.brakePart} select={shop.selectBrake} car={shop.car} donors={donors} wheel={wheel} brakes={shop.brakes} set={shop.setBrakes}
      preview={shop.brakePreview} browse={shop.previewBrakes} hideRims={shop.hideRims} hide={shop.setHideRims}/>
      : sizing ? <GarageSize nominal={local?.sizes} widthLimits={widthLimits}
      donorWidths={donor ? catalogue?.[donor.model]?.widths?.[donor.index] : undefined}
      regions={shop.regions} sizes={shop.sizes} set={shop.resize} focus={shop.showSize}/>
      : capping && shop.rimCorners.length ? <GarageCap design={shop.caps[shop.rimCorners[0]]} set={shop.setCap}
      mixed={shop.rimCorners.some(c => JSON.stringify(shop.caps[c]) !== JSON.stringify(shop.caps[shop.rimCorners[0]]))}/>
      : treading ? <TreadPicker kit={kit} shop={shop} donors={donors} catalogue={catalogue}/>
      : printing && corners.length > 0 ? <GarageSidewall design={design} title={title} mixed={varied} set={mark}/> : <>
    <div className={styles.head}>
      <div className={styles.current}><i style={{background: coat.color}}/>
        <strong>{wheelZone ? title : "Paint"}</strong>
      </div>
      {ids.some(id => coats[id]) ? <button onClick={() => apply()}>Restore</button> : <span>Original</span>}
    </div>
    {!rubber && !tint && <div className={styles.cover}>
      <span>Paint over livery</span>
      <OptionSwitch label="Paint over livery" checked={!!coat.cover}
        onToggle={() => apply({cover: !coat.cover || (ids.some(id => shop.regions[id]?.solid) ? false : undefined)})}/>
    </div>}
    {mixed && <p className={styles.note}>Mixed colours. Changes apply to the selected group.</p>}
    <GarageColour key={title} color={coat.color} set={set}/>
    {tint ? <p className={styles.note}>Colour keeps the original texture and transparency.</p>
      : !rubber && <FinishControls shop={shop}/>}
    <Saved rubber={rubber || tint} coat={rubber ? {...presets.matte, color: coat.color} : coat}
      use={item => rubber || tint ? set(item.color) : apply({...item, cover: item.cover})}/>
    </>}
  </fieldset>;
}

function FinishControls({shop}: {shop: Shop}) {
  const {coat, coats, ids, apply} = shop;
  const keepWeave = shop.zone === "carbon" && !coat.cover;
  return <>
    <h3>Finish</h3>
    <div className={styles.finishes}>
      {(Object.keys(finishes) as Finish["finish"][]).map(key =>
        <button key={key} aria-pressed={key === coat.finish} onClick={() => apply(presets[key])}>
          <i data-finish={key} style={{backgroundColor: coat.color}}/>{finishes[key]}
        </button>)}
    </div>
    <div className={styles.knobs}>
      {(Object.keys(knobs) as (keyof typeof knobs)[]).map(key => !(keepWeave && key === "flakes") && <label key={key}>
        <span>{knobs[key]}</span><output>{coat[key]}%</output>
        <input aria-label={knobs[key]} type="range" min={0} max={100} value={coat[key]}
          onChange={e => apply({[key]: e.target.valueAsNumber})}/>
      </label>)}
    </div>
    {keepWeave && <p className={styles.note}>Keeps the original carbon weave.</p>}
    {shop.zone === "rims" && !coat.cover && ids.some(id => coats[id]) &&
      <p className={styles.note}>If the original texture hides the colour, enable Paint over livery.</p>}
  </>;
}

type TyreOptions = {names: string[]; default: number; widthLimits: Compound["widthLimits"][]; widths?:Record<Axle,number>[]};

function useTyreCatalogue(active: boolean) {
  const [catalogue, setCatalogue] = useState<Record<string, TyreOptions> | null>();
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    void get<Record<string, TyreOptions>>("/api/garage/tyres/compounds", controller.signal).then(result => {
      if (!controller.signal.aborted) setCatalogue(result && !result.error ? result : null);
    });
    return () => controller.abort();
  }, [active]);
  return catalogue;
}

function TreadPicker({shop, kit, donors, catalogue}: {shop: Shop; kit:BodyKit; donors: {id:string; name:string}[];
  catalogue: ReturnType<typeof useTyreCatalogue>}) {
  const values = new Set(shop.treadCorners.map(c => shop.treads[c] ?? ""));
  const source = values.size === 1 ? [...values][0] : "*";
  const preview = shop.preview?.treadSource;
  const donor = preview ?? (typeof shop.compound === "object" ? shop.compound.model : "");
  const index = preview!=null ? (donor ? catalogue?.[donor]?.default : shop.defaultCompound)
    : typeof shop.compound === "object" ? shop.compound.index : shop.compound ?? shop.defaultCompound;
  const compound = preview==null ? shop.compound : donor && index!=null ? {model:donor,index} : undefined;
  const options = donor ? catalogue?.[donor] : {names:shop.compounds?.map(c => c.name) ?? [], default:shop.defaultCompound};
  const cars = donors.filter(c => catalogue?.[c.id]?.names?.length);
  const title = donors.find(c => c.id === donor)?.name;
  return <>
    <div className={styles.head}><strong>Tread · {wheels[shop.wheel]}</strong></div>
    <div className={styles.tyreSource}>
      <GarageSource label="Tread source" value={source} original="Original tyres" mixed="Mixed treads" commitOnBlur keepStats
        cars={cars} loading={catalogue === undefined} preview={shop.previewSource}
        choose={model => shop.setTread(model, catalogue?.[model]?.default)}/>
      {catalogue === undefined && <span>Reading installed tyres…</span>}
      {catalogue === null && <span role="alert">Could not read the installed tyres.</span>}
      <label>Compound
        <select value={index} disabled={!options || options.names.length < 2}
          onChange={e => shop.setCompound(Number(e.target.value))}>
          {options?.names.map((name,i) => <option key={i} value={i}>{name}{i === options.default ? " · Stock" : ""}</option>)}
        </select>
      </label>
      <span>{donor ? title ?? donor : "Original car"} · all wheels</span>
    </div>
    {index!=null && <GarageTyres key={shop.wheel} car={shop.car} kit={kit} sizes={shop.sizes} compound={compound}
      rear={shop.wheel==="LR" || shop.wheel==="RR"} edits={preview==null ? shop.tyreSetup : undefined}
      change={shop.setTyreSetup}/>}
  </>;
}
