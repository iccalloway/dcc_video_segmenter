import { useState } from "react";
import { Shot } from "../api";
import { AnalyzeButton } from "./AnalyzeButton";
import { PopOut } from "./PopOut";
import { RuleSelect } from "./RuleSelect";
import { notDrawn, protectedOut, ShotDiagram, ShotLegend, When } from "./ShotDiagram";
import { ShotResults } from "./shots";

/** The stones before and after the chosen throw, beside the video. */
export function ShotPanel({ shots, clip }: { shots: ShotResults; clip: string }) {
  const [when, setWhen] = useState<When>("after");
  const shot = shots.results[clip], wrong = shots.flagged.includes(clip);
  const links = (
    <div className="bar tight shot-links">
      <span className="status">Experimental</span>
      <span className="grow" />
      {shot && (
        <>
          <button className={`link small flag${wrong ? " on" : ""}`} aria-pressed={wrong} onClick={() => shots.flag(clip, !wrong)}
            title={wrong ? "Marked as looking wrong. Click to take that back." : "Mark this drawing as wrong, so the analysis can be improved"}>{wrong ? "⚑ Wrong" : "Looks Wrong"}</button>
          <PopOut label="Legend" className="legend-out" link hover><ShotLegend guards={shots.rule !== "off"} /></PopOut>
          <AnalyzeButton shots={shots} by={`throw ${clip}`} clips={[clip]} className="link small" title="Analyze this throw again">Re-Analyze</AnalyzeButton>
        </>
      )}
    </div>
  );
  return (
    <section className="shot-panel" aria-label="Throw analysis">
      {shot ? <ShotDiagram shot={shot} when={when} onWhen={setWhen}>{links}</ShotDiagram> : (<>
        <div className="shot-empty">
          {!clip ? "Select a throw to see what it did"
            : shots.running.includes(clip) ? "Finding the stones…"
            : shots.queue.includes(clip) ? "Waiting to be analyzed"
            : <AnalyzeButton shots={shots} by={`throw ${clip}`} clips={[clip]} className="btn primary">Analyze Throw</AnalyzeButton>}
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
  return <RuleSelect value={shots.rule} disabled={shots.busy} onChange={shots.setRule} />;
}

/** Beside the player's buttons: only what the throw list and the drawing can't say, so usually nothing. */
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
    ...notDrawn(shot),
  ].filter(Boolean);
  if (!notes.length) return null;
  return <ul className="shot-notes warn-text">{notes.map((n, i) => <li key={i}>{n} </li>)}</ul>;
}
