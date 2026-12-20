import {OptionSwitch} from "./OptionSwitch";
import styles from "./AutoTuneSwitch.module.css";

export type TunePanel = {tuneOpen:boolean; setTuneOpen:(value:boolean)=>void};

export function AutoTuneSwitch({label, hint, tuneOpen, setTuneOpen, disabled}:TunePanel & {
  label:string; hint:string; disabled?:boolean;
}) {
  return <div className={styles.bar} title={hint}>
    <strong>Auto Tune</strong>
    <OptionSwitch label={label} checked={tuneOpen} disabled={disabled} onToggle={()=>setTuneOpen(!tuneOpen)}/>
  </div>;
}
