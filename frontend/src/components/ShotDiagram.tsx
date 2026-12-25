import { ReactNode } from "react";
import { Shot, ShotExit, ShotStone } from "../api";

// Drawn in feet with the button at (0, 0), so the stones and rings are to scale.
const R = 0.475;
const STAR = "M0 -6.5L1.6 -2.3L6.2 -2L2.7 .9L3.8 5.3L0 2.8L-3.8 5.3L-2.7 .9L-6.2 -2L-1.6 -2.3Z";

function Stone({ s, thrown, ghost }: { s: ShotStone; thrown?: boolean; ghost?: boolean }) {
  const red = s.colour === "red";
  return (
    <g transform={`translate(${s.x} ${s.y}) scale(${R / 10})`} opacity={ghost ? 0.35 : 1}>
      <circle r={10} fill="#4a4a4a" />
      <circle r={thrown ? 8.5 : 7.5} fill={red ? "#d0352b" : "#f5c21b"} />
      {thrown
        ? <path d={STAR} fill={red ? "#fff" : "#2c2c2c"} />
        : <rect x={-1.5} y={-5} width={3} height={10} rx={1.5} fill={red ? "#fff" : "#4a4a4a"} />}
    </g>
  );
}

interface Out { from?: ShotStone; colour: ShotStone["colour"]; thrown: boolean; at: ShotExit | null }

const ink = (c: ShotStone["colour"]) => (c === "red" ? "#a3241c" : "#a87900");

/** A stone that left play: a ring just inside the sheet where it went, pointing the way it left. */
function OutOfPlay({ colour, thrown, at, x, y }: Out & { at: ShotExit; x: number; y: number }) {
  const fill = colour === "red" ? "#d0352b" : "#f5c21b";
  return (
    <g transform={`translate(${x} ${y}) scale(${R / 10})`} role="img"
      aria-label={`${colour} stone${thrown ? ", the one thrown," : ""} out of play`}>
      <path d="M20 -9L32 0L20 9Z" transform={`rotate(${(Math.atan2(at.dy, at.dx) * 180) / Math.PI})`}
        fill={fill} stroke="#4a4a4a" strokeWidth={1} />
      <circle r={18} fill="#fff" stroke="#4a4a4a" strokeWidth={8} />
      <circle r={18} fill="none" stroke={fill} strokeWidth={6} />
      <g transform={`scale(${10 / R})`}><Stone s={{ x: 0, y: 0, colour }} thrown={thrown} /></g>
    </g>
  );
}

/** A stone a player touched while it was sliding: crossed out where it last was before that. */
function Burned({ colour, thrown, at }: Out & { at: ShotExit }) {
  const cross = "M-17 -17L17 17M17 -17L-17 17";
  return (
    <g role="img" aria-label={`${colour} stone${thrown ? ", the one thrown," : ""} burned`}>
      <g transform={`translate(${at.x} ${at.y}) scale(1.25)`}><Stone s={{ x: 0, y: 0, colour }} thrown={thrown} /></g>
      <g transform={`translate(${at.x} ${at.y}) scale(${R / 10})`} fill="none" strokeLinecap="round">
        <path d={cross} stroke="#fff" strokeWidth={4.4} />
        <path d={cross} stroke="#1b1b1b" strokeWidth={2.4} />
      </g>
    </g>
  );
}

interface Point { x: number; y: number }

/** A collision: where a stone at `from` was hit, given that it left towards `to`,
 *  directly away from the stone that hit it. Drawn beside it, away from `clear`. */
function Hit({ from, to, clear, hog }: { from: Point; to: Point; clear: Point; hog: number }) {
  const d = Math.hypot(to.x - from.x, to.y - from.y) || 1;
  const [ux, uy] = [(to.x - from.x) / d, (to.y - from.y) / d];
  const [x, y] = [from.x - ux * R, from.y - uy * R];
  const side = -uy * (clear.x - x) + ux * (clear.y - y) > 0 ? -1 : 1;
  const mid = Math.atan2(ux * side, -uy * side);
  const zigzag = Array.from({ length: 9 }, (_, i) => {
    const a = mid + (i / 8 - 0.5) * 2.1, r = i % 2 ? 1.85 : 1.1;
    return [x + r * Math.cos(a), y + r * Math.sin(a)];
  });
  const up = Math.max(0, Math.max(...zigzag.map((p) => p[1])) - hog + 0.1);      // not over the hog line
  const points = zigzag.map(([px, py]) => `${px.toFixed(2)},${(py - up).toFixed(2)}`);
  return <polyline className="hit" points={points.join(" ")} fill="none" stroke="#1b1b1b" strokeWidth={0.17} strokeLinejoin="miter" />;
}

