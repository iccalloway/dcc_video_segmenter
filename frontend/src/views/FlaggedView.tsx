import { useCallback, useEffect, useRef, useState } from "react";
import { api, Marked, media, Shot } from "../api";
import { isActive, useActivity } from "../components/activity";
import { AnalyzeIcon } from "../components/AnalyzeIcon";
import { describeFully, ShotDiagram, When } from "../components/ShotDiagram";
import { ago, fmtDraw, undated } from "../util";

const throwName = (clip: string) => clip.replace(/^E0*(\d+)_S0*(\d+).*$/, "End $1, S$2");

/** The flagged analyses, of one game or all: their drawings: as they were, and what the analysis says now. */
export function FlaggedView({ id }: { id: string }) {
  const { analyses, reload } = useActivity();
  const [marks, setMarks] = useState<Marked[] | null>(null);
  const [error, setError] = useState("");
  const [asking, setAsking] = useState(false);
  const latest = useRef(0);

  /** Show what the server answers, unless something asked later has been answered already. */
  const show = useCallback(async (answer: Promise<Marked[]>) => {
    const n = ++latest.current;
    try {
      const m = await answer;
      if (n === latest.current) setMarks(m);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  const done = analyses.map((b) => `${b.id}:${b.done}`).join();    // each analysis that's finished may change one
  useEffect(() => { show(api.marked()); }, [show, done]);

  const active = analyses.filter((b) => isActive(b) && !b.cancelling);
  const progress = (m: Marked) => {
    const mine = active.filter((b) => b.game_id === m.game_id);
    return mine.some((b) => b.running === m.clip) ? "Analyzing…" : mine.some((b) => !b.background && b.clips.includes(m.clip)) ? "Waiting…" : "";
  };
  const failed = (m: Marked) => analyses.find((b) => b.game_id === m.game_id && !isActive(b))?.failed[m.clip] ?? "";

  const shown = (marks ?? []).filter((m) => !id || m.game_id === id);
  const games = [...new Set(shown.map((m) => m.game_id))].map((g) => shown.filter((m) => m.game_id === g));
  // what was analyzed anew already only needs a look
  const again = shown.filter((m) => (m.state === "same" || m.state === "none") && !progress(m));
  const changed = shown.filter((m) => m.state === "changed").length;

  const analyze = async (which: Marked[]) => {
    setAsking(true);
    setError("");
    try {
      for (const g of new Set(which.map((m) => m.game_id))) {
        const clips = which.filter((m) => m.game_id === g).map((m) => m.clip);
        await api.analyseShots(g, clips, clips.length === 1 ? `throw ${clips[0]}` : "flagged");
      }
    } catch (e) {
      setError((e as Error).message);
    }
    await reload();
    setAsking(false);
  };

  return (
    <div className="flagged-page">
      <div className="bar">
        <a href="#games" className="back">← Games</a>
        <h1>Flagged Analyses</h1>
        {id && games[0] && <span className="muted">{undated(games[0][0])}, {fmtDraw(games[0][0].draw)}</span>}
        {id && <a href="#flagged">Show all games</a>}
        <span className="grow" />
        {again.length > 1 && (
          <button className="btn" disabled={asking} onClick={() => analyze(again)} title="Takes a few seconds each, and carries on if you leave this page">
            <AnalyzeIcon /> <span>Re-Analyze All {again.length}</span>
          </button>
        )}
      </div>
      <p className="muted small">
        Throw analyses that someone flagged as wrong. After the analysis has been improved, re-analyze them here to see whether it gets them right.
        {changed > 0 && <b> {changed === 1 ? "1 has changed since it was" : `${changed} have changed since they were`} flagged: check {changed === 1 ? "it" : "them"}.</b>}
      </p>
      {error && <div className="notice error" role="alert">{error}</div>}
      {!marks && !error && <p className="empty">Loading…</p>}
      {marks && !shown.length && <p className="empty">No analyses are flagged{id ? " in this game" : ""}. When a drawing is wrong, press Flag Analysis under it on the game's page.</p>}
      {games.map((ms) => (
        <section key={ms[0].game_id} className="flagged-game">
          {!id && <h2><a href={`#game/${ms[0].game_id}`}>{undated(ms[0])}</a> <span className="muted small">{fmtDraw(ms[0].draw)} · Sheet {ms[0].sheet}</span></h2>}
          {ms.map((m) => (
            <Mark key={m.key} m={m} progress={progress(m)} failed={failed(m)} asking={asking} onAnalyze={() => analyze([m])}
              onNote={(note) => show(api.noteMarked(m.game_id, m.key, note))}
              onRemove={() => show(api.unmark(m.game_id, m.key))}
              onStill={() => show(api.flagShot(m.game_id, m.clip, true).then(api.marked))} />
          ))}
        </section>
      ))}
    </div>
  );
}

const STATE: Record<Marked["state"], string> = {
  same: "",
  changed: "Changed since",
  none: "Not analyzed since the analysis was improved",
  gone: "This throw has been corrected since, so the drawing is no longer used",
};

function Mark({ m, progress, failed, asking, onAnalyze, onNote, onRemove, onStill }: {
  m: Marked; progress: string; failed: string; asking: boolean;
  onAnalyze: () => void; onNote: (note: string) => void; onRemove: () => void; onStill: () => void;
}) {
  const [when, setWhen] = useState<When>("after");
  const [note, setNote] = useState(m.note);
  // saved shortly after typing, or when leaving the page before that
  const timer = useRef(0);
  const unsaved = useRef<(() => void) | null>(null);
  const save = () => { window.clearTimeout(timer.current); unsaved.current?.(); unsaved.current = null; };
  const write = (text: string) => {
    setNote(text);
    unsaved.current = () => onNote(text);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(save, 600);
  };
  useEffect(() => save, []);
  const changed = m.state === "changed" && m.now;

  return (
    <article className="mark" aria-label={throwName(m.clip)}>
      <div className="mark-side">
        <div className="mark-head">
          <i className={`swatch ${m.marked.listed}`} /> <b>{throwName(m.clip)}</b>
          <span className="muted small">Flagged {ago(new Date(m.at).getTime() / 1000)}</span>
          {STATE[m.state] && <span className={`small ${changed ? "warn-text" : "muted"}`}>{STATE[m.state]}</span>}
        </div>
        {m.state !== "gone" && <video key={m.clip} src={media.clip(m.game_id, m.clip)} controls preload="none" playsInline />}
        <label className="small">What's wrong?
          <input type="text" value={note} maxLength={500} placeholder="e.g. The yellow guard is missing" onChange={(e) => write(e.target.value)} onBlur={save} />
        </label>
        <div className="mark-tools">
          {changed ? <>
            <button className="btn primary" onClick={onRemove} title="The new drawing is right: remove the flag">Fixed</button>
            <button className="btn" onClick={onStill} title="Keep it flagged, with the new drawing">Still Wrong</button>
          </> : m.state !== "gone" && (
            <button className="btn" disabled={asking || !!progress} onClick={onAnalyze}><AnalyzeIcon /> <span>{progress || "Re-Analyze"}</span></button>
          )}
          {!changed && <button className="link small" onClick={onRemove}>Remove Flag</button>}
        </div>
        {failed && !progress && <div className="err-text small">{failed}</div>}
      </div>
      <Drawing title={changed ? "When flagged" : ""} shot={m.marked} when={when} onWhen={setWhen} />
      {changed && m.now && <Drawing title="Now" shot={m.now} when={when} onWhen={setWhen} />}
    </article>
  );
}

function Drawing({ title, shot, when, onWhen }: { title: string; shot: Shot; when: When; onWhen: (w: When) => void }) {
  return (
    <figure>
      {title && <figcaption className="small">{title}</figcaption>}
      <ShotDiagram shot={shot} when={when} onWhen={onWhen} />
      <div className="small muted">{describeFully(shot)}</div>
    </figure>
  );
}
