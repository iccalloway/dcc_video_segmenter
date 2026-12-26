import { api, GameSummary } from "../api";
import { fmtDraw, usePoll } from "../util";

/** Which game to correct, with progress. */
export function LabelsView({ games, error }: { games: GameSummary[] | null; error: string }) {
  const progress = usePoll(api.labelProgress, 0);
  const done = progress.data ?? {};
  // started games first, then newest first (the order games come in)
  const sorted = [...(games ?? [])].sort((a, b) => Number(b.id in done) - Number(a.id in done));
  return (
    <>
      <div className="bar">
        <h1>Manual corrections</h1>
        <span className="muted">Watch and correct the detected throws. Corrections change the game's throw list, clips and downloads.</span>
      </div>
      {(error || progress.error) && <div className="notice error">{error || progress.error}</div>}
      {games && !games.length && (
        <p className="empty">No games yet. Pick one on the <a href="#streams">Streams</a> page.</p>
      )}
      <div className="games">
        {progress.data && sorted.map((g) => {
          const p = done[g.id];
          return (
            <a key={g.id} className="gcard" href={`#corrections/${g.id}`}>
              <div className="when">{fmtDraw(g.draw)} · Sheet {g.sheet}</div>
              <div className="title">{g.name}</div>
              {p ? (
                <>
                  <progress max={p.rows} value={p.checked} />
                  <div className="stats"><span><b>{p.checked}</b> of {p.rows} rows checked</span></div>
                </>
              ) : (
                <div className="stats"><span>Not started · {g.throws} throws detected</span></div>
              )}
              {!g.has_game_video && <div className="stats warn-text">Full game video missing</div>}
            </a>
          );
        })}
      </div>
    </>
  );
}
