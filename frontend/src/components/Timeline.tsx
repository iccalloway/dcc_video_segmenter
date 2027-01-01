import { RefObject, useEffect, useRef, useState } from "react";
import { Shot, Throw } from "../api";

const LEAD = 5;                                    // s from the start of a delivery, and of its clip, to the time in the throw list: the stone nearing the hog line
const TYPICAL = 25;                                // s from the start of a delivery until the stones lie still; 21 to 30 in the analyzed throws
const DOTS = 760;                                  // px the throws of an end need; a phone scrolls them

/** When a throw's delivery starts, in seconds into the full video. */
export const starts = (r: Throw) => Math.max(0, parseFloat(r.time_s) - LEAD);

/** How long after its start the last stone a throw moved was seen moving, if the throw is analyzed and that was seen. */
const seen = (r: Throw, shots: Record<string, Shot>) => {
  const last = Math.max(0, ...(shots[r.clip]?.moves ?? []).flatMap((m) => m.points.map((p) => p.t)));      // in the clip, which starts with the delivery
  return last > 2 * LEAD ? last : null;
};

/** When there's nothing more to see of a throw. A bit after its block on the timeline, so no stone is cut off
 *  that's still creeping or, if the throw isn't analyzed, that took longer than most. */
export const over = (r: Throw, shots: Record<string, Shot>) => starts(r) + (seen(r, shots) ?? TYPICAL + 5) + 1.5;

/** 754 → 12:34, 3754 → 62:34: minutes, as on the timeline */
export const clock = (s: number) => {
  const t = Math.round(s);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
};

/** The game's throws by when they were thrown: all of them, and below that the listed end's.
 *  offset: where in the game the player's video starts. shots: the analyzed throws, by clip. */