/** Keeps the rings inside the sheet, and off each other and the stones in play. */
function place(out: Out[], hog: number, stones: ShotStone[]) {
  const done: { x: number; y: number }[] = [];
  return out.flatMap((o) => {
    if (!o.at) return [];
    let x = Math.min(5.9, Math.max(-5.9, o.at.x));
    const y = Math.min(hog - 1.6, Math.max(-5.5, o.at.y));
    const free = (v: number) => done.every((d) => Math.hypot(d.x - v, d.y - y) > 2.3)
      && stones.every((s) => Math.hypot(s.x - v, s.y - y) > 1.6);
    for (let k = 1; !free(x) && k < 12; k++) {
      const next = [x - k * 0.6, x + k * 0.6].find((v) => Math.abs(v) <= 5.9 && free(v));
      if (next !== undefined) x = next;
    }
    done.push({ x, y });
    return [{ ...o, at: o.at, x, y }];
  });
}

function Sheet({ hog, label, children }: { hog: number; label: string; children: ReactNode }) {
  return (
    <svg className="sheet" viewBox={`-7.6 -7.2 15.2 ${hog + 7.9}`} role="img" aria-label={label}>
      <rect x={-7.5} y={-7.1} width={15} height={hog + 7.7} rx={0.2} fill="#eef3f6" stroke="#8496a5" strokeWidth={0.05} />
      <circle r={6} fill="#bccbd8" /><circle r={4} fill="#f8fafb" />
      <circle r={2} fill="#bccbd8" /><circle r={0.5} fill="#f8fafb" />
      <path d={`M0 -7.1V${hog}M-7.5 0H7.5M-7.5 -6H7.5`} stroke="#8496a5" strokeWidth={0.04} />
      <rect x={-7.5} y={hog} width={15} height={0.33} fill="#5f7282" />
      {children}
    </svg>
  );
}

const count = (stones: ShotStone[]) =>
  `${stones.filter((s) => s.colour === "red").length} red, ${stones.filter((s) => s.colour === "yellow").length} yellow`;

