import { ReactNode } from "react";
import { Shot, ShotStone } from "../api";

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

/** The stones that left play, in rings. Kept off the sheet: which way they went isn't known yet. */
function OutOfPlay({ stones }: { stones: { colour: ShotStone["colour"]; thrown: boolean }[] }) {
  return (
    <div className="shot-out">
      <span className="muted">Went out of play:</span>
      {stones.map(({ colour, thrown }, i) => (
        <svg key={i} viewBox="-22 -22 44 44" role="img" aria-label={`${colour} stone${thrown ? ", the one thrown" : ""}`}>
          <circle r={18} fill="#fff" stroke="#4a4a4a" strokeWidth={7} />
          <circle r={18} fill="none" stroke={colour === "red" ? "#d0352b" : "#f5c21b"} strokeWidth={5} />
          <g transform={`scale(${10 / R})`}><Stone s={{ x: 0, y: 0, colour }} thrown={thrown} /></g>
        </svg>
      ))}
      {!stones.length && <span>none</span>}
    </div>
  );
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
  const out = [
    ...(shot.thrown === null ? [{ colour: shot.colour, thrown: true }] : []),
    ...shot.gone.map((i) => ({ colour: shot.before[i].colour, thrown: false })),
  ];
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
          {shot.gone.map((i) => <Stone key={`g${i}`} s={shot.before[i]} ghost />)}
          {moved.map(({ from, to }, i) => (
            <g key={`m${i}`}>
              <Stone s={from} ghost />
              <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} strokeWidth={0.1} strokeDasharray=".3 .2"
                stroke={to.colour === "red" ? "#a3241c" : "#a87900"} />
            </g>
          ))}
          {shot.after.map((s, i) => <Stone key={i} s={s} thrown={i === shot.thrown} />)}
        </Sheet>
        <OutOfPlay stones={out} />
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
  const parts = [shot.thrown === null ? "Out of play" : "In play"];
  if (n) parts.push(`${n} moved`);
  if (shot.gone.length) parts.push(`${shot.gone.length} removed`);
  return parts.join(" · ") + (shot.sure ? "" : " (?)");
}

/** The same in full sentences. */
export function describeFully(shot: Shot): string {
  const n = movedCount(shot), gone = shot.gone.length;
  const first = `The thrown ${shot.colour} stone ${shot.thrown === null ? "went out of play" : "stayed in play"}.`;
  if (!shot.before.length) return `${first} No other stones were in play.`;
  if (!n && !gone) return `${first} No other stone moved.`;
  const others = [n && `${n} other${n > 1 ? "s" : ""} moved`, gone && `${gone} other${gone > 1 ? "s" : ""} went out of play`];
  return `${first} ${others.filter(Boolean).join(", ")}.`;
}
