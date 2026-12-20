import {useId, useRef} from "react";
import styles from "./SuspensionHint.module.css";

/** Share the explanation between the visible term and its slider or section button. */
export function useSuspensionHint(label:string, text:string, fixed=false) {
  const id = useId();
  const tip = useRef<HTMLSpanElement>(null);
  const show = () => tip.current?.showPopover();
  const hide = () => tip.current?.hidePopover();
  function onFocus(event:React.FocusEvent<HTMLElement>) {
    if (event.currentTarget.matches(":focus-visible")) show();
  }
  const focus = {"aria-describedby":id, onFocus, onBlur:hide};
  const term = <span className={styles.wrap}>
    <span className={styles.term} onMouseEnter={show} onMouseLeave={hide}
      {...(fixed ? {...focus,tabIndex:0} : {})}>{label}</span>
    <span className={styles.tip} id={id} role="tooltip" popover="hint" ref={tip}>{text}</span>
  </span>;
  return {term,focus};
}
