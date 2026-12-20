import {useId, useLayoutEffect, useRef, useState} from "react";
import styles from "./GarageSource.module.css";

/** Keep native selection and type-ahead, but show an in-page list so arrows can preview before Enter. */
export function GarageSource({label, value, original, mixed, cars, loading, preview, choose, keepStats, commitOnBlur}: {
  label: string; value: string; original?: string; mixed?: string; cars: {id:string; name:string}[];
  loading?: boolean; keepStats?:boolean; commitOnBlur?:boolean; preview: (model?:string) => void; choose: (model:string) => void;
}) {
  const id = useId();
  const field = useRef<HTMLSelectElement>(null);
  const list = useRef<HTMLSelectElement>(null);
  const [cursor, setCursor] = useState<string>();
  const open = cursor !== undefined;
  const options = <>
    {value === "*" && <option value="*" disabled>{mixed}</option>}
    {original!=null && <option value="">{original}</option>}
    {value && value !== "*" && !cars.some(c => c.id === value) &&
      <option value={value} disabled>{loading ? "Loading…" : "Unavailable"}</option>}
    {cars.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
  </>;
  useLayoutEffect(() => {
    const menu = list.current;
    if (!menu) return;
    if (keepStats) field.current!.scrollIntoView({block:"nearest"});
    const rect = field.current!.getBoundingClientRect();
    menu.style.top = menu.style.bottom = menu.style.maxWidth = "";
    const below = window.innerHeight-rect.bottom;
    const above = below < rect.top && below < window.innerHeight*.36;
    // Keep changing measurements readable when a long list would open over them.
    const beside = keepStats && above && rect.left > rect.width + 12;
    if (beside) {
      menu.style.bottom = Math.max(4,window.innerHeight-rect.bottom)+"px";
      menu.style.right = window.innerWidth-rect.left+6+"px";
      menu.style.maxWidth = Math.min(390,rect.left-10)+"px";
    } else {
      menu.style[above ? "bottom" : "top"] = (above ? window.innerHeight-rect.top : rect.bottom)+4+"px";
      menu.style.right = window.innerWidth-rect.right+"px";
    }
    menu.style.minWidth = rect.width+"px";
  }, [open,keepStats,cursor]);
  useLayoutEffect(() => {
    const menu = list.current;
    if (!menu) return;
    menu.showPopover();
    menu.focus({preventScroll:true});
    menu.selectedOptions[0]?.scrollIntoView({block:"nearest"});
    return () => menu.hidePopover();
  }, [open]);
  function browse(model: string) {
    setCursor(model);
    preview(model === value ? undefined : model);
  }
  function close(accept: boolean, focus = true) {
    setCursor(undefined);
    preview();
    if (accept && cursor !== undefined && cursor !== value) choose(cursor);
    if (focus) field.current?.focus({preventScroll:true});
  }
  return <>
    <label htmlFor={id}
      onMouseDown={e => { if (e.button === 0) e.preventDefault(); }}
      onClick={e => {
        // Forwarding a label click to the select also opens Chrome's native picker.
        e.preventDefault();
        if (field.current?.matches(":disabled")) return;
        if (open) close(!!commitOnBlur);
        else setCursor(value);
      }}>{original!=null && label}
      <select id={id} ref={field} aria-label={original==null ? label : undefined}
        disabled={loading} value={cursor ?? value} aria-expanded={open}
        aria-controls={open ? id+"-choices" : undefined}
        onKeyDown={e => {
          if (!e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
            e.preventDefault();
            const {options, selectedIndex} = e.currentTarget;
            const step = e.key === "ArrowDown" ? 1 : -1;
            let index = selectedIndex+step;
            while (options[index]?.disabled) index += step;
            browse(options[index]?.value ?? value);
          } else if (["Enter"," ","F4"].includes(e.key) || e.altKey && e.key === "ArrowDown") {
            e.preventDefault();
            setCursor(value);
          }
        }}
        onChange={e => choose(e.target.value)}>{options}</select>
    </label>
    {open && <select popover="manual" id={id+"-choices"} aria-label="Available cars" ref={list} className={styles.menu}
      size={Math.max(2, Math.min(10, cars.length+1))} value={cursor} onChange={e => browse(e.target.value)}
      onBlur={e => {
        // Enter and Escape already closed the list and returned focus to the field.
        if (e.relatedTarget !== field.current) close(!!commitOnBlur, false);
      }}
      onClick={e => { if (e.target instanceof HTMLOptionElement && !e.target.disabled) close(true); }}
      onKeyDown={e => {
        if (["Enter"," ","Escape"].includes(e.key)) {
          e.preventDefault();
          e.stopPropagation();
          close(e.key !== "Escape");
        }
      }}>{options}</select>}
  </>;
}
