import {useEffect, useState} from "react";
import {get} from "../api";
import type {Brakes, BrakePart, Corner} from "../editor/scene/garagePaint";
import {GarageColour} from "./GarageColour";
import {GarageSource} from "./GarageSource";
import styles from "./GarageBrakes.module.css";

type Kit = {complete:boolean; torque?:number; frontShare?:number; thermal?:boolean; calipers:Corner[]; discs:Corner[]};
type Sets = Record<string, Kit>;

export function GarageBrakes({separated, part, select, car, donors, wheel, brakes = {}, set, preview, browse, hideRims, hide}: {
  separated:boolean; part:BrakePart; select:(part:BrakePart)=>void; car:string; donors:{id:string; name:string}[]; wheel:string; brakes?:Brakes; set:(value:Brakes) => void;
  preview?:string; browse:(id?:string) => void; hideRims:boolean; hide:(value:boolean) => void;
}) {
  const [sets, report] = useState<Sets | null>();
  useEffect(() => {
    const controller = new AbortController();
    void get<Sets>("/api/garage/brakes/sets",controller.signal).then(result => {
      if (!controller.signal.aborted) report(result && !result.error ? result : null);
    });
    return () => controller.abort();
  }, []);
  const stock = sets?.[car];
  const source = preview ?? brakes.source;
  const kit = source ? sets?.[source] : stock;
  const cars = donors.filter(c => sets?.[c.id]?.complete && sets[c.id].torque != null);
  const corners = (key:BrakePart) => kit?.[key].filter(c => wheel === "all" || c === wheel) ?? [];
  const active = corners(part).length ? part : part === "calipers" ? "discs" : "calipers";
  const ids = corners(active);
  const color = brakes[active]?.[ids[0]];
  const mixed = ids.some(c => brakes[active]?.[c] !== color);
  function paint(value?:string) {
    const colors = {...brakes[active]};
    for (const id of ids) {
      if (value) colors[id] = value;
      else delete colors[id];
    }
    set({...brakes, [active]:Object.keys(colors).length ? colors : undefined});
  }
  return <div className={styles.panel}>
    {!separated && <label className={styles.hide}><input type="checkbox" checked={hideRims} onChange={e => hide(e.target.checked)}/>Hide rims in preview</label>}
    {kit?.torque != null && kit.frontShare != null && <div className={styles.specs}>
      <div>Max torque<strong>{kit.torque} Nm</strong></div>
      <div>Front bias<strong>{+(100*kit.frontShare).toFixed(2)}%</strong></div>
      <div>Heat curves<strong>{kit.thermal ? "Yes" : "No"}</strong></div>
    </div>}
    {sets === undefined ? <p role="status">Checking installed brake sets…</p> :
      !stock ? <p role="alert">Could not read the brakes on this model.</p> :
      stock.complete || brakes.source ? <>
        <GarageSource keepStats label="Brake set" value={brakes.source ?? ""} original="Original brakes" mixed="" cars={cars}
          preview={browse} choose={model => set({...brakes,source:model || undefined})}/>
        <p>One set for all four wheels. Colours follow the wheel selected above.</p>
      </> : <p>A swap needs separate discs and calipers on all four wheels. Only detected parts can be painted.</p>}
    {source && <p>Donor values apply only with experimental physics. Check clearance with the rims visible.</p>}
    {kit && (ids.length ? <>
      <div className={styles.parts}>
        <button aria-pressed={active === "calipers"} disabled={!corners("calipers").length} onClick={() => select("calipers")}>Calipers</button>
        <button aria-pressed={active === "discs"} disabled={!corners("discs").length} onClick={() => select("discs")}>Discs</button>
        {(color || mixed) && <button className={styles.restore} onClick={() => paint()}>Restore</button>}
      </div>
      {mixed && <p>Mixed colours. Changes apply to the selected wheels.</p>}
      {wheel === "all" && ids.length < 4 && <p>Available on {ids.length} wheels.</p>}
      <GarageColour key={active+wheel} color={color ?? "#929E9D"} set={paint}/>
    </> : <p>No separate brake parts detected on this selection.</p>)}
  </div>;
}
