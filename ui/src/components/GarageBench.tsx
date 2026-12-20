import {useEffect, useState} from "react";
import {createPortal} from "react-dom";
import {get, post} from "../api";
import {useStored} from "../hooks/useStored";
import {stopped, type BenchDrive, type Reading} from "../editor/scene/garageBench";
import {BRIEF_TOAST_MS, toasts} from "./toastStore";
import {Seg} from "./Seg";
import styles from "./GarageBench.module.css";

const BENCH_TOAST = "garage-bench";

function notify(message:string, tone:"error"|"info"|"warning"="error") {
  toasts.post({id:BENCH_TOAST, title:"Test bench", tone, message,
    duration:tone==="info" ? BRIEF_TOAST_MS : undefined, onDismiss:()=>toasts.remove(BENCH_TOAST)});
}

type Car = {id:string; source?:string; revision?:string};
type Wheel = {load:number; camber:number; toe:number; travel:number};
const corners=["FL","FR","RL","RR"];
const phases = {
  starting:"Starting AC", settling:"Measuring wheels at rest", accelerating:"Accelerating",
  braking:"Braking", finishing:"Finishing", failed:"Run stopped", cancelled:"Cancelled",
} as const;
const tests = {
  full:"0–100 + braking", zeroTo100:"0–100 km/h", zeroTo200:"0–200 km/h",
  fortyTo80:"40–80 km/h", eightyTo160:"80–160 km/h", brake80:"80–0 km/h",
};
type Mode = "manual"|"auto";
type Test = keyof typeof tests;
const instructions = {
  full:"Accelerate past 100 km/h, then brake through 80 km/h to a stop.",
  zeroTo100:"Accelerate from rest to 100 km/h.",
  zeroTo200:"Accelerate from rest to 200 km/h.",
  eightyTo160:"Accelerate through 80 km/h to 160 km/h.",
  fortyTo80:"Accelerate through 40 km/h to 80 km/h.",
  brake80:"Reach 90 km/h, then brake through 80 km/h to a stop.",
};
type Metric = Exclude<Test,"full">;
type Aid = "ready"|"active"|"off";
type Run = Omit<Reading,"time"> & Record<Metric,number|null> & {
  model:string; status:"starting"|"driving"|"ready"|"empty"; phase?:keyof typeof phases; message?:string;
  slip?:number[]|null; peakSlip?:number[]|null; tc?:Aid; abs?:Aid; tcUsed?:boolean; absUsed?:boolean;
  pedals?:[number,number]; longitudinalG?:number; boostBar?:number|null; clutchSlipRpm?:number|null; tyreCoreC?:number[];
  trace:Reading[]; liveWheels?:Wheel[]; wheels:Wheel[]; wheelsAt100?:Wheel[]; topSpeed:number;
};
function measurements(test:Test):Array<Metric|"topSpeed"> {
  return test==="full" ? ["zeroTo100","fortyTo80","brake80","topSpeed"] : [test,"topSpeed"];
}
function key(id:string, mode:Mode, test:Test) {
  // Runs saved before mode selection were automatic full tests.
  return "map2lap.bench."+id+(mode==="auto" && test==="full" ? "" : "."+mode+"."+test);
}
function last(id:string, mode:Mode, test:Test, revision?:string, draft?:string):Run|undefined {
  try {
    const saved=JSON.parse(localStorage.getItem(key(id,mode,test)+(draft ? ".draft" : "")) ?? "null");
    if (saved?.draft===draft && saved?.revision===revision && saved?.run?.model===id && saved.run.status==="ready"
      && Array.isArray(saved.run.trace) && Array.isArray(saved.run.wheels)) return saved.run;
  } catch { /* Results are optional when browser storage is blocked. */ }
}

