import { RefObject, useEffect, useRef, useState } from "react";
import { Shot, Throw } from "../api";

const at = (r: Throw) => parseFloat(r.time_s);
const TYPICAL = 20;                                // s from the release until the stones lie still; 16 to 25 in the analyzed throws
const DOTS = 760;                                  // px the throws of an end need; a phone scrolls them

/** 754 → 12:34, 3754 → 1:02:34 */
const clock = (s: number) => {
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, two = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(t % 60)}` : `${m}:${two(t % 60)}`;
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

  /** When the last stone a throw moved was seen moving, in seconds after the release. */
  const seen = (r: Throw) => {
    const last = Math.max(0, ...(shots[r.clip]?.moves ?? []).flatMap((m) => m.points.map((p) => p.t))) - Math.min(5, at(r));      // the clip starts 5 s before
    return last > 5 ? last : null;
  };
  const lasts = (r: Throw) => seen(r) ?? TYPICAL;
  const stop = (r: Throw) => at(r) + lasts(r);

  const blocks = ends.map(([e, rs]) => ({ e, rs, from: at(rs[0]), to: stop(rs[rs.length - 1]) }));
  const chosen = blocks.find((b) => b.e === end);
  if (!chosen) return null;
  const whole = Math.max(length, blocks[blocks.length - 1].to + 60);
  const x = (t: number) => (100 * t) / whole;                                   // % of the upper line
  const a = chosen.from - 15, b = chosen.to + 20;                               // the lower one shows the last stone stopping
  const X = (t: number) => 1.5 + (97 * (t - a)) / (b - a);
  const px = (percent: number, of = width) => (percent * of) / 100;
  const zero = blocks[0].from;                                                  // elapsed time counts from the game's first throw

  /** Marks every `each` minutes from a moment to another, with as many of them numbered as fit. */
  const marks = (each: number, from: number, to: number, place: (t: number) => number, of: number) => {
    const step = [1, 2, 3, 6].find((n) => px(place(zero + n * each * 60) - place(zero), of) >= 26) ?? 12;
    const first = Math.max(0, Math.ceil((from - zero) / 60 / each)), last = Math.floor((to - zero) / 60 / each);
    const numbered = Math.ceil(first / step) * step;
    return Array.from({ length: Math.max(0, last - first + 1) }, (_, k) => first + k).map((n) => (
      <i key={n} className="tl-mark" style={{ left: `${place(zero + n * each * 60)}%` }}>{n % step === 0 && <span>{n * each}{n === numbered && " min"}</span>}</i>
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
      <div className="tl-clock" ref={box} title="Minutes since the game's first throw">{marks(5, zero, whole, x, width)}</div>
      <span className="tl-name">Game</span>
      <div className="tl-game" onClick={(e) => seek(e, (p) => (p * whole) / 100)}>
        {blocks.map(({ e, rs, from, to }) => {
          const min = Math.max(1, Math.round((to - from) / 60));
          return (
            <button key={e} className="tl-end" aria-current={e === end || undefined}
              style={{ left: `${x(from)}%`, width: `${x(to) - x(from)}%` }}
              title={`End ${e}: ${clock(from - zero)} to ${clock(to - zero)} into the game, ${min} min from the first throw until the last stopped`}
              onClick={(ev) => { if (ev.detail === 0) { ev.stopPropagation(); onThrow(rs[0]); } }}>
              <b>{e}</b>
            </button>
          );
        })}
        {blocks.flatMap(({ rs }) => rs.map((r) => <i key={r.time_s} className={`tl-tick ${r.team || "none"}`} style={{ left: `${x(at(r))}%`, width: `${x(stop(r)) - x(at(r))}%` }} />))}
        {started && <i className="tl-now" style={{ left: `${x(now)}%` }} />}
      </div>
      <svg className="tl-zoom" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
        <path d={`M${x(chosen.from)} 0H${x(chosen.to)}L100 10H0Z`} />
      </svg>
      <span className="tl-name">End {end}</span>
      <div className="tl-scroll" ref={strip}>
      <div className="tl-throws" style={{ minWidth: DOTS }} onClick={(e) => seek(e, line)}>
        {marks(1, a, b, X, Math.max(width, DOTS))}
        <i className="tl-line" />
        {started && now > a && <i className="tl-line seen" style={{ width: `${Math.min(97, X(now) - 1.5)}%` }} />}
        {chosen.rs.map((r, i) => {
          const before = chosen.rs[i - 1], when = `S${r.stone}, thrown ${clock(at(r) - zero)} into the game${before ? `, ${clock(at(r) - at(before))} after S${before.stone}` : ""}. ${seen(r) ? `The stones came to rest after ${Math.round(lasts(r))} s` : `Drawn ${TYPICAL} s long, as most are: not analyzed, or not seen stopping`}`;
          return (
            <button key={r.time_s} className={`tl-throw ${r.team || "none"}`} style={{ left: `${X(at(r))}%`, width: `${X(stop(r)) - X(at(r))}%` }} disabled={!r.clip}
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
