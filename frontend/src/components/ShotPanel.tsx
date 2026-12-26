import { useState } from "react";
import { FreeGuardRule, Shot } from "../api";
import { PopOut } from "./PopOut";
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
  const links = (
    <div className="bar tight shot-links">
      <b>Stones</b>
      <span className="status">Experimental</span>
      <span className="grow" />
      {shot && (
        <PopOut label="Legend" className="legend-out" link hover><ShotLegend guards={shots.rule !== "off"} /></PopOut>
      )}
      <button className="link small" onClick={onHide}>Hide</button>
    </div>
  );
  return (
    <section className="shot-panel" aria-label="Stones">
      {shot ? <ShotDiagram shot={shot} when={when} onWhen={setWhen}>{links}</ShotDiagram> : (<>
        <div className="shot-empty">
          {!clip ? "Select a throw to see what it did"
            : shots.running === clip ? "Finding the stones…"
            : shots.queue.includes(clip) ? "Waiting to be analysed"
            : analyse}
        </div>
        {links}
      </>)}
      {shots.error && <div className="notice error" role="alert">{shots.error}</div>}
      {shots.failed[clip] && <div className="notice error" role="alert">{shots.failed[clip]}</div>}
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

/** What the throw did in words, under the video. */
export function ShotNotes({ shot, gameId }: { shot: Shot; gameId: string }) {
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
    </div>
  );
}