function Chart({run,stock}:{run?:Run; stock?:Run}) {
  const traces=[run?.trace ?? [],stock?.trace ?? []];
  const duration=Math.max(...traces.map(t=>t.at(-1)?.time ?? 0));
  const end=Math.max(1,duration);
  const top=Math.max(100,run?.topSpeed ?? 0,stock?.topSpeed ?? 0);
  const x=(t:number)=>6+288*t/end, y=(v:number)=>95-83*v/top;
  return <div className={styles.chart}>
    <svg viewBox="0 0 300 102" role="img" aria-label="Vehicle speed over time">
      {[0,.25,.5,.75,1].map(f=><path key={f} d={`M6 ${y(top*f)}H294 M${x(end*f)} 12V95`} stroke="var(--line)" strokeWidth=".65"/>)}
      {traces.map((points,i)=><polyline key={i} points={points.map(p=>x(p.time)+","+y(p.speed)).join(" ")}
        stroke={i?"var(--muted)":"var(--accent)"} strokeDasharray={i?"4 3":undefined} strokeWidth="2" fill="none"/>)}
    </svg>
    <div><span>Speed · km/h</span>{stock && <span>┄ Stock</span>}<span>{duration ? end.toFixed(1) : "—"} s</span></div>
  </div>;
}

function signed(value:number, digits:number) {
  const magnitude=Math.abs(value).toFixed(digits);
  return (Number(magnitude)===0 ? "" : value<0 ? "−" : "+")+magnitude;
}

function Instruments({run}:{run?:Run}) {
  const {pedals,longitudinalG,boostBar,clutchSlipRpm}=run ?? {};
  return <section className={styles.instruments} aria-label="Live telemetry">
    {["Throttle","Brake"].map((label,i)=>{
      const percent=pedals ? Math.round(pedals[i]*100)+"%" : null;
      return <div key={label} className={styles.pedal}>
        {label}<span><i style={{width:percent ?? "0%"}}/></span><b>{percent ?? "—"}</b>
      </div>;
    })}
    <div className={styles.gauges}>
      <div title="Forward acceleration and braking">Accel.<b>{longitudinalG==null ? "—" : signed(longitudinalG,2)+" g"}</b></div>
      <div title="Turbo boost pressure">Boost<b>{boostBar==null ? "—" : boostBar.toFixed(2)+" bar"}</b></div>
      <div title="RPM difference across the clutch. Unavailable in neutral or with the clutch open.">
        Clutch slip<b>{clutchSlipRpm==null ? "—" : Math.round(clutchSlipRpm)+" rpm"}</b>
      </div>
    </div>
  </section>;
}

function Traction({run}:{run?:Run}) {
  const finished=run?.status==="ready";
  const values=finished ? run.peakSlip : run?.slip;
  const assist=(name:string, state?:Aid, used?:boolean)=>{
    const label=!finished ? state : used ? "used" : state==="ready" ? "idle" : state;
    return <span data-lit={label==="active" || label==="used"}>{name} {label ?? "—"}</span>;
  };
  return <section className={styles.traction} aria-label="Longitudinal slip"
    title="Positive slip means wheelspin. Negative slip means the wheel is turning slower than road speed. Peak shows the largest absolute slip per wheel from 5 km/h.">
    <div className={styles.aids}>
      <strong>{finished ? "Peak slip" : "Slip"}</strong>
      {assist("TC",run?.tc,run?.tcUsed)}
      {assist("ABS",run?.abs,run?.absUsed)}
    </div>
    <div className={styles.slip}>
      {corners.map((corner,i)=><div key={corner}>{corner}
        <b>{values?.[i]==null ? "—" : signed(values[i]*100,1)+"%"}</b>
        <span title={finished ? "Final tyre core temperature" : "Tyre core temperature"}>
          {run?.tyreCoreC?.[i]?.toFixed(1) ?? "—"}°C
        </span>
      </div>)}
    </div>
  </section>;
}

function Wheels({run}:{run?:Run}) {
  const [sample,choose]=useState<"rest"|"moving">("rest");
  const finished=run?.status==="ready";
  const wheels=finished ? (sample==="moving" ? run.wheelsAt100 : run.wheels) : run?.liveWheels;
  return <section className={styles.wheels} aria-label="Wheel readings">
    <h3>Wheel readings</h3>
    {finished && run.wheelsAt100?.length===4 && <Seg choices={[["rest","At rest"],["moving","100 km/h"]]} value={sample}
      onChoose={choose}/>}
    <table>
      <thead><tr><th>Wheel</th>{corners.map(w=><th key={w}>{w}</th>)}</tr></thead>
      <tbody>{([["load","Load · N"],["travel","Travel · mm"],["camber","Camber · °"],["toe","Toe-in · °"]] as const)
        .map(([k,name])=><tr key={k}><th>{name}</th>{corners.map((corner,i)=>
          <td key={corner}>{wheels?.[i]?.[k]?.toFixed(k==="load"?0:k==="travel"?1:2) ?? "—"}</td>)}</tr>)}</tbody>
    </table>
  </section>;
}

