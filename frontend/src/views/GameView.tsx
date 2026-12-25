import { useEffect, useMemo, useRef, useState } from "react";
import { api, media, Throw } from "../api";
import { CorrectionsNote } from "../components/CorrectionsNote";
import { isActive, RerunButton, RerunStatus, useGameJobs } from "../components/Rerun";
import { fmtDraw, usePoll } from "../util";

type Source = "clip" | "game";

export function GameView({ id }: { id: string }) {
  const { data: game, error, reload } = usePoll(() => api.game(id), 0);
  const jobs = useGameJobs(() => {
    setCurrent(null); // clip names may have changed
    setSelected(new Set());
    reload();
  });
  const job = jobs.byGame.get(id);
  const [current, setCurrent] = useState<Throw | null>(null);
  const [source, setSource] = useState<Source>("clip");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<"" | "yellow" | "red">("");
  const video = useRef<HTMLVideoElement>(null);

  // practice / post-game throws have no clip and aren't part of the game
  const rows = useMemo(
    () => (game?.rows ?? []).filter((r) => !r.flag.startsWith("suspect") && (!filter || r.team === filter)),
    [game, filter],
  );
  const playable = rows.filter((r) => r.clip);
  const ends = useMemo(() => {
    const m = new Map<string, Throw[]>();
    rows.forEach((r) => m.set(r.end, [...(m.get(r.end) ?? []), r]));
    return [...m.entries()];
  }, [rows]);

  useEffect(() => {
    setSelected(new Set());
    setCurrent(null);
  }, [id]);

  // corrections were applied: the clip being watched may have a new name or be gone
  const names = (game?.rows ?? []).map((r) => r.clip).join();
  useEffect(() => {
    setSelected((s) => new Set([...s].filter((c) => names.split(",").includes(c))));
    setCurrent((c) => (c && !names.split(",").includes(c.clip) ? null : c));
  }, [names]);

  // load the chosen throw into the player
  useEffect(() => {
    const v = video.current;
    if (!v || !current || !game) return;
    if (source === "clip") {
      // the time tells apart clips that swapped names in a correction
      v.src = `${media.clip(game.id, current.clip)}?t=${current.time_s}`;
      v.play().catch(() => {});
    } else {
      const at = Math.max(0, parseFloat(current.time_s) - 5);
      const url = media.gameVideo(game.id);
      if (!v.src.endsWith(url)) v.src = url;
      const seek = () => {
        v.currentTime = at;
        v.play().catch(() => {});
      };
      if (v.readyState >= 1) seek();
      else v.addEventListener("loadedmetadata", seek, { once: true });
    }
  }, [current, source, game]);

  const step = (d: number) => {
    if (!playable.length) return;
    const i = current ? playable.findIndex((r) => r.clip === current.clip) : -1;
    setCurrent(playable[Math.min(playable.length - 1, Math.max(0, i + d))]);
  };

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT" || (e.target as HTMLElement).tagName === "SELECT") return;
      if (e.key === "ArrowRight" || e.key === "j") step(1);
      if (e.key === "ArrowLeft" || e.key === "k") step(-1);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  if (error) return <div className="notice error">{error}</div>;
  if (!game) return <p className="empty">Loading…</p>;

  const toggle = (clip: string) =>
    setSelected((s) => {
      const n = new Set(s);
      n.has(clip) ? n.delete(clip) : n.add(clip);
      return n;
    });
  const allSelected = playable.length > 0 && playable.every((r) => selected.has(r.clip));
  const selectAll = () => setSelected(allSelected ? new Set() : new Set(playable.map((r) => r.clip)));
  const sel = [...selected];

  return (
    <>
      <div className="bar">
        <a href="#games" className="back">← Games</a>
        <h1>{game.name}</h1>
        <span className="muted">
          Sheet {game.sheet} · {fmtDraw(game.draw)} · {game.ends} ends · {game.throws} throws
        </span>
        {game.video && (
          <a className="muted small" href={`https://youtu.be/${game.video}`} target="_blank" rel="noreferrer">
            YouTube replay ↗
          </a>
        )}
        <a className="small" href={`#corrections/${game.id}`}>Correct these throws</a>
        <CorrectionsNote game={game} reload={reload} />
        <RerunStatus job={job} />
        {game.has_game_video && !isActive(job) && (
          <RerunButton games={[game]} text={game.outdated ? "Re-run with improved detection" : "Re-run"} onQueued={jobs.reload} />
        )}
        {game.uploaded && (
          <span className="muted small" title="Uploaded with rclone">Saved to {game.uploaded}</span>
        )}
      </div>
      <div className="layout-game">
        <div>
          <div className="player">
            <video ref={video} controls playsInline preload="metadata" />
            {!current && <div className="player-empty">Select a throw to watch it</div>}
          </div>
          <div className="player-bar">
            <span className="now">
              {current ? `End ${current.end}, stone ${current.stone}` : ""}
              {current?.team && <span className={`swatch inline ${current.team}`} />}
            </span>
            <div className="seg small" role="radiogroup" aria-label="Video">
              <label><input type="radio" checked={source === "clip"} onChange={() => setSource("clip")} /> Clip</label>
              <label>
                <input type="radio" checked={source === "game"} disabled={!game.has_game_video}
                  onChange={() => setSource("game")} /> Full game
              </label>
            </div>
            <button className="btn" onClick={() => step(-1)} title="Previous throw (←)">←</button>
            <button className="btn" onClick={() => step(1)} title="Next throw (→)">→</button>
            <a className="btn" aria-disabled={!current}
              href={current ? media.clipDownload(game.id, current.clip) : undefined}>Download clip</a>
          </div>
          {game.has_review && (
            <details className="review">
              <summary>Review sheet: the delivery and result of every throw</summary>
              <img src={media.review(game.id)} alt="Review sheet" loading="lazy" />
            </details>
          )}
        </div>

        <aside>
          <div className="bar tight">
            <label className="check">
              <input type="checkbox" checked={allSelected} onChange={selectAll} /> All
            </label>
            <select value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)} aria-label="Filter">
              <option value="">All throws</option>
              <option value="yellow">Yellow only</option>
              <option value="red">Red only</option>
            </select>
            <span className="grow" />
            <a className="btn" aria-disabled={!sel.length}
              href={sel.length ? media.exportZip(game.id, sel) : undefined}>
              Download {sel.length || ""} selected
            </a>
            <a className="btn primary" href={media.exportZip(game.id)}>Download all</a>
          </div>
          <div className="throws">
            {ends.map(([end, rs]) => (
              <div key={end}>
                <div className="end-head">
                  <b>End {end}</b>
                  <span className="muted">{rs.length} throws</span>
                  {rs[0].check && <span className="note" title={rs[0].check}>⚠ {rs[0].check}</span>}
                </div>
                {rs.map((r) => (
                  <div
                    key={`${r.end}-${r.stone}-${r.time_s}`}
                    className={`throw${current?.clip === r.clip && r.clip ? " playing" : ""}${r.clip ? "" : " noclip"}`}
                    onClick={() => r.clip && setCurrent(r)}
                  >
                    <input type="checkbox" disabled={!r.clip} checked={selected.has(r.clip)}
                      onClick={(e) => e.stopPropagation()} onChange={() => toggle(r.clip)}
                      aria-label={`Select end ${r.end} stone ${r.stone}`} />
                    <span>S{r.stone}</span>
                    <span className={`swatch ${r.team || "none"}`} title={r.team || "unknown"} />
                    <span className="t">{r.timestamp}</span>
                    <span className="warn" title={r.flag}>{r.flag ? "⚠" : ""}</span>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </aside>
      </div>
    </>
  );
}
