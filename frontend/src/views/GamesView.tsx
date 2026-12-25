import { GameSummary } from "../api";
import { isActive, RerunButton, RerunStatus, useGameJobs } from "../components/Rerun";
import { fmtDraw } from "../util";

export function GamesView({ games, error, reload }: { games: GameSummary[] | null; error: string; reload: () => void }) {
  const jobs = useGameJobs(reload);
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
      <div className="games">
        {games?.map((g) => (
          <a key={g.id} className="gcard" href={`#game/${g.id}`}>
            <div className="when">{fmtDraw(g.draw)} · Sheet {g.sheet}</div>
            <div className="title">
              {g.name} <RerunStatus job={jobs.byGame.get(g.id)} />
              {g.outdated && !isActive(jobs.byGame.get(g.id)) && <span className="status old">Older detection</span>}
            </div>
            <div className="stats">
              <span><b>{g.ends}</b> ends</span>
              <span><b>{g.throws}</b> throws</span>
              <span><b>{g.clips}</b> clips</span>
              {g.corrections?.state === "applied" && g.corrections.rows > 0 && <span className="ok-text">Corrected</span>}
              {(g.corrections?.state === "waiting" || g.corrections?.state === "failed") && (
                <span className="warn-text">Corrections not applied</span>
              )}
              {g.checks > 0 && <span className="warn-text">{g.checks} end{g.checks > 1 ? "s" : ""} to check</span>}
            </div>
          </a>
        ))}
      </div>
    </>
  );
}