type Props={compare:boolean; setCompare:(on:boolean)=>void; details:HTMLElement|null; build?:object; car:Car; skin:string; busy:boolean;
  drive:(next:BenchDrive)=>void; running:(active:boolean)=>void; close:()=>void};

export function GarageBench(props:Props) {
  const [mode,setMode]=useStored<Mode>("map2lap.benchMode","auto",["auto","manual"]);
  const [test,setTest]=useStored<Test>("map2lap.benchTest","full",Object.keys(tests) as Test[]);
  return <Measurement key={mode+test} {...props} mode={mode} test={test} setMode={setMode} setTest={setTest}/>;
}

function Measurement({compare,setCompare,car,skin,details,build,busy,drive,running,close,mode,test,setMode,setTest}:Props & {
  mode:Mode; test:Test; setMode:(value:Mode)=>void; setTest:(value:Test)=>void;
}) {
  const source=car.source ?? (build ? car.id : undefined);
  const [baseline,setBaseline]=useState(()=>source ? last(source,mode,test) : undefined);
  const recipe=JSON.stringify(build);
  const [result,setResult]=useState(()=>last(car.id,mode,test,car.revision,recipe));
  const [live,setLive]=useState<Run>();
  const buildKey=key(car.id,mode,test)+(recipe ? ".draft" : "");
  const sessionKey=buildKey+"."+(car.revision ?? "stock");
  // A refresh can reopen this build while its original car is still running in AC.
  const [session,setSession]=useState(()=>{
    try {return sessionStorage.getItem(sessionKey) ?? "";} catch {return "";}
  });
  const testingStock=!!source && (session ? session.startsWith("stock:") : compare);
  const token=session.replace(/^stock:/,"");
  const model=testingStock ? source : car.id;
  const revision=testingStock ? undefined : car.revision;
  const draft=testingStock ? undefined : recipe;
  const resultKey=testingStock ? key(model,mode,test) : buildKey;
  useEffect(()=>{
    if (session) setCompare(testingStock);
  },[session,testingStock,setCompare]);
  const [starting,start]=useState(false);
  const [cancelling,setCancelling]=useState(false);
  const active=!!token || starting;
  const readings=live?.status==="driving" ? live : undefined;
  const stock=active && testingStock ? readings : baseline;
  const current=active && !testingStock ? readings : result;
  const run=testingStock ? stock : current;

  useEffect(()=>{
    running(active);
    return ()=>running(false);
  },[active,running]);

  useEffect(()=>{
    if (active) return;
    function escape(e:KeyboardEvent) { if(e.key==="Escape") close(); }
    window.addEventListener("keydown",escape);
    return ()=>window.removeEventListener("keydown",escape);
  },[active,close]);

  useEffect(()=>{
    if (!token) return;
    const abort=new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    let retries=0;
    async function poll() {
      const data=await get<Run & {error?:string}>("/api/garage/bench?token="+encodeURIComponent(token),abort.signal);
      if (abort.signal.aborted) return;
      if (!data && ++retries<=5) {
        timer=setTimeout(poll,1000);
        return;
      }
      retries=0;
      if (data?.model===model && (data.status==="starting" || data.status==="driving")) {
        setLive(data);
        drive({speed:data.speed,spin:data.spin});
        timer=setTimeout(poll,data.status==="starting"?1000:350);
        return;
      }
      if (data?.status==="ready" && data.model===model && data.trace.length>1) {
        if (testingStock) setBaseline(data);
        else setResult(data);
        try { localStorage.setItem(resultKey,JSON.stringify({revision,draft,run:data})); }
        catch { notify("Storage full. This run is available until you leave the test bench.","warning"); }
      } else if (data?.phase==="cancelled") {
        notify(data.message || "Run cancelled.","info");
      } else notify(data?.error ?? data?.message ?? (data ? "No complete run recorded." : "Lost connection to AC. Reopen Test bench to reconnect."));
      if (data) {
        try {sessionStorage.removeItem(sessionKey);} catch { /* Session storage may be disabled. */ }
      }
      setCancelling(false);
      setLive(undefined);
      setSession("");
      drive(stopped);
    }
    void poll();
    return ()=>{abort.abort(); clearTimeout(timer);};
  },[token,model,revision,drive,sessionKey,resultKey,draft,testingStock]);

  async function launch() {
    start(true);
    toasts.remove(BENCH_TOAST);
    drive(stopped);
    const reply=await post<{token:string}>("/api/garage/bench/start",{model,skin,mode,test,build:testingStock ? undefined : build});
    if (reply.token) {
      const next=testingStock ? "stock:"+reply.token : reply.token;
      try {sessionStorage.setItem(sessionKey,next);} catch { /* Continue without reload support. */ }
      setSession(next);
    } else notify(reply.error ?? "Could not start Assetto Corsa.");
    start(false);
  }
  async function cancel() {
    setCancelling(true);
    const reply=await post<{ok:boolean}>("/api/garage/bench/cancel",{token});
    if (!reply.ok) {
      setCancelling(false);
      notify(reply.error ?? "Could not cancel the run. Try again.");
    }
  }
  return <section className={styles.controls} aria-label="Test bench">
    <div className={styles.conditions}>Drag 2000 · Dry · 0 km/h wind</div>
    {source && <Seg className={styles.target} choices={[["build","Build"],["stock","Stock"]]}
      value={testingStock ? "stock" : "build"} disabled={active}
      onChoose={next=>setCompare(next==="stock")}/>}
    <div className={styles.fields}>
      <label>Mode<select aria-label="Mode" disabled={active} value={mode} onChange={e=>setMode(e.target.value as Mode)}>
        <option value="auto">Auto</option><option value="manual">Manual</option>
      </select></label>
      <label>Test<select aria-label="Test" disabled={active} value={test} onChange={e=>setTest(e.target.value as Test)}>
        {Object.entries(tests).map(([id,label])=><option key={id} value={id}>{label}</option>)}
      </select></label>
    </div>
    <div className={styles.notice}>
      {active && <strong role="status">{cancelling ? "Cancelling…" :
        live?.phase==="failed" || live?.phase==="cancelled" ? "Finishing…" :
        live?.message || (live?.phase ? phases[live.phase] : "Starting AC…")}</strong>}
      {mode==="manual" ? <>Drive in AC. Wait 1 s at rest. {instructions[test]} Pause in AC to stop.</> :
        <>AC accelerates, shifts and brakes automatically. Keep clear of the wheel and pedals.</>}
    </div>
    <div className={styles.actions}>
      {active ? <button onClick={cancel} disabled={!token || cancelling}>Cancel run</button> :
        <button onClick={launch} disabled={busy}>Start</button>}
    </div>
    {details && createPortal(<div className={styles.panel}>
      <div className={styles.body}>
        <div className={styles.cluster}>
          <div><strong>{run?Math.round(run.speed):"—"}</strong> km/h</div>
          <div><b>{run?Math.round(run.rpm):"—"}</b> rpm</div>
          <div><b>{run?.gear===-1?"R":run?.gear===0?"N":run?.gear ?? "—"}</b> gear</div>
        </div>
        <div className={styles.power}>Driven wheels <strong>{run?.poweredSpeed==null ? "—" : Math.round(run.poweredSpeed)} km/h</strong></div>
        <Instruments run={run}/>
        <Traction run={run}/>
        <Chart run={current} stock={stock}/>
        <table className={styles.metrics}>
          <thead><tr><th>Measurement</th>
            {source && <th>{testingStock && active ? "Stock · Live" : "Stock"}</th>}
            <th>{active && !testingStock ? "Live" : source ? "Build" : "Stock"}</th>
          </tr></thead>
          <tbody>{measurements(test).map(k=>{
            const label=k==="topSpeed" ? "Peak speed" : tests[k];
            const unit=k==="topSpeed" ? "km/h" : k==="brake80" ? "m" : "s";
            const format=(row?:Run)=>row?.[k]==null ? "—" : row[k].toFixed(unit==="s"?2:1)+" "+unit;
            return <tr key={k}><th>{label}</th>{source && <td>{format(stock)}</td>}<td>{format(current)}</td></tr>;
          })}</tbody>
        </table>
        <Wheels key={model+testingStock+active} run={run}/>
      </div>
    </div>,details)}
  </section>;
}
