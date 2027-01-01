import { FormEvent, useEffect, useState } from "react";
import { api, League } from "../api";
import { RuleSelect } from "../components/RuleSelect";
import { DAYS, gameLength, usualRule } from "../leagues";
import { usePoll } from "../util";

const NEW: League = {
  name: "", weekday: 0, times: ["19:00"], stones_per_end: 16, rule: "four", duration_min: null, preroll_min: null,
};
const number = (v: string) => (v === "" ? null : +v);

export function LeaguesView() {
  const { data, error: loadError } = usePoll(api.leagues, 0);
  const [rows, setRows] = useState<League[] | null>(null);
  const [saved, setSaved] = useState<League[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (data) { setRows(data); setSaved(data); }
  }, [data]);

  const dirty = rows !== null && JSON.stringify(rows) !== JSON.stringify(saved);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (loadError) return <div className="notice error">{loadError}</div>;
  if (!rows) return <p className="empty">Loading…</p>;

  const change = (i: number, c: Partial<League>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...c } : r)));
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const names = rows.map((r) => r.name.trim().toLowerCase());
    const twice = rows.find((_, i) => names.indexOf(names[i]) !== i);
    if (twice) return setError(`Two leagues are called ${twice.name.trim()}.`);
    setBusy(true);
    setError("");
    try {
      const now = await api.saveLeagues(rows);
      setRows(now);
      setSaved(now);
    } catch (err) {
      setError(`The leagues weren't saved: ${(err as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="leagues" onSubmit={save}>
      <div className="bar">
        <a href="#streams" className="back">← Streams</a>
        <h1>League Settings</h1>
      </div>
      <p className="muted small">
        Each league's draws are marked on the Streams page. Clicking one fills in the form with these settings.
        Processed games follow their league's free guard zone rule, unless you pick another for a game.
      </p>
      <fieldset className="table-box" disabled={busy}>
        <table className="table">
          <thead>
            <tr>
              <th>Name</th><th>Day</th><th>Draw times</th><th>Format</th><th>Free guard zone</th>
              <th title="Left empty, a game lasts the usual time, or until the next draw if that comes sooner">Game length (min)</th>
              <th title="How long before the draw time the video starts, for games that start early">Start early (min)</th>
              <th><span className="unseen">Remove</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((l, i) => (
              <tr key={i}>
                <td>
                  <input type="text" required pattern=".*\S.*" maxLength={80} value={l.name} aria-label="Name"
                    placeholder="e.g. Thursday Competitive" onChange={(e) => change(i, { name: e.target.value })} />
                </td>
                <td>
                  <select value={l.weekday} aria-label="Day" onChange={(e) => change(i, { weekday: +e.target.value })}>
                    {DAYS.map((d, n) => <option key={d} value={n}>{d}</option>)}
                  </select>
                </td>
                <td>
                  <div className="times">
                    {l.times.map((t, n) => (
                      <span className="time" key={n}>
                        <input type="time" required value={t} aria-label={`Draw ${n + 1}`}
                          onChange={(e) => change(i, { times: l.times.map((x, m) => (m === n ? e.target.value : x)) })} />
                        {l.times.length > 1 && (
                          <button type="button" className="link" aria-label={`Remove draw ${n + 1}`} title="Remove this draw"
                            onClick={() => change(i, { times: l.times.filter((_, m) => m !== n) })}>×</button>
                        )}
                      </span>
                    ))}
                    {l.times.length < 12 && (
                      <button type="button" className="round" aria-label="Add a draw" title="Add a draw"
                        onClick={() => change(i, { times: [...l.times, ""] })}>+</button>
                    )}
                  </div>
                </td>
                <td>
                  <select value={l.stones_per_end} aria-label="Format" onChange={(e) => {
                    const stones = +e.target.value as 16 | 10;
                    // the usual rule goes with the format; one that was picked stays
                    change(i, { stones_per_end: stones, rule: l.rule === usualRule(l.stones_per_end) ? usualRule(stones) : l.rule });
                  }}>
                    <option value={16}>Fours</option>
                    <option value={10}>Doubles</option>
                  </select>
                </td>
                <td><RuleSelect value={l.rule} onChange={(rule) => change(i, { rule })} /></td>
                <td>
                  <input type="number" min={30} max={300} aria-label="Game length (min)" placeholder={`${gameLength(l.stones_per_end)}`}
                    value={l.duration_min ?? ""} onChange={(e) => change(i, { duration_min: number(e.target.value) })} />
                </td>
                <td>
                  <input type="number" min={0} max={60} aria-label="Start early (min)" placeholder="15"
                    value={l.preroll_min ?? ""} onChange={(e) => change(i, { preroll_min: number(e.target.value) })} />
                </td>
                <td>
                  <button type="button" className="round remove" aria-label={`Remove ${l.name || "this league"}`} title="Remove this league"
                    onClick={() => setRows(rows.filter((_, j) => j !== i))}>−</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </fieldset>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="bar">
        <button type="button" className="btn" onClick={() => setRows([...rows, NEW])}>Add league</button>
        <span className="grow" />
        {dirty && <span className="muted small">Not saved yet</span>}
        {dirty && <button type="button" className="btn" onClick={() => { setRows(saved); setError(""); }}>Undo changes</button>}
        <button className="btn primary save" type="submit" disabled={!dirty || busy}>{busy ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}
