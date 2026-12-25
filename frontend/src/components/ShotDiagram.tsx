import { ReactNode } from "react";
import { Shot, ShotExit, ShotMove, ShotStone } from "../api";

// Drawn in feet with the button at (0, 0), so the stones and rings are to scale.
const R = 0.475;
const STAR = "M0 -6.5L1.6 -2.3L6.2 -2L2.7 .9L3.8 5.3L0 2.8L-3.8 5.3L-2.7 .9L-6.2 -2L-1.6 -2.3Z";

function Stone({ s, thrown, faded = 1 }: { s: ShotStone; thrown?: boolean; faded?: number }) {
  const red = s.colour === "red";
  return (
    <g transform={`translate(${s.x} ${s.y}) scale(${R / 10})`} opacity={faded}>
      <circle r={10} fill="#4a4a4a" />
      <circle r={thrown ? 8.5 : 7.5} fill={red ? "#d0352b" : "#f5c21b"} />
      {thrown
        ? <path d={STAR} fill={red ? "#fff" : "#2c2c2c"} />
        : <rect x={-1.5} y={-5} width={3} height={10} rx={1.5} fill={red ? "#fff" : "#4a4a4a"} />}
    </g>
  );
}

interface Out { i: number | null; from?: ShotStone; colour: ShotStone["colour"]; thrown: boolean; at: ShotExit | null }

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
        <path d={cross} stroke="#fff" strokeWidth={7} />
        <path d={cross} stroke="#f4511e" strokeWidth={4.4} />
      </g>
    </g>
  );
}

interface Point { x: number; y: number }

/** A mark where two stones touched. */
function Hit({ x, y }: Point) {
  const points = Array.from({ length: 16 }, (_, i) => {
    const a = (i * Math.PI) / 8, r = i % 2 ? 0.16 : 0.36;
    return `${(x + r * Math.cos(a)).toFixed(2)},${(y + r * Math.sin(a)).toFixed(2)}`;
  });
  return <polygon className="hit" points={points.join(" ")} fill="#1b1b1b" stroke="#fff" strokeWidth={0.06} />;
}

const far = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);

const arrowRoom = (from: Point, to: Point, short: number) => far(from, to) - R - short - 0.2;

/** From the edge of a stone at `from` to just short of one at `to`. */
function Arrow({ from, to, colour, unseen, short }: { from: Point; to: Point; colour: ShotStone["colour"]; unseen?: boolean; short: number }) {
  const length = arrowRoom(from, to, short);
  const head = Math.min(0.5, length);
  return (
    <g transform={`translate(${from.x} ${from.y}) rotate(${(Math.atan2(to.y - from.y, to.x - from.x) * 180) / Math.PI}) translate(${R + 0.1} 0)`}
      className={unseen ? "arrow unseen" : "arrow"}>
      {length > head && <line x2={length - head} stroke={ink(colour)} strokeWidth={0.13} strokeDasharray={unseen ? ".3 .2" : undefined} />}
      <path d={`M${length - head} -.24L${length} 0L${length - head} .24Z`} fill={ink(colour)} />
    </g>
  );
}

interface Step extends Point { t?: number; hit?: number; key?: boolean }

/** A stone's way: faded where it was seen, clearer where it lay and where it hit
 *  another. Arrows leave those places, and bridge stretches where it wasn't seen. */
function Trail({ colour, move, from, to, room }: { colour: ShotStone["colour"]; move?: ShotMove; from?: Point; to?: Point; room: number }) {
  const points: Step[] = move?.points ?? [];
  const keys: Step[] = [...(from ? [{ ...from, key: true }] : []), ...points.filter((p) => p.hit !== undefined).map((p) => ({ ...p, key: true }))];
  const steps: Step[] = from ? [keys[0]] : [];
  for (const p of points) {
    if (p.hit !== undefined) steps.push({ ...p, key: true });
    else if (keys.every((k) => far(k, p) > 1.05) && (!to || far(to, p) > room + R + 0.1)
      && (!steps.length || far(steps[steps.length - 1], p) > 1.05)) steps.push(p);
  }
  const seen = steps.length;
  let due = true;                                  // an arrow, at the first step with room for one
  if (to) steps.push(to);
  return (
    <>
      {steps.slice(0, seen).map((p, i) => <Stone key={i} s={{ x: p.x, y: p.y, colour }} faded={p.key ? 0.55 : 0.22} />)}
      {steps.slice(1).map((p, i) => {
        const a = steps[i], last = i + 1 === seen;
        const unseen = far(a, p) > 2.5 && (p.t === undefined || a.t === undefined || p.t - a.t > 1.2);
        const short = last ? room : R;
        due ||= !!a.key || unseen;
        if (!due || arrowRoom(a, p, short) < 0.35) return null;
        due = false;
        return <Arrow key={i} from={a} to={p} colour={colour} unseen={unseen} short={short} />;
      })}
    </>
  );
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
    return Math.hypot(b.x - s.x, b.y - s.y) >= 0.4 ? [{ i: w, from: b, to: s }] : [];
  });
  const out: Out[] = [
    ...shot.gone.map((i, k) => ({ i, from: shot.before[i], colour: shot.before[i].colour, thrown: false, at: shot.gone_to[k] })),
    ...(shot.thrown === null ? [{ i: null, colour: shot.colour, thrown: true, at: shot.thrown_to }] : []),
  ];
  const move = (i: number | null) => shot.moves.find((m) => m.stone === i);
  const hits = shot.moves.flatMap((m) => m.points.flatMap((p) => {
    const other = p.hit === undefined ? null : shot.before[p.hit];
    return other ? [{ x: (p.x + other.x) / 2, y: (p.y + other.y) / 2 }] : [];
  }));
  const burned = out.flatMap((o) => (o.at?.burned ? [{ ...o, at: o.at }] : []));
  const rings = place(out.filter((o) => !o.at?.burned), shot.hog, [...shot.after, ...burned.map((o) => ({ ...o.at, colour: o.colour }))]);
  const trails = [
    ...moved.map(({ from, to, i }) => ({ colour: to.colour, move: move(i), from, to, room: R })),
    ...(shot.thrown === null ? [] : [{ colour: shot.colour, move: move(null), to: shot.after[shot.thrown], room: R }]),
    ...rings.map((o) => ({ colour: o.colour, move: move(o.i), from: o.from, to: { x: o.x, y: o.y }, room: 0.95 })),
    ...burned.map((o) => ({ colour: o.colour, move: move(o.i), from: o.from, to: o.at, room: 0.75 })),
    ...out.filter((o) => !o.at).map((o) => ({ colour: o.colour, move: move(o.i), from: o.from, room: 0 })),
  ];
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
          {trails.map((t, i) => <Trail key={`t${i}`} {...t} />)}
          {shot.after.map((s, i) => <Stone key={i} s={s} thrown={i === shot.thrown} />)}
          {burned.map((o, i) => <Burned key={`b${i}`} {...o} />)}
          {rings.map((o, i) => <OutOfPlay key={`o${i}`} {...o} />)}
          {hits.map((h, i) => <Hit key={`h${i}`} {...h} />)}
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
