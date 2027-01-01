import { useEffect, useMemo, useRef, useState } from "react";
import { api, EndScore, media, Throw } from "../api";
import { CorrectionsNote } from "../components/CorrectionsNote";
import { isActive, useActivity } from "../components/activity";
import { RerunButton, RerunStatus, useGameJobs } from "../components/Rerun";
import { AnalyzeButton } from "../components/AnalyzeButton";
import { DownloadIcon } from "../components/DownloadIcon";
import { HammerIcon } from "../components/HammerIcon";
import { lines, sides } from "../components/hammer";
import { Scoreboard } from "../components/Scoreboard";
import { describeFully, summary } from "../components/ShotDiagram";
import { PopOut } from "../components/PopOut";
import { GuardRule, ShotNotes, ShotPanel } from "../components/ShotPanel";
import { clock, over, starts, Timeline } from "../components/Timeline";
import { useShots } from "../components/shots";
import { fmtDraw, usePoll } from "../util";
import { useRenew } from "../renew";


const TEAM = { yellow: "Yellow", red: "Red", "": "Unknown" };

const AUTO_STOP = "auto-stop";                     // also this browser's
const HIDE = "hide-stones";                        // this browser's choice, for every game
const hidden = () => { try { return localStorage.getItem(HIDE) === "1"; } catch { return false; } };

type Part = { of: "throw" | "end"; from: number; to: number };

