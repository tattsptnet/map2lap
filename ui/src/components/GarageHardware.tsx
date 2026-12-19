import {useMemo, useState} from "react";
import type {Inspection, PieceInfo} from "../editor/scene/garageLayout";
import type {PaintRegion} from "../editor/scene/garagePaint";
import {GarageColour} from "./GarageColour";
import type {useGaragePaint} from "./GaragePaint";
import styles from "./GarageHardware.module.css";

const categories = ["Springs","Dampers","Anti-roll bars","Arms","Hubs & links"];

export function useHardware(regions:PaintRegion[], profile:PieceInfo[], active:boolean) {
  const [choice,choose] = useState("");
  const [axle,select] = useState("both");
  const [piece,pick] = useState(-1);
  const [isolate,solo] = useState(true);
  const options = useMemo(()=>categories.filter(c=>regions.some(r=>r.hardware===c)),[regions]);
  const part = options.includes(choice) ? choice : options[0];
  const members = useMemo(()=>regions.flatMap((r,i)=>part && r.hardware===part ? [i] : []),[regions,part]);
  const sides = ["F","R"].filter(a=>members.some(i=>regions[i].axle===a));
  const side = sides.includes(axle) ? axle : "both";
  const group = useMemo(()=>members.filter(i=>side==="both" || regions[i].axle===side),[members,side,regions]);
  const ids = useMemo(()=>group.includes(piece) ? [piece] : group,[group,piece]);
  const isolation = useMemo<Inspection|null>(()=>{
    if (!active || !isolate || !ids.length) return null;
    const selected = new Set(ids.map(i=>regions[i].piece));
    const hidden = new Set<number>();
    const edits:Inspection["edits"] = {};
    profile.forEach(({stockId},i)=>{
      if (stockId != null && selected.has(stockId)) edits[i] = "suspension";
      else hidden.add(i);
    });
    return hidden.size===profile.length ? null : {edits,hidden,selected:"suspension",solo:true,spread:0};
  },[active,isolate,ids,regions,profile]);
  return {options,part,choose,side,sides,select,group,piece,pick,ids,isolation,isolate,solo};
}

export type HardwareProps = {hardware:ReturnType<typeof useHardware>; shop:ReturnType<typeof useGaragePaint>};

export function GarageHardware({hardware:h,shop,disabled}:HardwareProps & {disabled:boolean}) {
  if (!h.options.length) return <p>No separate paintable suspension parts detected on this model.</p>;
  const color = shop.coats[h.ids[0]]?.color;
  const mixed = h.ids.some(i=>shop.coats[i]?.color!==color);
  return <fieldset className={styles.controls} disabled={disabled}>
    <label>Suspension part
      <select value={h.part} onChange={e=>{ h.choose(e.target.value); h.pick(-1); h.select("both"); }}>
        {h.options.map(name=><option key={name}>{name}</option>)}
      </select>
    </label>
    {h.sides.length > 1 && <label>Suspension axle
      <select value={h.side} onChange={e=>{ h.select(e.target.value); h.pick(-1); }}>
        <option value="both">Both axles</option>
        <option value="F">Front axle</option>
        <option value="R">Rear axle</option>
      </select>
    </label>}
    {h.group.length > 1 && <label>Piece
      <select value={h.group.includes(h.piece) ? h.piece : -1} onChange={e=>h.pick(Number(e.target.value))}>
        <option value={-1}>All {h.group.length} pieces</option>
        {h.group.map((id,i)=><option key={id} value={id}>Piece {i+1} {shop.regions[id].corner ?? ""}</option>)}
      </select>
    </label>}
    <div className={styles.row}>
      <label><input type="checkbox" checked={h.isolate} onChange={e=>h.solo(e.target.checked)}/>Isolate selection</label>
      {(color || mixed) && <button onClick={()=>shop.paintHardware(h.ids)}>Restore</button>}
    </div>
    {mixed && <p>Mixed colours. Changes apply to the entire selection.</p>}
    <GarageColour color={color ?? "#929E9D"} set={hex=>shop.paintHardware(h.ids,hex)}/>
    <p>Only separate suspension parts detected on this car are listed. Colour changes also export with Visuals only.</p>
  </fieldset>;
}
