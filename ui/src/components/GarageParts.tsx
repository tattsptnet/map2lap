import {useCallback, useEffect, useMemo, useRef, useState, type RefObject} from "react";
import {useStored} from "../hooks/useStored";
import type {PaintPick} from "../editor/scene/garagePaint";
import {names, partSize, type Assignments, type Inspection, type PieceInfo, type Role} from "../editor/scene/garageLayout";
import styles from "./GarageParts.module.css";

const roles = Object.keys(names) as Role[];

function savedGrouping(raw: string, geometry: string, count: number): Assignments {
  try {
    const saved = JSON.parse(raw);
    if (saved.version !== 1 || saved.geometry !== geometry) return {};
    const result: Assignments = {};
    for (const [id, value] of Object.entries(saved.edits)) {
      if (Number.isInteger(+id) && +id >= 0 && +id < count && typeof value === "string" && Object.hasOwn(names, value))
        result[+id] = value as Role;
    }
    return result;
  } catch { return {}; }
}

function usePartSelection() {
  const [choice, choose] = useState<Role | number>();
  const [hit, remember] = useState<{piece:number; paint:PaintPick}>();
  const [hidden, hide] = useState<Set<number>>(() => new Set());
  const [solo, isolate] = useState(false);
  const clear = useCallback(() => {
    choose(undefined);
    remember(undefined);
    hide(new Set());
    isolate(false);
  }, []);
  return {choice, choose, hit, remember, hidden, hide, solo, isolate, clear};
}

/** An edit is a piece assignment, valid only for this exact revision of the car model. */
export function useGarageParts(car: string, geometry: string, edited: boolean, assembled: boolean) {
  const [profile, setProfile] = useState<PieceInfo[]>([]);
  const [stockCount, setStockCount] = useState(0);
  const [stored, save] = useStored<string>("map2lap.garageParts."+car, "");
  const assignments = useMemo(() => savedGrouping(stored, geometry, stockCount), [stored, geometry, stockCount]);
  // Fitted rims replace whole batches. Keep stored corrections and paint regions
  // indexed by the original KN5 even when the inspector's rows have shifted.
  const edits = useMemo(() => {
    const result: Assignments = {};
    profile.forEach(({stockId}, id) => {
      if (stockId != null && assignments[stockId]) result[id] = assignments[stockId];
    });
    return result;
  }, [assignments, profile]);
  const mounted = usePartSelection(), apart = usePartSelection();
  const {choice, choose, hit, remember, hidden, hide, solo, isolate} = assembled ? mounted : apart;
  const clearMounted = mounted.clear, clearApart = apart.clear;
  const [distance, setSpread] = useState(.55);
  const spread = assembled ? 0 : distance;
  const previous = useRef<PieceInfo[]>([]);
  const report = useCallback((pieces: PieceInfo[], count: number) => {
    const last = previous.current;
    if (last.length !== pieces.length || pieces.some((p,i) => p.stockId !== last[i].stockId || p.label !== last[i].label)) {
      clearMounted();
      clearApart();
    }
    previous.current = pieces;
    setStockCount(count);
    setProfile(pieces);
  }, [clearMounted, clearApart]);
  const picked = typeof choice === "number" && profile[choice] ? choice : undefined;
  const selected = typeof choice === "string" ? choice : picked == null ? undefined : edits[picked] ?? profile[picked].role;
  const inspection = useMemo<Inspection>(() => ({selected, picked, hidden, solo: !!selected && solo, spread, edits}),
    [selected, picked, hidden, solo, spread, edits]);
  const groups = useMemo(() => {
    const result = new Map<Role, number[]>();
    profile.forEach((piece, id) => {
      const role = edits[id] ?? piece.role;
      if (!result.has(role)) result.set(role, []);
      result.get(role)!.push(id);
    });
    return result;
  }, [profile, edits]);

  const pick = useCallback((piece?: number, paint?: PaintPick) => {
    choose(piece);
    remember(piece != null && paint != null ? {piece,paint} : undefined);
    if (piece == null) isolate(false);
  }, [choose, remember, isolate]);
  function visibility(ids: number[], visible: boolean) {
    const next = new Set(hidden);
    for (const id of ids) {
      if (visible) next.delete(id);
      else next.add(id);
    }
    hide(next);
  }
  function openGroup(role: Role) {
    // The overview shortcuts open an assembly in the exploded inspector.
    const ids = groups.get(role)!;
    if (ids.every(id => apart.hidden.has(id))) {
      const visible = new Set(apart.hidden);
      for (const id of ids) visible.delete(id);
      apart.hide(visible);
    }
    apart.choose(role);
  }
  function focus(role: Role) {
    if (choice === role) pick(); else openGroup(role);
  }
  function toggle(role: Role) {
    isolate(false);
    if (selected === role) choose(undefined);
    const ids = groups.get(role)!;
    visibility(ids, ids.every(id => hidden.has(id)));
  }
  function togglePiece(id: number) {
    // The eye only changes visibility. Keep an isolated part and its camera
    // even while its last visible piece is switched off.
    if (!solo && id === picked) choose(selected);
    visibility([id], hidden.has(id));
  }
  function inspectPiece(id: number) {
    if (hidden.has(id)) visibility([id], true);
    if (picked === id) choose(selected); else pick(id);
  }
  function showAll() {
    hide(new Set());
    pick();
  }
  function assign(role: Role) {
    if (picked == null) return;
    const {stockId} = profile[picked];
    if (stockId == null) return;
    const updated = {...assignments, [stockId]: role};
    if (profile[picked].role === role) delete updated[stockId];
    save(JSON.stringify({version: 1, geometry, edits: updated}));
  }
  function reset() {
    save("");
    showAll();
  }
  const modelLabel = edited ? "Edited model" : "Original model";
  const paintHit = hit && picked === hit.piece ? hit.paint : undefined;
  return {profile, report, assignments, inspection, groups, modelLabel, pick, paintHit, clearMounted, focus, openGroup, toggle, togglePiece, inspectPiece,
    showAll, assign, reset, isolate, setSpread};
}
type Parts = ReturnType<typeof useGarageParts>;

