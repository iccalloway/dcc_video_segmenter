import { FormEvent, useEffect, useState } from "react";
import { api, FreeGuardRule, League } from "../api";
import { gameLength, usualRule } from "../leagues";
import { RuleSelect } from "./RuleSelect";

export type Pick = { date: string; time: string; sheet: number; at: number; league?: League; minutes?: number };

const ANALYZE = "analyze-after"; // whether throws are analyzed afterwards: the last choice
const remembered = () => { try { return localStorage.getItem(ANALYZE) === "1"; } catch { return false; } };

export function RunForm({
  pick, sheets, onSubmitted,
}: { pick: Pick | null; sheets: number[]; onSubmitted: () => void }) {
  const [date, setDate] = useState("");
  const [time, setTime] = useState("19:00");
  const [sheet, setSheet] = useState(1);
  const [doubles, setDoubles] = useState(false);
  const [rule, setRule] = useState<FreeGuardRule>("four");
  const [name, setName] = useState("");
  const [league, setLeague] = useState("");         // whose settings are filled in
  const [preroll, setPreroll] = useState(15);
  const [duration, setDuration] = useState<number | "">("");
  const [redo, setRedo] = useState(false);
  const [analyze, setAnalyze] = useState(remembered);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!pick) return;
    setDate(pick.date);
    setTime(pick.time);
    setSheet(pick.sheet);
    const l = pick.league;
    // a time outside the leagues clears what a league filled in, and keeps what was typed
    if (!l && !league) return;
    const stones = l?.stones_per_end ?? 16;
    setLeague(l?.name ?? "");
    setName(l ? `${l.name} ${pick.date}` : "");
    setDoubles(stones === 10);
    setRule(l?.rule ?? usualRule(stones));
    setPreroll(l?.preroll_min ?? 15);
    setDuration(pick.minutes && pick.minutes !== gameLength(stones) ? pick.minutes : "");
  }, [pick]); // eslint-disable-line react-hooks/exhaustive-deps

  const format = (d: boolean) => {
    setDoubles(d);
    if (rule === usualRule(doubles ? 10 : 16)) setRule(usualRule(d ? 10 : 16));
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.submitJob({
        start: `${date}T${time}`,
        sheet,
        stones_per_end: doubles ? 10 : 16,
        name: name || undefined,
        rule,
        preroll_min: preroll,
        duration_min: duration === "" ? undefined : duration,
        redo,
        analyse: analyze,
      });
      try { localStorage.setItem(ANALYZE, analyze ? "1" : ""); } catch { /* it's just not remembered */ }
      onSubmitted();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card" onSubmit={submit}>
      <h2>Process a Game</h2>
      {league && <p className="muted small filled">Filled in for {league}. <a href="#leagues">Edit league</a></p>}
      <label>
        Date <input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
      </label>
      <div className="row2">
        <label>
          Draw time <input type="time" step={900} value={time} onChange={(e) => setTime(e.target.value)} required />
        </label>
        <label>
          Sheet
          <select value={sheet} onChange={(e) => setSheet(+e.target.value)}>
            {sheets.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
      </div>
      <div className="seg" role="radiogroup" aria-label="Format">
        <label><input type="radio" checked={!doubles} onChange={() => format(false)} /> Fours</label>
        <label><input type="radio" checked={doubles} onChange={() => format(true)} /> Doubles</label>
      </div>
      <label>
        Name <input type="text" value={name} placeholder="e.g. Thursday Competitive" onChange={(e) => setName(e.target.value)} />
      </label>
      <label>Free guard zone <RuleSelect value={rule} onChange={setRule} /></label>
      <label className="check">
        <input type="checkbox" checked={analyze} onChange={(e) => setAnalyze(e.target.checked)} /> Analyze Throws When Done
      </label>
      <details>
        <summary>Options</summary>
        <div className="row2">
          <label>
            Start this early (min)
            <input type="number" min={0} max={60} value={preroll} onChange={(e) => setPreroll(+e.target.value)} />
          </label>
          <label>
            Game length (min)
            <input type="number" min={30} max={300} placeholder={`${gameLength(doubles ? 10 : 16)}`} value={duration}
              onChange={(e) => setDuration(e.target.value === "" ? "" : +e.target.value)} />
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={redo} onChange={(e) => setRedo(e.target.checked)} /> Re-analyse if already processed
        </label>
      </details>
      <p className="muted small">
        The draw time can be approximate: the cut starts {preroll} minutes before it, and the throws are
        found inside. It takes about 5–10 minutes per game.
        {analyze && " You can watch the game as soon as that's done. Its throws are analyzed after any other streams, which can take another 10–20 minutes."}
      </p>
      {error && <div className="notice error">{error}</div>}
      <button className="btn primary" type="submit" disabled={busy || !date}>
        {busy ? "Adding…" : "Process Game"}
      </button>
    </form>
  );
}