export function Timeline({ ends, end, current, video, offset, shots, onThrow, onSeek }: {
  ends: [string, Throw[]][]; end: string; current: Throw | null; video: RefObject<HTMLVideoElement | null>; offset: number; shots: Record<string, Shot>;
  onThrow: (r: Throw) => void; onSeek: (t: number) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [{ now, length }, setPlayed] = useState({ now: NaN, length: 0 });

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const o = new ResizeObserver(() => setWidth(el.clientWidth));
    o.observe(el);
    return () => o.disconnect();
  }, []);

  useEffect(() => {
    const v = video.current;
    if (!v) return;
    const read = () => setPlayed({ now: offset + v.currentTime, length: offset + (v.duration || 0) });
    const on = ["timeupdate", "seeking", "loadedmetadata"];
    on.forEach((e) => v.addEventListener(e, read));
    read();
    return () => on.forEach((e) => v.removeEventListener(e, read));
  }, [video, offset]);

  // where the throws don't all fit, the chosen one stays in sight
  useEffect(() => {
    const s = strip.current, dot = s?.querySelector<HTMLElement>("[aria-current]");
    if (s) s.scrollLeft = dot ? dot.offsetLeft - s.clientWidth / 2 : 0;
  }, [current, end, width]);

  const stop = (r: Throw) => starts(r) + (seen(r, shots) ?? TYPICAL);

  const blocks = ends.map(([e, rs]) => ({ e, rs, from: starts(rs[0]), to: stop(rs[rs.length - 1]) }));
  const chosen = blocks.find((b) => b.e === end);
  if (!chosen) return null;
  const whole = Math.max(length, blocks[blocks.length - 1].to + 60);
  const x = (t: number) => (100 * t) / whole;                                   // % of the upper line
  const a = chosen.from - 10, b = chosen.to + 20;                               // the lower one shows the last stone stopping
  const X = (t: number) => 1.5 + (97 * (t - a)) / (b - a);
  const px = (percent: number, of = width) => (percent * of) / 100;
  const zero = blocks[0].from;                                                  // elapsed time counts from the game's first throw

  /** The line's ticks from a moment to another: long ones every `each` seconds, with as many numbered as fit, and short ones between. */
  const ticks = (each: number, short: number, from: number, to: number, place: (t: number) => number, of: number) => {
    const wide = (s: number) => px(place(zero + s) - place(zero), of);
    const step = each * ([1, 2, 3, 6].find((n) => wide(n * each) >= 26) ?? 12), every = wide(short) >= 5 ? short : each;
    const first = Math.max(0, Math.ceil((from - zero) / every)), last = Math.floor((to - zero) / every);
    const numbered = Math.ceil((first * every) / step) * step;
    return Array.from({ length: Math.max(0, last - first + 1) }, (_, k) => (first + k) * every).map((s) => (
      <i key={s} className={`tl-mark${s % each ? " short" : ""}`} style={{ left: `${place(zero + s)}%` }}>{s % step === 0 && <span>{s / 60}{s === numbered && " min"}</span>}</i>
    ));
  };
  const started = !!current || now > 0;

  const seek = (e: React.MouseEvent, time: (percent: number) => number) => {
    const r = e.currentTarget.getBoundingClientRect();
    onSeek(Math.min(whole, Math.max(0, time((100 * (e.clientX - r.left)) / r.width))));
  };
  const line = (percent: number) => a + ((percent - 1.5) * (b - a)) / 97;

  return (
    <section className="timeline" aria-label="Timeline">
      <span className="tl-name">Game</span>
      <div className="tl-game" ref={box} onClick={(e) => seek(e, (p) => (p * whole) / 100)}>
        <i className="tl-line" />
        {ticks(300, 60, zero, whole, x, width)}
        {blocks.map(({ e, from, to }) => {
          const min = Math.max(1, Math.round((to - from) / 60));
          return (
            <button key={e} className="tl-end" aria-current={e === end || undefined}
              style={{ left: `${x(from)}%`, width: `${x(to) - x(from)}%` }}
              title={`End ${e}: ${clock(from - zero)} to ${clock(to - zero)} into the game, ${min} min from the first throw until the last stopped`}
              onClick={(ev) => { if (ev.detail === 0) { ev.stopPropagation(); onSeek(from); } }}>
              <b>{e}</b>
            </button>
          );
        })}
        {blocks.flatMap(({ rs }) => rs.map((r) => <i key={r.time_s} className={`tl-tick ${r.team || "none"}`} style={{ left: `${x(starts(r))}%`, width: `${x(stop(r)) - x(starts(r))}%` }} />))}
        {started && <i className="tl-now" style={{ left: `${x(now)}%` }} />}
      </div>
      <svg className="tl-zoom" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
        <path d={`M${x(chosen.from)} 0H${x(chosen.to)}L100 10H0Z`} />
      </svg>
      <span className="tl-name">End {end}</span>
      <div className="tl-scroll" ref={strip}>
      <div className="tl-throws" style={{ minWidth: DOTS }} onClick={(e) => seek(e, line)}>
        <i className="tl-line" />
        {started && now > a && <i className="tl-line seen" style={{ width: `${Math.min(97, X(now) - 1.5)}%` }} />}
        {ticks(60, 15, a, b, X, Math.max(width, DOTS))}
        {chosen.rs.map((r, i) => {
          const before = chosen.rs[i - 1];
          const when = `S${r.stone}, ${clock(starts(r) - zero)} to ${clock(stop(r) - zero)}${seen(r, shots) ? "" : " (typical length: not analyzed, or not seen stopping)"}${before ? `, ${clock(starts(r) - starts(before))} after S${before.stone}` : ""}`;
          return (
            <button key={r.time_s} className={`tl-throw ${r.team || "none"}`} style={{ left: `${X(starts(r))}%`, width: `${X(stop(r)) - X(starts(r))}%` }} disabled={!r.clip}
              aria-current={(!!r.clip && r.clip === current?.clip) || undefined} aria-label={`End ${end}, ${when}`}
              title={when} onClick={(e) => { e.stopPropagation(); onThrow(r); }}>
              <i /><span>S{r.stone}</span>
            </button>
          );
        })}
        {started && now >= a && now <= b && <i className="tl-now" style={{ left: `${X(now)}%` }} />}
      </div>
      </div>
    </section>
  );
}
