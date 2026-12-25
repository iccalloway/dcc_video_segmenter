import { useEffect, useMemo, useRef, useState } from "react";
import { api, GameSummary, media, Shot, Throw } from "../api";
import { describe, describeFully, ShotDiagram } from "../components/ShotDiagram";
import { fmtDraw, usePoll } from "../util";

/** Which game to look at. */
export function ShotsView({ games, error }: { games: GameSummary[] | null; error: string }) {
  return (
    <>
      <div className="bar">
        <h1>Shots</h1>
        <span className="status">Experimental</span>
        <span className="muted">See where the stones were before and after each throw.</span>
      </div>
      {error && <div className="notice error">{error}</div>}
      {games && !games.length && (
        <p className="empty">No games yet. Pick one on the <a href="#streams">Streams</a> page.</p>
      )}
      <div className="games">
        {games?.map((g) => (
          <a key={g.id} className="gcard" href={`#shots/${g.id}`}>
            <div className="when">{fmtDraw(g.draw)} · Sheet {g.sheet}</div>
            <div className="title">{g.name}</div>
            <div className="stats"><span><b>{g.clips}</b> clips</span></div>
          </a>
        ))}
      </div>
    </>
  );
}

/** The clips of one game, and the before and after of the chosen one. */
export function ShotView({ id }: { id: string }) {
  const { data: game, error } = usePoll(() => api.game(id), 0);
  const saved = usePoll(() => api.shots(id), 0);
  const [fresh, setFresh] = useState<Record<string, Shot>>({});
  const [failed, setFailed] = useState<Record<string, string>>({});
  const [clip, setClip] = useState("");
  const [running, setRunning] = useState("");
  const [queue, setQueue] = useState<string[]>([]);
  const total = useRef(0);

  const shots: Record<string, Shot> = { ...saved.data, ...fresh };
  const rows = useMemo(() => (game?.rows ?? []).filter((r) => r.clip && !r.flag.startsWith("suspect")), [game]);
  const ends = useMemo(() => {
    const m = new Map<string, Throw[]>();
    rows.forEach((r) => m.set(r.end, [...(m.get(r.end) ?? []), r]));
    return [...m.entries()];
  }, [rows]);
  const current = rows.find((r) => r.clip === clip) ?? rows[0];

  // one clip at a time; the queue is how a whole end is analysed
  useEffect(() => {
    if (running || !queue.length) return;
    const [next, ...rest] = queue;
    setRunning(next);
    setQueue(rest);
    api.analyseShot(id, next)
      .then((s) => {
        setFresh((f) => ({ ...f, [next]: s }));
        setFailed(({ [next]: _, ...f }) => f);
      }, (e: Error) => setFailed((f) => ({ ...f, [next]: e.message })))
      .finally(() => setRunning(""));
  }, [queue, running]);

  const analyse = (clips: string[]) => {
    total.current = clips.length;
    setQueue(clips);
  };
  const step = (d: number) => {
    const i = rows.findIndex((r) => r.clip === current?.clip);
    const to = rows[Math.min(rows.length - 1, Math.max(0, i + d))];
    if (to) setClip(to.clip);
  };
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLVideoElement) return;
      if (e.key === "ArrowRight") step(1);
      if (e.key === "ArrowLeft") step(-1);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  if (error || saved.error) return <div className="notice error">{error || saved.error}</div>;
  if (!game || !saved.data) return <p className="empty">Loading…</p>;
  if (!current) return <p className="empty">This game has no clips.</p>;

  const shot = shots[current.clip];
  const busy = running !== "" || queue.length > 0;
  return (
    <>
      <div className="bar">
        <a href="#shots" className="back">← Shots</a>
        <h1>{game.name}</h1>
        <span className="muted">Sheet {game.sheet} · {fmtDraw(game.draw)}</span>
        <span className="status">Experimental</span>
      </div>
      <div className="layout-game shot-view">
        <div>
          <div className="player-bar">
            <span className="now">
              End {current.end}, stone {current.stone}
              {current.team && <span className={`swatch inline ${current.team}`} />}
            </span>
            <button className="btn" onClick={() => step(-1)} title="Previous throw (←)">←</button>
            <button className="btn" onClick={() => step(1)} title="Next throw (→)">→</button>
            <button className={`btn${shot ? "" : " primary"}`} disabled={busy} onClick={() => analyse([current.clip])}>
              {running === current.clip ? "Analysing…" : shot ? "Analyse again" : "Analyse this throw"}
            </button>
          </div>
          {failed[current.clip] && <div className="notice error" role="alert">{failed[current.clip]}</div>}
          <div className="shot-row">
            <div className="player">
              <video key={current.clip} src={media.clip(game.id, current.clip)} controls playsInline muted preload="metadata" />
            </div>
            {shot ? (
              <div>
                <p className="shot-text">
                  {!shot.sure && <b>Best guess: </b>}{describeFully(shot)}
                  {shot.colour !== shot.listed && (
                    <span className="warn-text"> · The throw list says {shot.listed}, but a {shot.colour} stone arrived.{" "}
                      <a href={`#corrections/${game.id}`}>Correct it</a></span>
                  )}
                  {shot.too_many && (
                    <span className="warn-text"> More stones are in play than have been thrown: the throw list may be missing a throw.{" "}
                      <a href={`#corrections/${game.id}`}>Check it</a></span>
                  )}
                  {!shot.sure && (
                    <span className="warn-text"> {shot.extra
                      ? "A stone turned up that this throw doesn't explain."
                      : "Another stone of the same colour moved too, so which is which isn't certain."}</span>
                  )}
                </p>
                <ShotDiagram shot={shot} />
                <div className="legend shot-legend">
                  <span>★ Thrown stone, with solid arrows</span>
                  <span>⋯ Dotted arrows: other stones that moved</span>
                  <span>
                    <svg viewBox="-11 -11 22 22" width="14" height="14" aria-hidden="true">
                      <circle r={9.6} fill="none" stroke="currentColor" strokeWidth={2} strokeDasharray="3 3.03" />
                    </svg> Where a moved stone lay before
                  </span>
                  <span>
                    <svg viewBox="-.5 -.5 1 1" width="14" height="14" aria-hidden="true">
                      <polygon fill="currentColor" points={Array.from({ length: 16 }, (_, i) =>
                        [Math.cos, Math.sin].map((f) => f((i * Math.PI) / 8) * (i % 2 ? 0.21 : 0.48)).join()).join(" ")} />
                    </svg> Collision
                  </span>
                  <span>◎ Out of play, pointing the way it went</span>
                  <span><b className="burn">✕</b> Burned: a player touched it while it was sliding</span>
                  <span>Faded: where a stone was seen on its way, about every 1.5 seconds. Clearer where it hit another.</span>
                </div>
              </div>
            ) : (
              <p className="empty">
                {running === current.clip ? "Finding the stones…" : "Not analysed yet."}
              </p>
            )}
          </div>
        </div>
        <aside>
          <div className="throws">
            {ends.map(([end, rs]) => {
              const todo = rs.filter((r) => !shots[r.clip]).map((r) => r.clip);
              return (
                <div key={end}>
                  <div className="end-head">
                    <b>End {end}</b>
                    <span className="muted">{rs.length - todo.length} of {rs.length}</span>
                    <span className="grow" />
                    {todo.length > 0 && (
                      <button className="link" disabled={busy} onClick={() => analyse(todo)}>Analyse end</button>
                    )}
                  </div>
                  {rs.map((r) => (
                    <div key={r.clip} className={`throw srow${r.clip === current.clip ? " playing" : ""}`}
                      onClick={() => setClip(r.clip)}>
                      <span>S{r.stone}</span>
                      <span className={`swatch ${r.team || "none"}`} title={r.team || "unknown"} />
                      <span className={failed[r.clip] ? "err-text" : "muted"}>
                        {running === r.clip ? "Analysing…" : failed[r.clip] ? "Failed"
                          : shots[r.clip] ? describe(shots[r.clip]) : queue.includes(r.clip) ? "Waiting" : ""}
                      </span>
                    </div>
                  ))}
                </div>
              );
            })}
          </div>
          {busy && total.current > 1 && (
            <div className="bar tight queue">
              <span className="muted small">{total.current - queue.length} of {total.current}</span>
              <button className="btn" onClick={() => setQueue([])}>Stop</button>
            </div>
          )}
        </aside>
      </div>
    </>
  );
}
