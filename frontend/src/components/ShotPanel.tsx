import { useState } from "react";
import { FreeGuardRule, Shot } from "../api";
import { describeFully, ShotDiagram, ShotLegend, When } from "./ShotDiagram";
import { ShotResults } from "./shots";

/** The stones before and after the chosen throw, beside the video. */
export function ShotPanel({ shots, clip, onHide }: { shots: ShotResults; clip: string; onHide: () => void }) {
  const [when, setWhen] = useState<When>("after");
  const shot = shots.results[clip];
  const analyse = (
    <button className={`btn${shot ? "" : " primary"}`} disabled={shots.busy} onClick={() => shots.analyse([clip])}>
      {shot ? "Analyse again" : "Analyse this throw"}
    </button>
  );
  return (
    <section className="shot-panel" aria-label="Stones">
      <div className="bar tight">
        <b>Stones</b>
        <span className="status">Experimental</span>
        <span className="grow" />
        <button className="link small" onClick={onHide}>Hide</button>
      </div>
      {shots.error && <div className="notice error" role="alert">{shots.error}</div>}
      {shots.failed[clip] && <div className="notice error" role="alert">{shots.failed[clip]}</div>}
      {shot ? <ShotDiagram shot={shot} when={when} onWhen={setWhen} /> : (
        <div className="shot-empty">
          {!clip ? "Select a throw to see what it did"
            : shots.running === clip ? "Finding the stones…"
            : shots.queue.includes(clip) ? "Waiting to be analysed"
            : analyse}
        </div>
      )}
      <div className="shot-foot">
        {shots.rule && (
          <label className="rule" title="Which stones can't be taken out early in an end. Four rock: the other team's guards, until stone 5. Five rock: until stone 6. Doubles (modified free guard zone): any stone, until stone 4.">
            Free guard zone
            <select value={shots.rule} disabled={shots.busy} onChange={(e) => shots.setRule(e.target.value as FreeGuardRule)}>
              <option value="four">Four rock</option>
              <option value="five">Five rock</option>
              <option value="doubles">Doubles</option>
              <option value="off">Don't check</option>
            </select>
          </label>
        )}
        {shot && (shots.running === clip ? <span className="muted small">Analysing…</span> : analyse)}
      </div>
    </section>
  );
}

/** What the throw did in words, and what the drawing's marks mean, under the video. */
export function ShotNotes({ shot, gameId, guards, legend, onLegend }:
  { shot: Shot; gameId: string; guards: boolean; legend: boolean; onLegend: (open: boolean) => void }) {
  return (
    <div className="shot-notes">
      <p className="shot-text">
        {!shot.sure && <b>Best guess: </b>}{describeFully(shot)}
        {shot.colour !== shot.listed && (
          <span className="warn-text"> · The throw list says {shot.listed}, but a {shot.colour} stone arrived.{" "}
            <a href={`#corrections/${gameId}`}>Correct it</a></span>
        )}
        {shot.too_many && (
          <span className="warn-text"> More stones are in play than have been thrown: the throw list may be missing a throw.{" "}
            <a href={`#corrections/${gameId}`}>Check it</a></span>
        )}
        {!shot.sure && (
          <span className="warn-text"> {shot.extra
            ? "A stone turned up that this throw doesn't explain."
            : "Another stone of the same colour moved too, so which is which isn't certain."}</span>
        )}
      </p>
      <details open={legend} onToggle={(e) => onLegend(e.currentTarget.open)}>
        <summary>Legend</summary>
        <ShotLegend guards={guards} />
      </details>
    </div>
  );
}
