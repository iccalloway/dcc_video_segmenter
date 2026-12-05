import { GameSummary } from "../api";
import { fmtDraw } from "../util";

export function GamesView({ games, error }: { games: GameSummary[] | null; error: string }) {
  return (
    <>
      <div className="bar"><h1>Processed games</h1></div>
      {error && <div className="notice error">{error}</div>}
      {games && !games.length && (
        <p className="empty">No games yet. Pick one on the <a href="#streams">Streams</a> page.</p>
      )}
      <div className="games">
        {games?.map((g) => (
          <a key={g.id} className="gcard" href={`#game/${g.id}`}>
            <div className="when">{fmtDraw(g.draw)} · Sheet {g.sheet}</div>
            <div className="title">{g.name}</div>
            <div className="stats">
              <span><b>{g.ends}</b> ends</span>
              <span><b>{g.throws}</b> throws</span>
              <span><b>{g.clips}</b> clips</span>
              {g.checks > 0 && <span className="warn-text">{g.checks} end{g.checks > 1 ? "s" : ""} to check</span>}
            </div>
          </a>
        ))}
      </div>
    </>
  );
}