export function GameView({ id }: { id: string }) {
  const { data: game, error, reload } = usePoll(() => api.game(id), 0);
  const jobs = useGameJobs(() => {
    setCurrent(null); // clip names may have changed
    reload();
  });
  const job = jobs.byGame.get(id);
  const [current, setCurrent] = useState<Throw | null>(null);
  const [started, setStarted] = useState(false);     // something is playing, or has
  const [autoStop, setAutoStop] = useState(() => { try { return !!localStorage.getItem(AUTO_STOP); } catch { return false; } });
  const part = useRef<Part | null>(null);            // what was chosen to be played, for stopping after it
  const goal = useRef<number | null>(null);          // where to play from once the video is ready
  const [stones, setStones] = useState(() => !hidden());
  const shots = useShots(id, game);
  const activity = useActivity();
  const downloading = () => setTimeout(activity.reload, 700);      // so it shows up without waiting for the next look
  const video = useRef<HTMLVideoElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [scores, setScores] = useState<EndScore[] | null>(null);          // null: still being read
  const [picked, setPicked] = useState("");          // the end whose throws are listed

  // practice / post-game throws have no clip and aren't part of the game
  const rows = useMemo(
    () => (game?.rows ?? []).filter((r) => !r.flag.startsWith("suspect")),
    [game],
  );
  const playable = rows.filter((r) => r.clip);
  const ends = useMemo(() => {
    const m = new Map<string, Throw[]>();
    rows.forEach((r) => m.set(r.end, [...(m.get(r.end) ?? []), r]));
    return [...m.entries()];
  }, [rows]);

  const [end, rs] = ends.find(([e]) => e === picked) ?? ends[0] ?? ["", []];

  useEffect(() => {
    setCurrent(null);
    setPicked("");
    setScores(null);
  }, [id]);

  // the last end's score can be an estimate from its last throw, so analyzing that again may change it
  const final = shots.results[playable.at(-1)?.clip ?? ""];
  useEffect(() => {
    if (!game) return;
    let on = true;
    api.scores(id).then((s) => on && setScores(s), () => on && setScores([]));    // without them it's still where you choose an end
    return () => { on = false; };
  }, [id, game, final]);

  // corrections were applied: the clip being watched may have a new name or be gone
  const names = (game?.rows ?? []).map((r) => r.clip).join();
  useEffect(() => {
    setCurrent((c) => (c && !names.split(",").includes(c.clip) ? null : c));
  }, [names]);

  // the full game video, or the throw's clip where there isn't one
  const full = !!game?.has_game_video;
  useEffect(() => {
    if (video.current && game && full) video.current.src = media.gameVideo(game.id);
  }, [game?.id, full]);

  /** Plays the game from a moment, once the video is ready. */
  const playFrom = (t: number, paused = false) => {
    const v = video.current;
    if (!v) return;
    const waiting = goal.current !== null;
    goal.current = t;
    const go = () => {
      if (goal.current !== null) v.currentTime = goal.current;
      goal.current = null;
      if (!paused) v.play().catch(() => {});
    };
    if (v.readyState >= 1) go();
    else if (!waiting) v.addEventListener("loadedmetadata", go, { once: true });
    setStarted(true);
  };
  const renew = useRenew((_, t, paused) => {
    const to = goal.current ?? t;
    goal.current = null;
    if (to > 0) playFrom(to, paused);
  });
  const isOver = (r: Throw) => {
    const next = playable[playable.indexOf(r) + 1];
    return Math.min(over(r, shots.results), next ? starts(next) - 0.3 : Infinity);
  };
  /** The throw or end that's on at a moment, or the next one. */
  const partAt = (of: Part["of"], t: number): Part | null => {
    const parts = of === "throw" ? playable.map((r) => [r, r]) : ends.map(([, rs]) => [rs[0], rs[rs.length - 1]]);
    const [first, last] = parts.find(([, last]) => isOver(last) > t + 0.3) ?? [];
    return first && last ? { of, from: Math.min(t, starts(first)), to: isOver(last) } : null;
  };
  /** Keeps to the chosen part: playing past it stops, or goes on to the next one if that's what's wanted. */
  const keepTo = (v: HTMLVideoElement, playing: boolean) => {
    const p = part.current, t = v.currentTime;
    if (!full || goal.current !== null || v.seeking || (p && t >= p.from - 0.5 && t < p.to)) return;
    if (p && playing && autoStop && t >= p.to) return v.pause();
    part.current = partAt(p?.of ?? "throw", t);
  };
  const play = (r: Throw) => {
    if (!r.clip || !game) return;
    setCurrent(r);
    setPicked(r.end);            // stepping on into another end shows that end's throws
    if (full) {
      part.current = { of: "throw", from: starts(r), to: isOver(r) };
      return playFrom(starts(r));
    }
    const v = video.current;
    if (!v) return;
    // the time tells apart clips that swapped names in a correction
    v.src = `${media.clip(game.id, r.clip)}?t=${r.time_s}`;
    v.play().catch(() => {});
  };
  /** The throw being played at a moment: the last one that had started. */
  const during = (t: number) => playable.filter((r) => starts(r) <= t + 0.1).at(-1) ?? null;
  const seek = (t: number) => {
    const r = during(t);
    if (!full) return play(r ?? playable[0]);
    setCurrent(r);
    if (r) setPicked(r.end);
    part.current = partAt("end", t);
    playFrom(t);
  };
  /** Lists an end's throws. With Auto-Stop on, the video goes to its start as well, ready to play just that end. */
  const choose = (e: string) => {
    setPicked(e);
    const first = ends.find(([x]) => x === e)?.[1].find((r) => r.clip);
    if (!autoStop || !full || !first) return;
    setCurrent(first);
    part.current = partAt("end", starts(first));
    playFrom(starts(first), video.current?.paused ?? true);
  };
  const stopAfter = (on: boolean) => {
    setAutoStop(on);
    try { localStorage.setItem(AUTO_STOP, on ? "1" : ""); } catch { /* it's just not remembered */ }
  };
  // as the game plays on, the throw follows; the list does too, unless another end is being looked at
  const follow = () => {
    const v = video.current;
    if (!v || !full || !started || v.seeking || goal.current !== null) return;
    const r = during(v.currentTime);
    if (r?.clip === current?.clip) return;
    if (r && (!current || current.end === end)) setPicked(r.end);
    setCurrent(r);
  };

  // stepping through the throws keeps the current one in sight; only the list scrolls, not the page
  useEffect(() => {
    const box = list.current, at = box?.querySelector(".playing")?.getBoundingClientRect();
    if (!box || !at) return;
    const { top, bottom } = box.getBoundingClientRect(), head = 26;   // the heading stays on top
    if (at.top < top + head) box.scrollTop += at.top - top - head;
    else if (at.bottom > bottom) box.scrollTop += at.bottom - bottom;
  }, [current, end]);

  const step = (d: number) => {
    if (!playable.length) return;
    const i = current ? playable.findIndex((r) => r.clip === current.clip) : -1;
    play(playable[Math.min(playable.length - 1, Math.max(0, i + d))]);
  };

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const at = e.target as HTMLInputElement;          // the arrows do nothing on the switch, so they still step
      if ((at.tagName === "INPUT" && at.type !== "checkbox") || at.tagName === "SELECT") return;
      if (e.key === "ArrowRight" || e.key === "j") step(1);
      if (e.key === "ArrowLeft" || e.key === "k") step(-1);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  if (error) return <div className="notice error">{error}</div>;
  if (!game) return <p className="empty">Loading…</p>;

  const shot = current ? shots.results[current.clip] : undefined;
  const showStones = (on: boolean) => {
    setStones(on);
    try { localStorage.setItem(HIDE, on ? "" : "1"); } catch { /* it's just not remembered */ }
  };
  /** What there is to analyze in an end or the game: the throws that haven't been or, once all have, all of them again. */
  const analysis = (only?: string) => {
    const clips = playable.filter((r) => !only || r.end === only).map((r) => r.clip);
    const free = clips.filter((c) => !shots.queue.includes(c) && !shots.running.includes(c));
    const left = free.filter((c) => !shots.results[c]), again = left.every((c) => shots.failed[c]);
    const where = only ? `End ${only}` : "the game";
    if (!stones || (again && free.length < clips.length)) return { clips: [], again: false, word: "Analyze", title: "" };
    return {
      clips: again ? clips : left, again, word: again ? "Re-Analyze" : "Analyze",
      title: (again ? `Analyze all ${clips.length} throws of ${where} again. What's known now stays until each is done.`
        : `Analyze the ${left.length} throws of ${where} that haven't been yet.`) + " Takes a few seconds each, and carries on if you leave this page.",
    };
  };
  const wholeGame = analysis(), wholeEnd = analysis(end);

  const corrected = game.corrections?.state === "applied" && game.corrections.rows > 0;

  // the timeline's clock: from the start of the game's first throw
  const elapsed = (r: Throw) => clock(starts(r) - starts(ends[0][1][0]));
  const thrown = (r: Throw) => `Thrown ${elapsed(r)} into the game, ${clock(starts(r))} in the full video`;

  // one throw, in its own colour, so one that isn't its column's stands out
  const row = (r: Throw) => {
    const did = shots.results[r.clip];
    const failed = shots.failed[r.clip];
    const state = shots.running.includes(r.clip) ? "Analyzing…" : failed ? "Failed"
      : !did && shots.queue.includes(r.clip) ? "Waiting" : "";
    const sum = did && summary(did);
    const warn = [r.flag, did && did.colour !== did.listed && `The throw list says ${did.listed}, but a ${did.colour} stone arrived`]
      .filter(Boolean).join("; ");
    return (
      <div
        key={`${r.end}-${r.stone}-${r.time_s}`}
        className={`throw ${r.team || "none"}${current?.clip === r.clip && r.clip ? " playing" : ""}${r.clip ? "" : " noclip"}`}
        title={r.clip ? thrown(r) : undefined}
        onClick={() => play(r)}
      >
        <span title={`${TEAM[r.team]} stone`}>S{r.stone}</span>
        <span className="marks">{warn && <span className="warn" title={warn}>⚠</span>}{shots.flagged.includes(r.clip) && <span className="warn" title="Its analysis was flagged as wrong">⚑</span>}</span>
        <span className="t">{elapsed(r)}</span>
        {state ? <span className={`did ${failed ? "err-text" : "muted"}`} title={failed || undefined}>{state}</span>
          : did && sum && (
            <>
              <span className={`num${/^\d/.test(sum.end) ? "" : sum.end.includes("\n") ? " word two" : " word"}`} title={describeFully(did)}>{sum.end}{did.sure ? "" : "?"}</span>
              <span className="num">{sum.moved || <i>–</i>}</span>
              <span className={`num${sum.early ? " err-text" : ""}`} title={sum.early ? "Includes a protected stone (free guard zone rule)" : undefined}>
                {sum.out || <i>–</i>}{sum.early && "!"}
              </span>
            </>
          )}
        {r.clip && (
          <a className="get" href={media.clipDownload(game.id, r.clip)} onClick={(e) => { e.stopPropagation(); downloading(); }}
            title="Download this clip" aria-label={`Download End ${r.end} stone ${r.stone}`}><DownloadIcon /></a>
        )}
      </div>
    );
  };

  const teams = sides(rs);
  return (
    <div className="game-page game-view">
      <div className="stage">
      <div className="bar game-bar">
        <a href="#games" className="back">← Games</a>
        <div className="game-name">
          <h1>{game.name}</h1>
          <div className="muted small">
            {fmtDraw(game.draw)} · Sheet {game.sheet} ·{" "}
            <PopOut label="More info" className="more" link>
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
                {game.video_stored && <><dt>Full video</dt><dd>{game.video_on_disk ? "On the server, with a copy in the video store" : "In the video store"}</dd></>}
              </dl>
              {game.video && (
                <a href={`https://youtu.be/${game.video}`} target="_blank" rel="noreferrer">YouTube replay ↗</a>
              )}
              {game.has_review && (
                <a href={media.review(game.id)} download={`${game.name} review sheet.jpg`}
                  title="One picture with the delivery and result of every throw">Download review sheet ↓</a>
              )}
              <a href={`#corrections/${game.id}`}>Correct these throws</a>
              {(game.flagged > 0 || shots.flagged.length > 0) && <a href={`#flagged/${game.id}`}>View flagged analyses</a>}
              {game.has_game_video && !isActive(job) && (
                <RerunButton games={[game]} text={game.outdated ? "Re-run with improved detection" : "Re-run"} onQueued={jobs.reload} />
              )}
            </PopOut>
          </div>
        </div>
        <div className="ends-tools">
          <AnalyzeButton shots={shots} by="game" clips={wholeGame.clips} title={wholeGame.title}>{wholeGame.word} Game{!wholeGame.again && <span className="wide"> Throws</span>}</AnalyzeButton>
          <a className="btn primary" href={media.exportZip(game.id)} onClick={downloading} title="Every clip of the game"><DownloadIcon /> <span>Download Game<span className="wide"> Throws</span></span></a>
        </div>
      </div>
      {/* these need attention, so they aren't tucked away */}
      <div className="bar game-notes">
        {!corrected && <CorrectionsNote game={game} reload={reload} />}
        <RerunStatus job={job} />
      </div>
      <div className="watch">
        <aside className="end-side" aria-label={`Throws of End ${end}`}>
          <Scoreboard ends={ends} scores={scores} chosen={end} onChoose={choose} />
          <div className="end-list">
          <div className="throws" ref={list}>
            {rs.length > 0 && (
              <>
                <div className="end-top">
                  <div className="pair sides">
                    {(["first", "hammer"] as const).map((side) => (
                      <div className={`side-head ${teams[side] || "none"}`} key={side}>
                        <span className="team" title={`${TEAM[teams[side]]} stones`}><span className="name">{TEAM[teams[side]]}</span>{side === "hammer" && <HammerIcon />}</span>
                        <span className="num" title="The zone the thrown stone stopped in, or how it went out of play">Zone</span>
                        <span className="num" title="Other stones that moved and are still in play">Moved</span>
                        <span className="num" title="Other stones that went out of play">Out</span>
                      </div>
                    ))}
                  </div>
                </div>
                {lines(rs).map(({ first, hammer }) => (
                  <div className="pair" key={(first[0] ?? hammer[0]).time_s}>
                    <div>{first.map((r) => row(r))}</div>
                    <div>{hammer.map((r) => row(r))}</div>
                  </div>
                ))}
                <div className="end-foot">
                  {rs[0].check && <span className="warn-text">⚠ {rs[0].check}</span>}
                  <AnalyzeButton shots={shots} by={`end ${end}`} clips={wholeEnd.clips} title={wholeEnd.title}>{wholeEnd.word} End{!wholeEnd.again && " Throws"}</AnalyzeButton>
                  {rs.some((r) => r.clip) && (
                    <a className="btn" href={media.exportZip(game.id, rs.flatMap((r) => r.clip || []), `end ${end}`)} onClick={downloading} title={`Every clip of End ${end}`}><DownloadIcon /> <span>Download End Throws</span></a>
                  )}
                </div>
              </>
            )}
          </div>
          </div>
        </aside>
        <div className="video-panel">
          <div className="player">
            <video ref={video} controls playsInline preload="metadata"
              onTimeUpdate={(e) => { renew.follow(e); keepTo(e.currentTarget, !e.currentTarget.paused); follow(); }}
              onSeeked={(e) => keepTo(e.currentTarget, false)}
              onSeeking={renew.follow} onError={(e) => full && renew.onError(e)}
              onPlay={(e) => { setStarted(true); keepTo(e.currentTarget, false); }} />
            {!current && !started && <div className="player-empty">Select a throw to watch it</div>}
          </div>
          <div className="player-bar">
            {/* only where the list, which marks the chosen throw, isn't beside the video or shows another end */}
            <span className={`now${current && current.end !== end ? " elsewhere" : ""}`}>
              {current ? `End ${current.end}, S${current.stone}` : ""}
              {current?.team && <span className={`swatch inline ${current.team}`} />}
              {current && <span className="at muted" title={thrown(current)}>{elapsed(current)}</span>}
            </span>
            <button className="btn" onClick={() => step(-1)} title="Previous throw (←)">←</button>
            <button className="btn" onClick={() => step(1)} title="Next throw (→)">→</button>
            {stones && shot && <ShotNotes shot={shot} gameId={game.id} />}
            {full && (
              <label className="switch" title="Stop at the end of the chosen throw, or of the chosen end, instead of playing on">
                <input type="checkbox" role="switch" checked={autoStop} onChange={(e) => stopAfter(e.target.checked)} /> Auto-Stop
              </label>
            )}
            <label className="switch" title="Show the stones in play beside the video">
              <input type="checkbox" role="switch" checked={stones} onChange={(e) => showStones(e.target.checked)} /> Throw Analysis
            </label>
          </div>
        </div>

        {stones && <ShotPanel shots={shots} clip={current?.clip ?? ""} />}
        <Timeline ends={ends} end={end} current={current} video={video} offset={full || !current ? 0 : starts(current)} shots={shots.results} onThrow={play} onSeek={seek} />
      </div>
      </div>
    </div>
  );
}