export function ShotDiagram({ shot }: { shot: Shot }) {
  const moved = shot.after.flatMap((s, i) => {
    const w = shot.was[i];
    if (w === null) return [];
    const b = shot.before[w];
    return Math.hypot(b.x - s.x, b.y - s.y) >= 0.4 ? [{ from: b, to: s }] : [];
  });
  const out: Out[] = [
    ...shot.gone.map((i, k) => ({ from: shot.before[i], colour: shot.before[i].colour, thrown: false, at: shot.gone_to[k] })),
    ...(shot.thrown === null ? [{ colour: shot.colour, thrown: true, at: shot.thrown_to }] : []),
  ];
  const hits: { from: Point; to: Point }[] = [
    ...moved,
    ...shot.gone.flatMap((i, k) => { const to = shot.gone_to[k]; return to ? [{ from: shot.before[i], to }] : []; }),
  ];
  const last = shot.path[shot.path.length - 1];
  const end = shot.thrown !== null ? shot.after[shot.thrown] : last ? { x: last[0], y: last[1] } : { x: 0, y: 0 };
  const burned = out.flatMap((o) => (o.at?.burned ? [{ ...o, at: o.at }] : []));
  const rings = place(out.filter((o) => !o.at?.burned), shot.hog, [...shot.after, ...burned.map((o) => ({ ...o.at, colour: o.colour }))]);
  const ring = rings.find((o) => o.thrown);         // the path ends at its ring
  const line = ring ? [...shot.path.filter(([x, y]) => y > -5.5 && Math.abs(x) < 5.9 && Math.hypot(x - ring.x, y - ring.y) > 1.3),
    [ring.x, ring.y]] : shot.path;
  const lost = out.filter((o) => !o.at);
  return (
    <div className="shot">
      <figure>
        <figcaption><b>Before</b> <span className="muted">{count(shot.before)}</span></figcaption>
        <Sheet hog={shot.hog} label={`Before: ${count(shot.before)}`}>
          {shot.before.map((s, i) => <Stone key={i} s={s} />)}
        </Sheet>
      </figure>
      <figure>
        <figcaption><b>After</b> <span className="muted">{count(shot.after)}</span></figcaption>
        <Sheet hog={shot.hog} label={`After: ${count(shot.after)}`}>
          {shot.path.length > 1 && (
            <polyline points={line.map(([x, y]) => `${x},${Math.min(shot.hog, y)}`).join(" ")} fill="none"
              stroke={ink(shot.colour)} strokeWidth={0.14} strokeLinejoin="round" />
          )}
          {shot.gone.map((i) => <Stone key={`g${i}`} s={shot.before[i]} ghost />)}
          {moved.map(({ from, to }, i) => (
            <g key={`m${i}`}>
              <Stone s={from} ghost />
              <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} strokeWidth={0.1} strokeDasharray=".3 .2"
                stroke={ink(to.colour)} />
            </g>
          ))}
          {shot.after.map((s, i) => <Stone key={i} s={s} thrown={i === shot.thrown} />)}
          {hits.map((h, i) => <Hit key={`h${i}`} {...h} clear={end} hog={shot.hog} />)}
          {burned.map((o, i) => (
            <g key={`b${i}`}>
              {o.from && (
                <line x1={o.from.x} y1={o.from.y} x2={o.at.x} y2={o.at.y} strokeWidth={0.1} strokeDasharray=".3 .2" stroke={ink(o.colour)} />
              )}
              <Burned {...o} />
            </g>
          ))}
          {rings.map((o, i) => (
            <g key={`o${i}`}>
              {o.from && (
                <line x1={o.from.x} y1={o.from.y} x2={o.x} y2={o.y} strokeWidth={0.1} strokeDasharray=".3 .2" stroke={ink(o.colour)} />
              )}
              <OutOfPlay {...o} />
            </g>
          ))}
        </Sheet>
        {lost.length > 0 && (
          <p className="muted small">
            Went out, but not seen where: {lost.map((o) => (o.thrown ? `the thrown ${o.colour} stone` : `a ${o.colour} stone`)).join(", ")}
          </p>
        )}
      </figure>
    </div>
  );
}

function movedCount(shot: Shot): number {
  return shot.after.filter((s, i) => {
    const w = shot.was[i];
    return w !== null && Math.hypot(shot.before[w].x - s.x, shot.before[w].y - s.y) >= 0.4;
  }).length;
}

/** What the throw did, for the list. */
export function describe(shot: Shot): string {
  const n = movedCount(shot);
  const parts = [shot.thrown !== null ? "In play" : shot.thrown_to?.short ? "Hogged"
    : shot.thrown_to?.burned ? "Burned" : "Out of play"];
  if (n) parts.push(`${n} moved`);
  if (shot.gone.length) parts.push(`${shot.gone.length} removed`);
  return parts.join(" · ") + (shot.sure ? "" : " (?)");
}

/** The same in full sentences. */
export function describeFully(shot: Shot): string {
  const n = movedCount(shot), burned = shot.gone_to.filter((t) => t?.burned).length, gone = shot.gone.length - burned;
  const first = `The thrown ${shot.colour} stone ${shot.thrown !== null ? "stayed in play"
    : shot.thrown_to?.short ? "didn't reach the hog line"
    : shot.thrown_to?.burned ? "was burned" : "went out of play"}.`;
  if (!shot.before.length) return `${first} No other stones were in play.`;
  if (!n && !gone && !burned) return `${first} No other stone moved.`;
  const others = [n && `${n} other${n > 1 ? "s" : ""} moved`, gone && `${gone} other${gone > 1 ? "s" : ""} went out of play`,
    burned && `${burned} other${burned > 1 ? "s were" : " was"} burned`];
  return `${first} ${others.filter(Boolean).join(", ")}.`;
}
