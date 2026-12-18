import {useState} from "react";
import styles from "./LayoutMap.module.css";

/** The driving map of an installed track without a place on earth. The parent keys it by track and layout. */
export function LayoutMap({src, title}: {src: string; title: string}) {
  const [missing, setMissing] = useState(false);
  return <section className={styles.map} aria-label="Track layout">
    {missing ? <p>Layout map unavailable.</p> :
      <img src={src} alt={`${title} layout`} onError={() => setMissing(true)} />}
  </section>;
}
