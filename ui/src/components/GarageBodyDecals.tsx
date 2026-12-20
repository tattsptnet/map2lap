import {useEffect, useState, type RefObject} from "react";
import type {DecalDesign as Design, BodyDecal, DecalAnchor} from "../editor/scene/garagePaint";
import {symbols} from "../editor/scene/garagePaint";
import {ToolAction, ToolOptions, ToolValue} from "../editor/tools/ToolOptions";
import {editorInputBlocked} from "../editor/tools/held";
import {LetteringControls, SymbolControls} from "./GarageSidewall";
import {BRIEF_TOAST_MS, toasts} from "./toastStore";
import controls from "./GarageSidewall.module.css";
import styles from "./GarageBodyDecals.module.css";

const blank: Design = {symbol:"none", text:"", ink:"#F5F2E6", size:300, angle:0};
export const bodyTools = ["Paint","Decals","Lettering"] as const;
type BodyTool = typeof bodyTools[number];
const kind = (d:Design) => d.symbol==="none" ? "Lettering" : "Decals";
const marked = (d:Design) => d.symbol !== "none" || !!d.text.trim();

export function decalWarning(title:string) {
  toasts.post({id:"garage-decal", tone:"warning", title, duration:BRIEF_TOAST_MS});
}

export function useDecalTool(decals:BodyDecal[], save:(next:BodyDecal[])=>void) {
  const [tab, setTab] = useState<BodyTool>("Paint");
  const lettering = tab==="Lettering";
  const [index, select] = useState(-1);
  const [pending, setPending] = useState(blank);
  const selected = decals[index];
  const [moving, setMoving] = useState(false);
  // Allow replacing the last letter without losing the position or removing the saved decal.
  const [empty, setEmpty] = useState<Design>();
  const current = selected ? empty ?? selected : pending;
  function clear() {
    setMoving(false);
    setEmpty(undefined);
    select(-1);
    setPending(blank);
  }
  function open(next:BodyTool) {
    if (next===tab) return;
    clear();
    setTab(next);
  }
  function remove() {
    if (selected) save(decals.filter((_,i)=>i!==index));
    clear();
  }
  function update(patch:Partial<Design>) {
    const next = {...current,...patch};
    if (!selected) setPending(next);
    else if (!marked(next)) setEmpty(next);
    else {
      setEmpty(undefined);
      save(decals.map((d,i)=>i===index ? {...d,...next} : d));
    }
  }
  function pick(i:number, move=false) {
    setTab(kind(decals[i]));
    setEmpty(undefined);
    setMoving(move);
    select(i);
  }
  function place(anchor?:DecalAnchor,layer?:number) {
    if (layer!=null) return pick(layer,true);
    if (!anchor) return decalWarning("Click a painted body panel or exterior carbon");
    setMoving(false);
    if (selected) save(decals.map((d,i)=>i===index ? {...d,...anchor} : d));
    else {
      if (decals.length >= 32) return decalWarning("This car already has 32 decals");
      save([...decals,{...pending,...anchor}]);
      setPending(blank);
      select(decals.length);
    }
  }
  const preview = marked(current) && (!selected || moving) ? current : undefined;
  return {tab,open,lettering,decals,index,select:pick,selected,current,preview,moving,clear,remove,place,update};
}

type Tool = ReturnType<typeof useDecalTool>;

function label(d:BodyDecal) {
  if (d.text.trim()) return d.text;
  if (d.symbol === "upload") return "Custom";
  return symbols[d.symbol as keyof typeof symbols] ?? d.symbol.replaceAll("-"," ");
}

export function GarageBodyDecals({tool}: {tool:Tool}) {
  const {current,update,selected,decals,index,lettering} = tool;
  const layers = decals.map((d,i)=>({d,i})).filter(({d})=>kind(d)===tool.tab);
  const title = lettering ? "Lettering" : "Decal";
  return <div className={controls.panel}>
    {layers.length>0 && <label className={styles.layers}>{title}
      <select aria-label={lettering ? "Placed lettering" : "Placed decals"} value={selected ? index : -1}
        onChange={e=>e.target.value==="-1" ? tool.clear() : tool.select(Number(e.target.value))}>
        <option value="-1">None selected</option>
        {layers.map(({d,i},n)=><option key={i} value={i}>{n+1} · {label(d)}</option>)}
      </select>
    </label>}
    {lettering ? <LetteringControls current={current} name={title} update={update}/>
      : <SymbolControls current={current} name={title} update={update}/>}
    <div className={controls.stripe}>
      <label title="Longest side on the paint">Size<output>{current.size} mm</output>
        <input type="range" min="20" max="2000" aria-label={title+" size"} value={current.size}
          onChange={e=>update({size:e.target.valueAsNumber})}/></label>
      <label title="Rotate around the centre">Rotation<output>{current.angle}°</output>
        <input type="range" min="-180" max="180" aria-label={title+" rotation"} value={current.angle}
          onChange={e=>update({angle:e.target.valueAsNumber})}/></label>
    </div>
  </div>;
}

export function DecalBar({tool,canvas}: {tool:Tool; canvas:RefObject<HTMLCanvasElement|null>}) {
  const {current,selected,clear,remove,update,lettering} = tool;
  const item = lettering ? "lettering" : "decal";
  useEffect(()=>{
    const view = canvas.current!;
    function wheel(event:WheelEvent) {
      if (!event.shiftKey || event.altKey || event.metaKey) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const direction = -Math.sign(event.deltaY || event.deltaX);
      if (event.ctrlKey) update({angle:((current.angle+direction*5+540)%360)-180});
      else update({size:Math.min(2000,Math.max(20,current.size+direction*10))});
    }
    function key(event:KeyboardEvent) {
      if (event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey || event.altKey ||
          document.querySelector(":popover-open") || editorInputBlocked(event.target instanceof HTMLInputElement && event.target.type==="range" ? null : event.target)) return;
      if (event.key==="Escape") clear();
      else if (selected && (event.key.toLowerCase()==="x" || event.key==="Delete")) remove();
      else return;
      event.preventDefault();
    }
    view.addEventListener("wheel",wheel,{capture:true, passive:false});
    window.addEventListener("keydown",key);
    return ()=>{
      view.removeEventListener("wheel",wheel,true);
      window.removeEventListener("keydown",key);
    };
  },[canvas,current,selected,clear,remove,update]);
  return <div className={styles.bar}>
    <ToolOptions title={tool.tab} wheel options={{
      shift:<ToolValue label="Size" value={current.size+" mm"} hint={"Resize the "+item}/>,
      shiftCtrl:<ToolValue label="Rotate" value={current.angle+"°"} hint={"Rotate the "+item}/>,
    }} actions={<>
      {selected && !tool.moving && <ToolAction label="Move" onClick={()=>tool.select(tool.index,true)}
        hint="Pick up the selection and click the paint to set its position"/>}
      <ToolAction label="Delete" shortcut="X" disabled={!selected} onClick={remove} hint={"Remove the selected "+item}/>
      <ToolAction label="Done" shortcut="Esc" disabled={!selected && !marked(current)} onClick={clear} hint="End placement"/>
    </>} note={tool.moving ? "Click to set position · Esc to cancel" :
      selected ? "Click the "+item+" to move it · Drag to orbit" : marked(current) ?
      "Click the paint to place · Drag to orbit" : lettering ? "Enter text or pick lettering on the car" : "Choose a symbol or pick a decal on the car"}/>
  </div>;
}
