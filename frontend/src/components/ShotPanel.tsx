import { useState } from "react";
import { FreeGuardRule, Shot } from "../api";
import { PopOut } from "./PopOut";
import { protectedOut, ShotDiagram, ShotLegend, When } from "./ShotDiagram";
import { ShotResults } from "./shots";

/** The stones before and after the chosen throw, beside the video. */
export function ShotPanel({ shots, clip }: { shots: ShotResults; clip: string }) {
  const [when, setWhen] = useState<When>("after");
  const shot = shots.results[clip];
  const links = (
    <div className="bar tight shot-links">
      <span className="status">Experimental</span>
      <span className="grow" />
      {shot && (
        <>
          <PopOut label="Legend" className="legend-out" link hover><ShotLegend guards={shots.rule !== "off"} /></PopOut>
          <button className="link small" disabled={shots.busy} onClick={() => shots.analyse([clip])}>
            {shots.running === clip ? "Analyzing…" : "Analyze again"}
          </button>
        </>
      )}
    </div>
  );
  return (
    <section className="shot-panel" aria-label="Throw analysis">
      {shot ? <ShotDiagram shot={shot} when={when} onWhen={setWhen}>{links}</ShotDiagram> : (<>
        <div className="shot-empty">
          {!clip ? "Select a throw to see what it did"
            : shots.running === clip ? "Finding the stones…"
            : shots.queue.includes(clip) ? "Waiting to be analyzed"
            : <button className="btn primary" disabled={shots.busy} onClick={() => shots.analyse([clip])}>Analyze this throw</button>}
        </div>
        {links}
      </>)}
      {shots.error && <div className="notice error" role="alert">{shots.error}</div>}
      {shots.failed[clip] && <div className="notice error" role="alert">{shots.failed[clip]}</div>}
    </section>
  );
}

/** Which stones are protected early in an end, for the whole game. */
export function GuardRule({ shots }: { shots: ShotResults }) {
  if (!shots.rule) return null;
  return (
    <select value={shots.rule} disabled={shots.busy} aria-label="Free guard zone"
      onChange={(e) => shots.setRule(e.target.value as FreeGuardRule)}
      title="Which stones can't be taken out early in an end. Four rock: the other team's guards, until stone 5. Five rock: until stone 6. Doubles (modified free guard zone): any stone, until stone 4.">
      <option value="four">Four rock</option>
      <option value="five">Five rock</option>
      <option value="doubles">Doubles</option>
      <option value="off">Don't check</option>
    </select>
  );
}

/** Under the video: only what the throw list and the drawing can't say, so usually nothing. */
export function ShotNotes({ shot, gameId }: { shot: Shot; gameId: string }) {
  const early = protectedOut(shot);
  const correct = (text: string) => <a href={`#corrections/${gameId}`}>{text}</a>;
  const notes = [
    shot.colour !== shot.listed && <>The throw list says {shot.listed}, but a {shot.colour} stone arrived. {correct("Correct it")}</>,
    shot.too_many && <>More stones are in play than have been thrown: the throw list may be missing a throw. {correct("Check it")}</>,
    !shot.sure && <>Best guess: {shot.extra
      ? "a stone turned up that this throw doesn't explain."
      : "another stone of the same colour moved too, so which is which isn't certain."}</>,
    early,
  ].filter(Boolean);
  if (!notes.length) return null;
  return <ul className="shot-notes warn-text">{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>;
}