function Eye({visible}: {visible: boolean}) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true">
    <path d="M2 12Q12 -3 22 12Q12 27 2 12Z" /><circle cx="12" cy="12" r="3" />
    {!visible && <path d="M3 3L21 21" />}
  </svg>;
}

/** A pick can come from the car or the opposite panel. Scroll only the relevant list. */
function useSelectionList(selected: number | Role | undefined, rows: number[] | Map<Role, number[]>) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const pane = list.current;
    const row = pane?.querySelector<HTMLElement>("[data-active=true]");
    if (!pane || !row) return;
    if (row.offsetTop < pane.scrollTop) pane.scrollTop = row.offsetTop;
    else if (row.offsetTop+row.offsetHeight > pane.scrollTop+pane.clientHeight)
      pane.scrollTop = row.offsetTop+row.offsetHeight-pane.clientHeight;
  }, [selected, rows]);
  return list;
}

function Spread({parts}: {parts: Parts}) {
  const {spread} = parts.inspection;
  return <label className="field">
    <span className="label-row">Exploded view <span className="val">{Math.round(100*spread)}%</span></span>
    <input type="range" min="0" max="100" step="1" value={Math.round(100*spread)} aria-label="Exploded view"
           onChange={event => parts.setSpread(event.target.valueAsNumber/100)} />
  </label>;
}

export function PaintLayout({parts}: {parts: Parts}) {
  const {groups,inspection:{hidden}} = parts;
  return <div className={styles.layout}>
    <Spread parts={parts}/>
    <details>
      <summary>Assembly visibility</summary>
      <div className={styles.groups}>
        {roles.filter(role=>groups.has(role)).map(role=>{
          const visible = groups.get(role)!.some(id=>!hidden.has(id));
          return <div key={role} className={styles.entry} data-visible={visible}>
            <button aria-label={(visible ? "Hide " : "Show ")+names[role]} onClick={()=>parts.toggle(role)}>
              {names[role]}<Eye visible={visible}/>
            </button>
          </div>;
        })}
      </div>
    </details>
    {!!hidden.size && <div className={styles.row}>
      <span>{hidden.size} hidden</span><button onClick={parts.showAll}>Show all</button>
    </div>}
  </div>;
}

