import type {CSSProperties, KeyboardEvent, ReactNode} from "react";
import styles from "./Seg.module.css";

type TabList = {label: string; buttonPrefix?: string; panelPrefix?: string; testPrefix?: string};

/** Equal-width choices with a sliding highlight. A tab list also links its panels and moves focus with the arrow keys. */
export function Seg<T extends string>({choices, value, onChoose, tabs, disabled, disabledChoice, className = ""}: {
  choices: readonly (readonly [T, ReactNode])[]; value?: T | null; onChoose?: (choice: T) => void;
  tabs?: TabList; disabled?: boolean; disabledChoice?: T; className?: string;
}) {
  const index = choices.findIndex(([choice]) => choice === value);
  const keys = (event: KeyboardEvent<HTMLButtonElement>, i: number) => {
    if (!tabs || !onChoose) return;
    const enabled = choices.map((_, n) => n).filter(n => choices[n][0] !== disabledChoice);
    const count = enabled.length;
    const current = enabled.indexOf(i);
    const next = {Home: 0, End: count - 1, ArrowLeft: (current + count - 1) % count, ArrowRight: (current + 1) % count}[event.key];
    if (next === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    onChoose(choices[enabled[next]][0]);
    event.currentTarget.parentElement?.querySelectorAll("button")[enabled[next]]?.focus();
  };
  return <div className={`${styles.seg} ${tabs ? styles.tabs : styles.pills} ${className}`}
    role={tabs ? "tablist" : undefined} aria-label={tabs?.label}
    style={{"--choices": choices.length, "--selected": index} as CSSProperties}>
    {choices.map(([choice, text], i) => <button key={choice} type="button" disabled={disabled || choice === disabledChoice || !onChoose}
      role={tabs && "tab"} aria-selected={tabs && !!onChoose && value === choice} aria-pressed={tabs ? undefined : value === choice}
      id={tabs?.buttonPrefix && tabs.buttonPrefix + choice} data-testid={tabs?.testPrefix && tabs.testPrefix + choice}
      aria-controls={onChoose && tabs?.panelPrefix ? tabs.panelPrefix + choice : undefined}
      tabIndex={tabs ? (i === index ? 0 : -1) : undefined} onKeyDown={e => keys(e, i)} onClick={() => onChoose?.(choice)}>{text}</button>)}
    {index >= 0 && onChoose && <span className={styles.indicator} aria-hidden="true"
      data-testid={tabs?.testPrefix ? tabs.testPrefix + "indicator" : "choice-indicator"} />}
  </div>;
}
