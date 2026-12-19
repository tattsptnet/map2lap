import {useEffect, useRef, useState} from "react";
import {get} from "../api";
import {importDecal, savedDecals, type MyDecal} from "../editor/garageDecals";
import type {CatalogueId, Sidewall} from "../editor/scene/garagePaint";
import styles from "./GarageDecals.module.css";

const endpoint = "/api/garage/decals/";
type Item = {name: string; category: string; author: string};
type Library = Record<CatalogueId, Item>;
type Choice = Pick<Sidewall, "symbol" | "image">;
const categories = ["All", "Racing", "Speed", "Emblems", "Fantasy", "Shapes", "Flags", "Brands"];

function LibraryDialog({current, close, select}: {
  current: Choice; close: () => void; select: (choice: Choice) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [library, setLibrary] = useState<Library>();
  const [mine, setMine] = useState<MyDecal[]>([]);
  const [category, filter] = useState("All");
  const [query, search] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState("");
  const personal = category === "My symbols", branding = category === "Brands";
  const [brands, setBrands] = useState<{name: string; image: string}[]>();
  useEffect(() => {
    if (!branding || brands) return;
    const controller = new AbortController();
    void get<{items: {name: string; image: string}[]}>(endpoint+"brands", controller.signal).then(result => {
      if (!controller.signal.aborted) setBrands(result?.items ?? []);
    });
    return () => controller.abort();
  }, [branding, brands]);
  useEffect(() => {
    const dialog = ref.current!;
    const controller = new AbortController();
    dialog.showModal();
    void get<Library & {error?: string}>(endpoint+"catalogue", controller.signal).then(result => {
      if (controller.signal.aborted) return;
      if (!result || result.error) fail("Could not load the decal library.");
      else setLibrary(result);
    });
    void savedDecals().then(setMine, () => fail("This browser cannot open your saved symbols."));
    return () => { controller.abort(); dialog.close(); };
  }, []);
  const term = query.trim().toLowerCase();
  const items = (Object.entries(library ?? {}) as [CatalogueId, Item][]).filter(([key, item]) =>
    (category === "All" || category === item.category) &&
    (item.name.toLowerCase().includes(term) || key === "flag-"+term));
  const uploads = mine.filter(item => item.name.toLowerCase().includes(term));
  const logos = (brands ?? []).filter(item => item.name.toLowerCase().includes(term));
  const count = branding ? logos.length : personal ? uploads.length : items.length;
  async function upload(file: File) {
    setBusy(true);
    fail("");
    try {
      const item = await importDecal(file);
      await savedDecals(item);
      select({symbol: "upload", image: item.image});
    } catch (e) {
      fail(e instanceof DOMException ? "Could not save this symbol. Check the browser's storage." : String((e as Error).message));
    } finally { setBusy(false); }
  }
  return <dialog ref={ref} className={styles.dialog} aria-label="Decal library" onCancel={close}>
    <div className={styles.top}>
      <strong>Decal library</strong>
      <button className={styles.upload} onClick={() => input.current?.click()} disabled={busy}>{busy ? "Importing…" : "Upload"}</button>
      <input hidden ref={input} type="file" accept=".svg,.png,.webp" onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void upload(file);
      }}/>
      <button className={styles.close} aria-label="Close library" onClick={close}>×</button>
    </div>
    <div className={styles.search}>
      <input type="search" aria-label="Search decals" placeholder="Search this category" value={query}
        onChange={e => search(e.target.value)}/>
      <button aria-pressed={personal} onClick={() => { filter(personal ? "All" : "My symbols"); search(""); }}>
        My symbols
      </button>
    </div>
    <div className={styles.categories} role="group" aria-label="Decal categories">
      {categories.map(name => <button key={name} aria-pressed={category === name}
        onClick={() => { filter(name); search(""); }}>{name}</button>)}
    </div>
    {error && <div role="alert" className={styles.error}>{error}</div>}
    <div className={styles.grid} key={category+":"+term}>
      {branding ? logos.map(item =>
        <button className={styles.tile} key={item.name} title={item.name} aria-pressed={current.image === item.image}
          onClick={() => select({symbol:"upload", image:item.image})}>
          <img alt="" src={item.image}/><span>{item.name}</span>
        </button>) : personal ? uploads.map(item => <div key={item.id} className={styles.cell}>
        <button className={styles.tile} title={item.name} aria-pressed={current.image === item.image}
          onClick={() => select({symbol:"upload", image:item.image})}>
          <img alt="" src={item.image}/><span>{item.name}</span>
        </button>
        <button className={styles.remove} aria-label={"Remove "+item.name} title="Remove from My symbols"
          onClick={() => void savedDecals(item.id).then(setMine, () => fail("Could not remove this symbol."))}>×</button>
      </div>) : items.map(([id,item]) =>
        <button className={styles.tile} key={id} title={item.name+" · "+item.author} aria-pressed={current.symbol === id}
          onClick={() => select({symbol:id})}>
          <img loading="lazy" alt="" src={endpoint+id}/><span>{item.name}</span>
        </button>)}
      {!count && <p>{(branding ? !brands : !personal && !library) ? "Loading library…" : personal && !term ?
        "Upload an SVG, PNG or WebP to use it on any car in this browser." : "No matching symbols."}</p>}
    </div>
    <div className={styles.foot}>
      <span>{count} {count === 1 ? "symbol" : "symbols"}</span>
      <span>{branding ? "From installed car badges" : personal ? "Saved in this browser" : "Game-icons.net · CC BY 3.0  /  flag-icons · MIT"}</span>
    </div>
  </dialog>;
}

export function GarageDecals({current, select}: {current: Choice; select: (choice: Choice) => void}) {
  const [open, show] = useState(false);
  const {symbol, image} = current;
  const src = symbol === "upload" ? image : /^(game|flag)-/.test(symbol) ? endpoint+symbol : undefined;
  return <>
    <button className={styles.browse} aria-haspopup="dialog" aria-label="Decal library" onClick={() => show(true)}>
      {src ? <img src={src} alt=""/> : <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
        <path d="M1 1h8v8H1zM11 1h8v8h-8zM1 11h8v8H1zM11 11h8v8h-8z"/>
      </svg>}
      Decal library<span aria-hidden="true">›</span>
    </button>
    {open && <LibraryDialog current={current} close={() => show(false)}
      select={item => { show(false); select(item); }}/>}
  </>;
}
