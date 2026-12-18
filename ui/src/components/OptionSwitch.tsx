import styles from "./OptionSwitch.module.css";

export function OptionSwitch({label, checked, onToggle, disabled, description, off = "Off", on = "On"}: {
  label: string; checked: boolean; onToggle: () => void; disabled?: boolean; description?: string; off?: string; on?: string;
}) {
  return <div className={styles.choice}>
    <span className={!checked ? styles.active : ""}>{off}</span>
    <button type="button" role="switch" aria-label={label} aria-checked={checked} aria-describedby={description}
            disabled={disabled} className={styles.toggle} onClick={onToggle}><span /></button>
    <span className={checked ? styles.active : ""}>{on}</span>
  </div>;
}
