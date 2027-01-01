import { useEffect } from "react";
import { GameSummary } from "../api";
import { isActive } from "../components/activity";
import { RerunButton, RerunStatus, useGameJobs } from "../components/Rerun";
import { undated, fmtDraw } from "../util";

export function GamesView({ games, error, reload }: { games: GameSummary[] | null; error: string; reload: () => void }) {
  const jobs = useGameJobs(reload);
  useEffect(() => { reload(); }, [reload]); // coming back from a game: show what was just corrected
  const old = (games ?? []).filter((g) => g.outdated && g.has_game_video && !isActive(jobs.byGame.get(g.id)));
  return (
    <>
      <div className="bar"><h1>Processed games</h1></div>
      {error && <div className="notice error">{error}</div>}
      {old.length > 0 && (
        <div className="notice rerun">
          <span>
            Throw detection has improved since {old.length === 1 ? "1 game was" : `${old.length} games were`} processed.
          </span>
          <RerunButton games={old} text={old.length === 1 ? "Re-run it" : `Re-run all ${old.length}`} onQueued={jobs.reload} />
        </div>
      )}
      {games && !games.length && (
        <p className="empty">No games yet. Pick one on the <a href="#streams">Streams</a> page.</p>
      )}
      {games && games.length > 0 && (
        <div className="table-box">
          <table className="table games">
            <thead>
              <tr>
                <th>Game</th><th>Draw</th><th className="n">Sheet</th><th className="n">Ends</th><th className="n">Throws</th>
                <th>Notes</th><th aria-label="Corrections and flagged analyses" />
              </tr>
            </thead>
            <tbody>
              {games.map((g) => {
                const job = jobs.byGame.get(g.id);
                return (
                  <tr key={g.id} onClick={(e) => {
                    // the whole row opens the game, besides its own links
                    if (!(e.target as HTMLElement).closest("a, button") && !getSelection()?.toString()) window.location.hash = `game/${g.id}`;
                  }}>
                    {/* the draw is in the next column */}
                    <td><a className="title" href={`#game/${g.id}`}>{undated(g)}</a></td>
                    <td className="when">{fmtDraw(g.draw)}</td>
                    <td className="n">{g.sheet}</td>
                    <td className="n">{g.ends}</td>
                    <td className="n">{g.throws}</td>
                    <td>
                      <div className="notes">
                        <RerunStatus job={job} />
                        {g.outdated && !isActive(job) && <span className="status old">Older detection</span>}
                        {g.checks > 0 && <span className="warn-text">{g.checks} end{g.checks > 1 ? "s" : ""} to check</span>}
                        <Corrections game={g} />
                      </div>
                    </td>
                    <td>
                      <div className="row-tools">
                        <a className="btn" href={`#corrections/${g.id}`}><span>Correct<span className="wide"> Throws</span></span></a>
                        {g.flagged > 0 && <a className="btn" href={`#flagged/${g.id}`}><span>Flagged<span className="wide"> Analyses</span> ({g.flagged})</span></a>}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** How far a game's manual corrections are. */
function Corrections({ game: g }: { game: GameSummary }) {
  const c = g.corrections;
  const started = c !== null && c.rows > 0;
  const all = started && c.checked === c.rows;
  return (
    <>
      {started && (all
        ? <span className="ok-text">All {c.rows} throws checked</span>
        : <span className="muted"><progress max={c.rows} value={c.checked} aria-hidden="true" /> {c.checked} of {c.rows} throws checked</span>)}
      {(c?.state === "waiting" || c?.state === "failed") && <span className="warn-text" title={c.error || undefined}>Corrections not applied</span>}
      {c?.state === "updating" && <span className="muted">Applying corrections…</span>}
      {!g.has_game_video && <span className="warn-text">Full game video missing</span>}
    </>
  );
}