export function PartList({parts}: {parts: Parts}) {
  const {inspection: {hidden, selected, solo, edits}, groups} = parts;
  const corrections = Object.keys(edits).length;
  const list = useSelectionList(selected, groups);
  return <div className={styles.parts}>
    <Spread parts={parts}/>
    <div className={styles.row}>
      <strong>Assemblies <span>{groups.size}</span></strong>
      <button onClick={parts.showAll} disabled={!hidden.size && !selected}>Show all</button>
    </div>
    <div className={styles.groups} ref={list} role="group" aria-label="Car assemblies">
      {roles.filter(role => groups.has(role)).map(role => {
        const ids = groups.get(role)!;
        const shown = ids.filter(id => !hidden.has(id)).length;
        const visible = (!solo || selected === role) && shown > 0;
        return <div className={styles.entry} key={role} data-active={selected === role} data-visible={visible}>
          <button aria-pressed={selected === role} aria-label={names[role]} onClick={() => parts.focus(role)}>
            {names[role]}<span title="Connected pieces">{shown && shown < ids.length ? shown+"/"+ids.length : ids.length}</span>
          </button>
          <button aria-label={(visible ? "Hide " : "Show ")+names[role]}
                  onClick={() => solo && !visible ? parts.openGroup(role) : parts.toggle(role)}><Eye visible={visible} /></button>
        </div>;
      })}
    </div>
    {!!corrections && <div className={styles.row}>
      <span>{corrections} {corrections === 1 ? "assignment" : "assignments"} saved locally</span>
      <button onClick={parts.reset}>Reset grouping</button>
    </div>}
  </div>;
}

function sources({inspection: {edits}, profile}: Parts, ids: number[]) {
  const counts = {shape: 0, name: 0, manual: 0, other: 0};
  for (const id of ids) counts[edits[id] ? "manual" : profile[id].source]++;
  return counts;
}

function evidence(counts: ReturnType<typeof sources>, ids: number[]) {
  if (counts.manual === ids.length) return "Assigned by you";
  if (counts.shape === ids.length) return "Detected by shape";
  if (counts.name === ids.length) return "Model label";
  if (counts.other === ids.length) return ids.length === 1 ? "Unclassified piece" : "Unclassified pieces";
  return [counts.shape && counts.shape+" by shape", counts.name && counts.name+" by label",
    counts.manual && counts.manual+" by you", counts.other && counts.other+" unclassified"].filter(Boolean).join(" · ");
}

type Materials = readonly {name: string}[];

function Pieces({parts, ids, materials}: {parts: Parts; ids: number[]; materials: Materials}) {
  const {inspection: {picked, hidden, solo}, profile} = parts;
  const visible = (id: number) => !hidden.has(id) && (!solo || picked == null || picked === id);
  const list = useSelectionList(picked, ids);
  return <>
    <div className={styles.row}>
      <strong>Pieces</strong>
      <span>{ids.filter(visible).length} of {ids.length} visible</span>
    </div>
    <div className={styles.pieces} ref={list} role="group" aria-label="Assembly pieces">
      {ids.map((id, i) => {
        const material = profile[id].label || materials[profile[id].material]?.name || "Unpainted";
        const shown = visible(id);
        return <div key={id} className={styles.entry} data-visible={shown} data-active={picked === id}>
          <button onClick={() => parts.inspectPiece(id)} aria-pressed={picked === id}
                  aria-label={`Select piece ${i+1}, ${material}`} title={material}>
            <span>{String(i+1).padStart(2, "0")}</span>
            <div className="ell">{material}</div>
          </button>
          <button aria-label={(shown ? "Hide" : "Show")+" piece "+(i+1)}
                  onClick={() => solo && picked != null && id !== picked ? parts.inspectPiece(id) : parts.togglePiece(id)}>
            <Eye visible={shown} />
          </button>
        </div>;
      })}
    </div>
  </>;
}

type Diagram = RefObject<HTMLCanvasElement | null>;

function SideView({diagram}: {diagram: Diagram}) {
  return <canvas className={styles.diagram} ref={diagram} role="img" aria-label="Original position"
                 title="Original mounting position before the parts are spread apart" />;
}

