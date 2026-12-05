import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";

export type Pick = { date: string; time: string; sheet: number; at: number };

export function RunForm({
  pick, sheets, onSubmitted,
}: { pick: Pick | null; sheets: number[]; onSubmitted: () => void }) {
  const [date, setDate] = useState("");
  const [time, setTime] = useState("19:00");
  const [sheet, setSheet] = useState(1);
  const [doubles, setDoubles] = useState(false);
  const [name, setName] = useState("");
  const [preroll, setPreroll] = useState(15);
  const [duration, setDuration] = useState<number | "">("");
  const [redo, setRedo] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!pick) return;
    setDate(pick.date);
    setTime(pick.time);
    setSheet(pick.sheet);
  }, [pick]);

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
        preroll_min: preroll,
        duration_min: duration === "" ? undefined : duration,
        redo,
      });
      onSubmitted();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card" onSubmit={submit}>
      <h2>Process a game</h2>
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
        <label><input type="radio" checked={!doubles} onChange={() => setDoubles(false)} /> Fours</label>
        <label><input type="radio" checked={doubles} onChange={() => setDoubles(true)} /> Doubles</label>
      </div>
      <label>
        Name <input type="text" value={name} placeholder="e.g. Thursday Competitive" onChange={(e) => setName(e.target.value)} />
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
            <input type="number" min={30} max={300} placeholder={doubles ? "120" : "135"} value={duration}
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
      </p>
      {error && <div className="notice error">{error}</div>}
      <button className="btn primary" type="submit" disabled={busy || !date}>
        {busy ? "Adding…" : "Process game"}
      </button>
    </form>
  );
}
