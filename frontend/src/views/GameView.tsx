import { useEffect, useMemo, useRef, useState } from "react";
import { api, media, Throw } from "../api";
import { CorrectionsNote } from "../components/CorrectionsNote";
import { isActive, RerunButton, RerunStatus, useGameJobs } from "../components/Rerun";
import { HammerIcon } from "../components/HammerIcon";
import { lines, sides } from "../components/hammer";
import { describeFully, summary } from "../components/ShotDiagram";
import { PopOut } from "../components/PopOut";
import { GuardRule, ShotNotes, ShotPanel } from "../components/ShotPanel";
import { useShots } from "../components/shots";
import { fmtDraw, usePoll } from "../util";

type Source = "clip" | "game";

const TEAM = { yellow: "Yellow", red: "Red", "": "Unknown" };

const HIDE = "hide-stones";                        // this browser's choice, for every game
const hidden = () => { try { return localStorage.getItem(HIDE) === "1"; } catch { return false; } };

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
  const [stones, setStones] = useState(() => !hidden());
  const shots = useShots(id, game);
  const video = useRef<HTMLVideoElement>(null);
  const list = useRef<HTMLDivElement>(null);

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

  // stepping through the throws keeps the current one in sight; only the list scrolls, not the page
  useEffect(() => {
    const box = list.current, at = box?.querySelector(".playing")?.getBoundingClientRect();
    if (!box || !at) return;
    const { top, bottom } = box.getBoundingClientRect(), head = 64;   // the end's heading stays on top
    if (at.top < top + head) box.scrollTop += at.top - top - head;
    else if (at.bottom > bottom) box.scrollTop += at.bottom - bottom;
  }, [current]);

  const step = (d: number) => {
    if (!playable.length) return;
    const i = current ? playable.findIndex((r) => r.clip === current.clip) : -1;
    setCurrent(playable[Math.min(playable.length - 1, Math.max(0, i + d))]);
  };

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const at = e.target as HTMLInputElement;          // the arrows do nothing on a checkbox or the switch, so they still step
      if ((at.tagName === "INPUT" && at.type !== "checkbox") || at.tagName === "SELECT") return;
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
  const shot = current ? shots.results[current.clip] : undefined;
  const showStones = (on: boolean) => {
    setStones(on);
    try { localStorage.setItem(HIDE, on ? "" : "1"); } catch { /* it's just not remembered */ }
  };
  // of the whole end, whatever the filter shows
  const todo = (end: string) => game.rows
    .filter((r) => r.end === end && r.clip && !r.flag.startsWith("suspect") && !shots.results[r.clip]).map((r) => r.clip);

  const corrected = game.corrections?.state === "applied" && game.corrections.rows > 0;

  // one throw; its colour is only shown when it isn't its column's
  const row = (r: Throw, side: Throw["team"]) => {
    const did = shots.results[r.clip];
    const failed = shots.failed[r.clip];
    const state = shots.running === r.clip ? "Analysing…" : failed ? "Failed"
      : !did && shots.queue.includes(r.clip) ? "Waiting" : "";
    const sum = did && summary(did);
    const warn = [r.flag, did && did.colour !== did.listed && `The throw list says ${did.listed}, but a ${did.colour} stone arrived`]
      .filter(Boolean).join("; ");
    return (
      <div
        key={`${r.end}-${r.stone}-${r.time_s}`}
        className={`throw${current?.clip === r.clip && r.clip ? " playing" : ""}${r.clip ? "" : " noclip"}`}
        onClick={() => r.clip && setCurrent(r)}
      >
        <input type="checkbox" disabled={!r.clip} checked={selected.has(r.clip)}
          onClick={(e) => e.stopPropagation()} onChange={() => toggle(r.clip)}
          aria-label={`Select end ${r.end} stone ${r.stone}`} />
        <span>{r.stone}</span>
        <span className="marks">
          {(r.team !== side || !r.team) && <span className={`swatch ${r.team || "none"}`} title={r.team || "unknown"} />}
          {warn && <span className="warn" title={warn}>⚠</span>}
        </span>
        <span className="t" title={r.timestamp}>{r.timestamp.replace(/\.\d+$/, "")}</span>
        {state ? <span className={`did ${failed ? "err-text" : "muted"}`} title={failed || undefined}>{state}</span>
          : did && sum && (
            <>
              <span className={`num${/^\d/.test(sum.end) ? "" : " word"}`} title={describeFully(did)}>{sum.end}{did.sure ? "" : "?"}</span>
              <span className="num">{sum.moved || <i>–</i>}</span>
              <span className={`num${sum.early ? " err-text" : ""}`} title={sum.early ? "Includes a protected stone (free guard zone rule)" : undefined}>
                {sum.out || <i>–</i>}{sum.early && "!"}
              </span>
            </>
          )}
      </div>
    );
  };

  return (
    <div className="game-page game-view">
      <aside className="side" aria-label="Throws">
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
        {shots.busy && shots.total > 1 && (
          <div className="bar tight">
            <span className="muted small">Analysing {shots.total - shots.queue.length} of {shots.total}…</span>
            <button className="link small" onClick={shots.stop}>Stop</button>
          </div>
        )}
        <div className="throws" ref={list}>
          {ends.map(([end, rs]) => {
            // of the whole end, whatever the filter shows
            const teams = sides(game.rows.filter((r) => r.end === end && !r.flag.startsWith("suspect")));
            return (
            <div key={end}>
              <div className="end-top">
                <div className="end-head">
                  <b>End {end}</b>
                  <span className="muted">{rs.length} throws</span>
                  {rs[0].check && <span className="note" title={rs[0].check}>⚠ {rs[0].check}</span>}
                  <span className="grow" />
                  {stones && todo(end).length > 0 && (
                    <button className="link" disabled={shots.busy} onClick={() => shots.analyse(todo(end))}>Analyse end</button>
                  )}
                </div>
                <div className="pair sides">
                  {(["first", "hammer"] as const).map((side) => (
                    <div className="side-head" key={side}>
                      <span className="team">
                        <i className={`swatch ${teams[side] || "none"}`} title={TEAM[teams[side]]} /> <span className="name">{TEAM[teams[side]]}</span> {side === "hammer" && <HammerIcon />}
                      </span>
                      <span className="num" title="The zone the thrown stone stopped in, or how it went out of play">Zone</span>
                      <span className="num" title="Other stones that moved and are still in play">Moved</span>
                      <span className="num" title="Other stones that went out of play">Out</span>
                    </div>
                  ))}
                </div>
              </div>
              {lines(rs).map(({ first, hammer }) => (
                <div className="pair" key={(first[0] ?? hammer[0]).time_s}>
                  <div>{first.map((r) => row(r, teams.first))}</div>
                  <div>{hammer.map((r) => row(r, teams.hammer))}</div>
                </div>
              ))}
            </div>
            );
          })}
        </div>
      </aside>
      <div className="stage">
      <div className="bar">
        <a href="#games" className="back">← Games</a>
        <h1>{game.name}</h1>
        <span className="muted">{fmtDraw(game.draw)} · Sheet {game.sheet}</span>
        {/* these need attention, so they aren't tucked away */}
        {!corrected && <CorrectionsNote game={game} reload={reload} />}
        <RerunStatus job={job} />
        <PopOut label="More info" className="more">
          <dl>
            <dt>Ends</dt><dd>{game.ends}</dd>
            <dt>Throws</dt><dd>{game.throws}</dd>
            {shots.rule && (
              <>
                <dt>Free guard zone</dt>
                <dd><GuardRule shots={shots} />{shots.error && <div className="err-text" role="alert">{shots.error}</div>}</dd>
              </>
            )}
            {corrected && <><dt>Corrections</dt><dd><CorrectionsNote game={game} reload={reload} /></dd></>}
            {game.uploaded && <><dt>Saved to</dt><dd title="Uploaded with rclone">{game.uploaded}</dd></>}
          </dl>
          {game.video && (
            <a href={`https://youtu.be/${game.video}`} target="_blank" rel="noreferrer">YouTube replay ↗</a>
          )}
          {game.has_review && (
            <a href={media.review(game.id)} download={`${game.name} review sheet.jpg`}
              title="One picture with the delivery and result of every throw">Download review sheet ↓</a>
          )}
          <a href={`#corrections/${game.id}`}>Correct these throws</a>
          {game.has_game_video && !isActive(job) && (
            <RerunButton games={[game]} text={game.outdated ? "Re-run with improved detection" : "Re-run"} onQueued={jobs.reload} />
          )}
        </PopOut>
      </div>
      <div className={`watch${stones ? " with-stones" : ""}`}>
        <div>
          <div className="player">
            <video ref={video} controls playsInline preload="metadata" />
            {!current && <div className="player-empty">Select a throw to watch it</div>}
          </div>
          <div className="player-bar">
            <span className="now">
              {current ? `End ${current.end}, stone ${current.stone}` : ""}
              {current?.team && <span className={`swatch inline ${current.team}`} />}
              {current && <span className="at muted" title="When it was thrown, in the full game">{current.timestamp.replace(/\.\d+$/, "")}</span>}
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
            <label className="switch" title="Show the stones in play beside the video">
              <input type="checkbox" role="switch" checked={stones} onChange={(e) => showStones(e.target.checked)} /> Stones
            </label>
          </div>
          {stones && shot && <ShotNotes shot={shot} gameId={game.id} />}
        </div>

        {stones && <ShotPanel shots={shots} clip={current?.clip ?? ""} />}
      </div>
      </div>
    </div>
  );
}