function Dimensions({pieces}: {pieces: PieceInfo[]}) {
  const size = partSize(pieces);
  return size && <dl className={styles.sizes} aria-label="Dimensions in millimetres">
    {["Width", "Height", "Length"].map((axis, i) => <div key={axis}>
      <dt>{axis}</dt><dd>{size[i]} <span>mm</span></dd>
    </div>)}
  </dl>;
}

/** The assembled view includes pieces hidden in the exploded view. */
export function VehicleOverview({parts: {profile, groups, modelLabel}, diagram, inspect}: {
  parts: Parts; diagram: Diagram; inspect: (role: Role) => void;
}) {
  return <section className={styles.inspector} aria-label="Vehicle overview">
    <div className={styles.overview}>
      <div className={styles.title}><h3>{modelLabel}</h3></div>
      <div className={styles.subtitle}>{groups.size} {groups.size === 1 ? "assembly" : "assemblies"} · {profile.length} {profile.length === 1 ? "piece" : "pieces"}</div>
      <SideView diagram={diagram} />
    </div>
    <div className={styles.details}>
      <Dimensions pieces={profile} />
      <div className={styles.row}><strong>Inspect an assembly</strong><span>Pieces</span></div>
      <div className={styles.shortcuts}>
        {roles.filter(role => groups.has(role)).map(role =>
          <button key={role} aria-label={"Inspect "+names[role]} onClick={() => inspect(role)}>
            {names[role]}<span>{groups.get(role)!.length}</span>
          </button>)}
      </div>
    </div>
  </section>;
}

export function PartInspector({parts, materials, diagram}: {
  parts: Parts; materials: Materials; diagram: Diagram;
}) {
  const {inspection: {selected, solo, picked, hidden, edits}, profile, groups} = parts;
  const members = selected && groups.get(selected);
  const ids = picked != null ? [picked] : members ?? profile.map((_, id) => id);
  const counts = sources(parts, ids);
  const allHidden = ids.every(id => hidden.has(id));
  return <section className={styles.inspector} aria-label="Parts inspector">
    <div className={styles.overview}>
      <div className={styles.title}>
        <h3>{selected ? names[selected] : parts.modelLabel}</h3>
        {selected && <button aria-label="Clear selection" title="Clear selection" onClick={() => parts.pick()}>×</button>}
      </div>
      <div className={styles.subtitle}>{selected ? evidence(counts, ids) :
        groups.size+" assemblies · "+(profile.length-hidden.size)+" of "+profile.length+" pieces visible"}</div>
      <SideView diagram={diagram} />
    </div>
    <div className={styles.details}>
      <Dimensions pieces={ids.map(id => profile[id])} />
      {selected && <div className={styles.tools}>
        <button onClick={() => parts.isolate(!solo)} aria-pressed={solo} disabled={!solo && allHidden}>Isolate</button>
        {picked != null ? <button onClick={() => parts.togglePiece(picked)}>{allHidden ? "Show piece" : "Hide piece"}</button> :
          <button onClick={() => parts.toggle(selected)}>{allHidden ? "Show assembly" : "Hide assembly"}</button>}
      </div>}
      {picked != null && profile[picked].stockId != null && <div className={styles.assign}>
        <label className="field">Assign piece
          <select value={selected} onChange={e => parts.assign(e.target.value as Role)}>
            {roles.map(r => <option key={r} value={r}>{names[r]}</option>)}
          </select>
        </label>
        {edits[picked] && <button onClick={() => parts.assign(profile[picked].role)}>Restore assignment</button>}
      </div>}
      {members ? <Pieces key={selected} parts={parts} materials={materials} ids={members} /> : <>
        <h4>How pieces were grouped</h4>
        <dl className={styles.sources}>
          <div><dt>Detected by shape</dt><dd>{counts.shape}</dd></div>
          <div><dt>Model label</dt><dd>{counts.name}</dd></div>
          <div><dt>Unclassified</dt><dd>{counts.other}</dd></div>
          <div><dt>Assigned by you</dt><dd>{counts.manual}</dd></div>
        </dl>
        <p className={styles.guide}>Select an assembly or pick a piece on the car to check its size and grouping.</p>
      </>}
    </div>
  </section>;
}
