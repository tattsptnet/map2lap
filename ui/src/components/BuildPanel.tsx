import {WIDTH_RANGE} from "../hooks/useNewTrack";
import type {BuildOptions} from "../types";
import {OptionSwitch} from "./OptionSwitch";
import styles from "./BuildPanel.module.css";

/** Generator settings for a new track or a rebuild. */
export function BuildPanel({options, onOptions, corridor, disabled}: {
  options: BuildOptions; onOptions: (options: Partial<BuildOptions>) => void; disabled: boolean;
  corridor?: {width: number; onWidth: (width: number) => void};
}) {
  const {terrain_cell_m: terrainCell, parked_cars: parkedCars, tree_spacing_m: treeSpacing, ground_quality: groundQuality,
         auto_stitch: autoStitch, generate_ai_line: generateAiLine} = options;
  return (
    <section className={styles.panel} data-testid="build-options" aria-labelledby="build-options-title">
      <h2 id="build-options-title" data-testid="build-options-title" className={styles.title}>Build options</h2>
      <div className={styles.row}>
        <div><b className={styles.label}>Terrain grid</b><span id="terrain-grid-hint" className={styles.detail}>
          {terrainCell === 2 ? "Standard mesh, smaller files" : "Finer mesh, larger files"}</span></div>
        <OptionSwitch label="1 m terrain grid" checked={terrainCell === 1} disabled={disabled} description="terrain-grid-hint" off="2 m" on="1 m"
                      onToggle={() => onOptions({terrain_cell_m: terrainCell === 1 ? 2 : 1})} />
      </div>
      <div className={`${styles.row} ${styles.quality}`}>
        <div><b className={styles.label}>Ground textures</b><span id="ground-quality-hint" className={styles.detail}>
          {groundQuality === "sd" ? "Standard textures, smaller files" : "Sharper ground, roads, paths and verges; more texture memory"}</span></div>
        <OptionSwitch label="HD ground textures" checked={groundQuality === "hd"} disabled={disabled} description="ground-quality-hint" off="SD" on="HD"
                      onToggle={() => onOptions({ground_quality: groundQuality === "sd" ? "hd" : "sd"})} />
      </div>
      <div className={`${styles.row} ${styles.cars}`}>
        <b className={styles.label}>Parked cars</b>
        <OptionSwitch label="Parked cars" checked={parkedCars} disabled={disabled}
                      onToggle={() => onOptions({parked_cars: !parkedCars})} />
      </div>
      <div className={`${styles.row} ${styles.sidewalks}`}>
        <div><b className={styles.label}>Infer missing sidewalks</b><span id="sidewalk-hint" className={styles.detail}>
          Add sidewalks on likely town streets where the map gives no sidewalk information.</span></div>
        <OptionSwitch label="Infer missing sidewalks" checked={options.infer_sidewalks} disabled={disabled} description="sidewalk-hint"
                      onToggle={() => onOptions({infer_sidewalks: !options.infer_sidewalks})} />
      </div>
      <div className={`${styles.row} ${styles.stitch}`}>
        <div><b className={styles.label}>Auto-Stitch</b><span id="auto-stitch-hint" className={styles.detail}>
          Experimental. Smooths bridge and tunnel joins.</span></div>
        <OptionSwitch label="Auto-Stitch" checked={autoStitch} disabled={disabled} description="auto-stitch-hint"
                      onToggle={() => onOptions({auto_stitch: !autoStitch})} />
      </div>
      {corridor && <div className={`${styles.row} ${styles.aiLine}`}>
        <div><b className={styles.label}>AI line</b><span id="ai-line-hint" className={styles.detail}>
          Generate AI line now or later in the Editor.</span></div>
        <OptionSwitch label="AI line" checked={generateAiLine} disabled={disabled} description="ai-line-hint"
                      onToggle={() => onOptions({generate_ai_line: !generateAiLine})} />
      </div>}
      {corridor && <div className={styles.corridor}>
        <div className="label-row"><span>Corridor each side</span><span className="val" data-testid="build-corridor-value">±{corridor.width} m</span></div>
        <input type="range" min={WIDTH_RANGE[0]} max={WIDTH_RANGE[1]} step={WIDTH_RANGE[2]} value={corridor.width}
               disabled={disabled} data-testid="build-corridor" aria-label="Corridor each side" onChange={e => corridor.onWidth(+e.target.value)} />
        <p className="small muted">The strip beside the road that is built in full.</p>
      </div>}
      <div className={styles.trees}>
        <div className="label-row"><span>Minimum trunk spacing</span><span className="val">{treeSpacing === 0 ? "Original" : `Min. ${treeSpacing} m`}</span></div>
        <input type="range" min={0} max={20} step={.5} value={treeSpacing} disabled={disabled}
               aria-label="Build tree minimum spacing" onChange={e => onOptions({tree_spacing_m: +e.target.value})} />
        <p className={styles.note}>Removed trees cannot be restored in the Editor.</p>
      </div>
    </section>
  );
}
