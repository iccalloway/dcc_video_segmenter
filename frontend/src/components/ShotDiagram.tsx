import { ReactNode } from "react";
import { Shot, ShotExit, ShotMove, ShotStone } from "../api";

// Drawn in feet with the button at (0, 0), so the stones and rings are to scale.
const R = 0.475;
const STAR = "M0 -6.5L1.6 -2.3L6.2 -2L2.7 .9L3.8 5.3L0 2.8L-3.8 5.3L-2.7 .9L-6.2 -2L-1.6 -2.3Z";

type Colour = ShotStone["colour"] | "grey";        // grey: in the legend, for either
const FILL = { red: "#d0352b", yellow: "#f5c21b", grey: "#9aa5af" };
const INK = { red: "#a3241c", yellow: "#a87900", grey: "#5b6670" };

/** origin: where a stone lay before it was moved, with a dotted rim. plain: without a mark. */
function Stone({ s, thrown, faded = 1, origin, plain }: { s: Point & { colour: Colour }; thrown?: boolean; faded?: number; origin?: boolean; plain?: boolean }) {
  return (
    <g transform={`translate(${s.x} ${s.y}) scale(${R / 10})`} opacity={faded}>
      {origin
        ? <circle r={9.6} fill="none" stroke="#1b1b1b" strokeWidth={2} strokeDasharray="3 3.03" />
        : <circle r={10} fill="#4a4a4a" />}
      <circle r={thrown ? 8.5 : 7.5} fill={FILL[s.colour]} />
      {!plain && (thrown
        ? <path d={STAR} fill={s.colour === "yellow" ? "#2c2c2c" : "#fff"} />
        : <rect x={-1.5} y={-5} width={3} height={10} rx={1.5} fill={s.colour === "yellow" ? "#4a4a4a" : "#fff"} />)}
    </g>
  );
}

interface Point { x: number; y: number }
interface Mark { colour: Colour; thrown?: boolean; plain?: boolean; guarded?: boolean; at: ShotExit }
interface Out { i: number | null; from?: ShotStone; colour: ShotStone["colour"]; thrown: boolean; guarded?: boolean; at: ShotExit | null }

/** An X over a stone, no wider than the stone. */
function Cross({ size, colour }: { size: number; colour: string }) {
  const d = `M${-size} ${-size}L${size} ${size}M${size} ${-size}L${-size} ${size}`;
  return (
    <g fill="none" strokeLinecap="round">
      <path d={d} stroke="#fff" strokeWidth={5} />
      <path d={d} stroke={colour} strokeWidth={3} />
    </g>
  );
}

const SHIELD = "M0 -10L7.6 -8V-1.5C7.6 4.5 4.5 7 0 10C-4.5 7 -7.6 4.5 -7.6 -1.5V-8Z";

/** Instead of a crossed-out stone: one the throw wasn't allowed to take out. Never the thrown one, so it has the line. */
function Shield({ colour }: { colour: Colour }) {
  return (
    <>
      <path d={SHIELD} fill="#4a4a4a" />
      <path d={SHIELD} transform="scale(.82)" fill="#fff" />
      <path d={SHIELD} transform="scale(.66)" fill={FILL[colour]} />
      <rect x={-1.2} y={-4} width={2.4} height={7.6} rx={1.2} fill={colour === "yellow" ? "#4a4a4a" : "#fff"} />
    </>
  );
}

const outLabel = ({ colour, thrown, guarded }: Mark, how: string) =>
  `${guarded ? "protected " : ""}${colour} stone${thrown ? ", the one thrown," : ""} ${how}`;

/** A stone out of play, crossed out where it lies: gray, or orange-red if a
 *  player touched it while it was sliding, where it last was before that. */
function CrossedOut(mark: Mark) {
  const { colour, thrown, plain, guarded, at } = mark;
  return (
    <g role="img" aria-label={outLabel(mark, at.burned ? "burned" : "out of play")}>
      {!guarded && <Stone s={{ x: at.x, y: at.y, colour }} thrown={thrown} plain={plain} />}
      <g transform={`translate(${at.x} ${at.y}) scale(${R / 10})`}>
        {guarded ? <Shield colour={colour} /> : <Cross size={5.3} colour={at.burned ? "#f4511e" : "#4a4a4a"} />}
      </g>
    </g>
  );
}

/** A stone that's out of play and out of the picture: a ring where it left, pointing the way it went. */
function OutOfFrame({ x, y, ...mark }: Mark & Point) {
  const { colour, thrown, plain, guarded, at } = mark;
  const fill = FILL[colour];
  return (
    <g transform={`translate(${x} ${y}) scale(${R / 10})`} role="img"
      aria-label={outLabel(mark, "out of play, out of the picture")}>
      <path d="M20 -9L32 0L20 9Z" transform={`rotate(${(Math.atan2(at.dy, at.dx) * 180) / Math.PI})`}
        fill={fill} stroke="#4a4a4a" strokeWidth={1} />
      <circle r={18} fill="#fff" stroke="#4a4a4a" strokeWidth={8} />
      <circle r={18} fill="none" stroke={fill} strokeWidth={6} />
      {guarded ? <Shield colour={colour} /> : (
        <>
          <g transform={`scale(${10 / R})`}><Stone s={{ x: 0, y: 0, colour }} thrown={thrown} plain={plain} /></g>
          <Cross size={6.4} colour="#4a4a4a" />
        </>
      )}
    </g>
  );
}

/** A mark where two stones touched. */
function Hit({ x, y }: Point) {
  const points = Array.from({ length: 16 }, (_, i) => {
    const a = (i * Math.PI) / 8, r = i % 2 ? 0.21 : 0.48;
    return `${(x + r * Math.cos(a)).toFixed(2)},${(y + r * Math.sin(a)).toFixed(2)}`;
  });
  return <polygon className="hit" points={points.join(" ")} fill="#1b1b1b" stroke="#fff" strokeWidth={0.06} />;
}

const far = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);

/** From the edge of a stone at `from` to just short of one at `to`: solid for the thrown stone, dotted for others. */
function Arrow({ from, to, colour, thrown, short }: { from: Point; to: Point; colour: Colour; thrown: boolean; short: number }) {
  const gap = 0.04, length = far(from, to) - R - short - 2 * gap;
  if (length < 0.05) return null;                  // they touch
  const head = Math.min(0.5, length), half = Math.max(0.14, head * 0.48);
  return (
    <g transform={`translate(${from.x} ${from.y}) rotate(${(Math.atan2(to.y - from.y, to.x - from.x) * 180) / Math.PI}) translate(${R + gap} 0)`}
      className={thrown ? "arrow" : "arrow dotted"}>
      {length > head + 0.1 && (
        <line x1={0.08} x2={length - head} stroke={INK[colour]} strokeWidth={thrown ? 0.13 : 0.16}
          strokeLinecap={thrown ? "butt" : "round"} strokeDasharray={thrown ? undefined : ".001 .3"} />
      )}
      <path d={`M${length - head} ${-half}L${length} 0L${length - head} ${half}Z`} fill={INK[colour]} />
    </g>
  );
}

const ROOM = 0.5;                                  // for an arrow; a ghost that leaves less isn't drawn
const BELOW = 1.9;                                 // how much ice is drawn before the hog line
const EVERY_S = 1.5;                               // between ghosts; hits are always shown

interface Step extends Point { t?: number; hit?: number; origin?: boolean }

/** Where the thrown stone comes into the picture on its way to `steps`. */
function entry([a, b]: Point[], hog: number): Point {
  const y = hog + BELOW + R - 0.15;
  const turn = b && a.y - b.y > 2 ? Math.max(-0.3, Math.min(0.3, (a.x - b.x) / (a.y - b.y))) : 0;
  return { x: a.x + turn * (y - a.y), y };
}

/** A stone's way: faded where it was seen, clearer where it lay and where it
 *  hit another, with an arrow from each place to the next. */
function Trail({ colour, thrown, move, from, to, room, hog }: { colour: ShotStone["colour"]; thrown: boolean; hog: number; move?: ShotMove; from?: Point; to?: Point; room: number }) {
  const points: Step[] = move?.points ?? [];
  const origin: Step | null = from ? { ...from, t: points.length ? points[0].t! - 0.5 : 0, origin: true } : null;
  const keys = [...(origin ? [origin] : []), ...points.filter((p) => p.hit !== undefined)];
  const steps: Step[] = origin ? [origin] : [];
  for (const p of points) {
    const before = steps[steps.length - 1];
    if (p.hit !== undefined
      || ((!before || p.t! - before.t! > EVERY_S - 0.15) && [...keys, ...(before ? [before] : [])].every((k) => far(k, p) > 2 * R + ROOM)
        && (!to || far(to, p) > room + R + ROOM))) steps.push(p);
  }
  const seen: Point[] = to ? [...steps, to] : steps;
  const stops = thrown && seen.length ? [entry(steps[0]?.hit === undefined ? seen : [seen[0]], hog), ...seen] : seen;
  return (
    <>
      {steps.map((p, i) => (
        <Stone key={i} s={{ x: p.x, y: p.y, colour }} thrown={thrown} origin={p.origin} faded={p.origin || p.hit !== undefined ? 0.55 : 0.3} />
      ))}
      {stops.slice(1).map((p, i) => (
        <Arrow key={i} from={stops[i]} to={p} colour={colour} thrown={thrown} short={p === to ? room : R} />
      ))}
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
    <svg className="sheet" viewBox={`-7.6 -7.2 15.2 ${hog + BELOW + 7.3}`} role="img" aria-label={label}>
      <rect x={-7.5} y={-7.1} width={15} height={hog + BELOW + 7.1} rx={0.2} fill="#eef3f6" stroke="#8496a5" strokeWidth={0.05} />
      <circle r={6} fill="#bccbd8" /><circle r={4} fill="#f8fafb" />
      <circle r={2} fill="#bccbd8" /><circle r={0.5} fill="#f8fafb" />
      <path d={`M0 -7.1V${hog + BELOW}M-7.5 0H7.5M-7.5 -6H7.5`} stroke="#8496a5" strokeWidth={0.04} />
      <rect x={-7.5} y={hog} width={15} height={0.33} fill="#5f7282" />
      {children}
    </svg>
  );
}

const count = (stones: ShotStone[]) =>
  `${stones.filter((s) => s.colour === "red").length} red, ${stones.filter((s) => s.colour === "yellow").length} yellow`;

export type When = "before" | "after";

/** The stones before or after a throw, drawn in the same place, so switching shows what changed. */
export function ShotDiagram({ shot, when, onWhen }: { shot: Shot; when: When; onWhen: (w: When) => void }) {
  const moved = shot.after.flatMap((s, i) => {
    const w = shot.was[i];
    if (w === null) return [];
    const b = shot.before[w];
    return Math.hypot(b.x - s.x, b.y - s.y) >= 0.4 ? [{ i: w, from: b, to: s }] : [];
  });
  const out: Out[] = [
    ...shot.gone.map((i, k) => ({ i, from: shot.before[i], colour: shot.before[i].colour, thrown: false, guarded: shot.protected.includes(i), at: shot.gone_to[k] })),
    ...(shot.thrown === null ? [{ i: null, colour: shot.colour, thrown: true, at: shot.thrown_to }] : []),
  ];
  const move = (i: number | null) => shot.moves.find((m) => m.stone === i);
  const hits = shot.moves.flatMap((m) => m.points.flatMap((p) => {
    const other = p.hit === undefined ? null : shot.before[p.hit];
    return other ? [{ x: (p.x + other.x) / 2, y: (p.y + other.y) / 2 }] : [];
  }));
  const lying = (at: ShotExit | null) => Boolean(at?.burned || at?.lies);      // it's drawn where it was
  const crossed = out.flatMap((o) => (o.at && lying(o.at) ? [{ ...o, at: o.at }] : []));
  const rings = place(out.filter((o) => !lying(o.at)), shot.hog, [...shot.after, ...crossed.map((o) => ({ ...o.at, colour: o.colour }))]);
  const trails = [
    ...moved.map(({ from, to, i }) => ({ colour: to.colour, thrown: false, move: move(i), from, to, room: R })),
    ...(shot.thrown === null ? [] : [{ colour: shot.colour, thrown: true, move: move(null), to: shot.after[shot.thrown], room: R }]),
    ...rings.filter((o) => !o.at.short).map((o) => ({ colour: o.colour, thrown: o.thrown, move: move(o.i), from: o.from, to: { x: o.x, y: o.y }, room: 0.95 })),
    ...crossed.map((o) => ({ colour: o.colour, thrown: o.thrown, move: move(o.i), from: o.from, to: o.at, room: R })),
    ...out.filter((o) => !o.at).map((o) => ({ colour: o.colour, thrown: o.thrown, move: move(o.i), from: o.from, room: 0 })),
  ];
  const lost = out.filter((o) => !o.at);
  const unseen = !shot.thrown_to?.short && !move(null)?.points.some((p) => p.hit === undefined);
  return (
    <div className="shot">
      <div className="shot-tabs">
        <div className="seg small" role="radiogroup" aria-label="Show the stones">
          <label><input type="radio" checked={when === "before"} onChange={() => onWhen("before")} /> Before</label>
          <label><input type="radio" checked={when === "after"} onChange={() => onWhen("after")} /> After</label>
        </div>
        <span className="muted small">{count(shot[when])}</span>
      </div>
      {when === "before" ? (
        <Sheet hog={shot.hog} label={`Before: ${count(shot.before)}`}>
          {shot.before.map((s, i) => <Stone key={i} s={s} />)}
        </Sheet>
      ) : (
        <Sheet hog={shot.hog} label={`After: ${count(shot.after)}`}>
          {trails.map((t, i) => <Trail key={`t${i}`} {...t} hog={shot.hog} />)}
          {shot.after.map((s, i) => <Stone key={i} s={s} thrown={i === shot.thrown} />)}
          {crossed.map((o, i) => <CrossedOut key={`b${i}`} {...o} />)}
          {rings.map((o, i) => <OutOfFrame key={`o${i}`} {...o} />)}
          {hits.map((h, i) => <Hit key={`h${i}`} {...h} />)}
        </Sheet>
      )}
      {when === "after" && unseen && <p className="muted small">The thrown stone wasn't seen on its way, so its path is a guess.</p>}
      {when === "after" && lost.length > 0 && (
        <p className="muted small">
          Went out, but not seen where: {lost.map((o) => (o.thrown ? `the thrown ${o.colour} stone` : `a ${o.colour} stone`)).join(", ")}
        </p>
      )}
    </div>
  );
}

const STILL: ShotExit = { x: 0, y: 0, dx: 0, dy: 0 };

function Item({ w = 1.2, h = 1.2, scale = 20, text, children }: { w?: number; h?: number; scale?: number; text: string; children: ReactNode }) {
  return (
    <li>
      <span className="icon">
        <svg viewBox={`${-w / 2} ${-h / 2} ${w} ${h}`} width={w * scale} height={h * scale} aria-hidden="true">{children}</svg>
      </span>
      {text}
    </li>
  );
}

/** What the drawing's marks mean. Grey stands for either colour. */
export function ShotLegend({ guards }: { guards: boolean }) {
  const at = { x: 0, y: 0, colour: "grey" as const };
  const arrow = { from: { x: -1.3 - R, y: 0 }, to: { x: 1.3 + R, y: 0 }, colour: "grey" as const, short: R };
  return (
    <section className="shot-key" aria-label="Legend">
      <div>
        <h3>Thrown stone</h3>
        <ul>
          <Item text="Final position"><Stone s={at} thrown /></Item>
          <Item text="Intermediate position (every ~1.5 s)"><Stone s={at} thrown faded={0.35} /></Item>
          <Item w={2.6} h={0.7} scale={17} text="Path"><Arrow {...arrow} thrown /></Item>
        </ul>
      </div>
      <div>
        <h3>Other stone</h3>
        <ul>
          <Item text="Final position"><Stone s={at} /></Item>
          <Item text="Initial position (when moved)"><Stone s={at} origin faded={0.7} /></Item>
          <Item text="Intermediate position (every ~1.5 s)"><Stone s={at} faded={0.35} /></Item>
          <Item w={2.6} h={0.7} scale={17} text="Path"><Arrow {...arrow} thrown={false} /></Item>
        </ul>
      </div>
      <div className="outcome">
        <h3>Outcome</h3>
        <ul>
          <Item text="Collision"><Hit x={0} y={0} /></Item>
          <Item text="Burned"><CrossedOut colour="grey" plain at={{ ...STILL, burned: true }} /></Item>
          <Item text="Out of play"><CrossedOut colour="grey" plain at={STILL} /></Item>
          <Item w={3} h={2.4} scale={11} text="Out of play, out of frame"><OutOfFrame colour="grey" plain at={{ ...STILL, dx: 0.8, dy: -0.6 }} x={-0.2} y={0.1} /></Item>
          {guards && <Item text="Protected stone taken out"><CrossedOut colour="grey" guarded at={STILL} /></Item>}
        </ul>
      </div>
    </section>
  );
}

function movedCount(shot: Shot): number {
  return shot.after.filter((s, i) => {
    const w = shot.was[i];
    return w !== null && Math.hypot(shot.before[w].x - s.x, shot.before[w].y - s.y) >= 0.4;
  }).length;
}

/** Where a stone in play lies. Biting the house counts as in it. */
function lies(s: Point): "in the house" | "guard" | "behind the house" {
  return Math.hypot(s.x, s.y) < 6 + R ? "in the house" : s.y > 0 ? "guard" : "behind the house";
}

const OVER = { back: "past the back line", side: "over the side line", hog: "back over the hog line" };

/** How the thrown stone ended up, for the list and in a sentence. */
function outcome(shot: Shot): [string, string] {
  const to = shot.thrown_to;
  if (shot.thrown !== null) {
    const where = lies(shot.after[shot.thrown]);
    return where === "guard" ? ["Guard", "stayed in play as a guard"]
      : [where === "in the house" ? "In house" : "Behind house", `stayed in play, ${where}`];
  }
  if (to?.short) return ["Hogged", "was hogged, so it's out of play"];
  if (to?.burned) return ["Burned", "was burned"];
  if (to?.over) return [{ back: "Past back line", side: "Over side line", hog: "Back over hog line" }[to.over], `went out of play, ${OVER[to.over]}`];
  return ["Out of play", "went out of play"];
}

/** What the throw did, for the list. */
export function describe(shot: Shot): string {
  const n = movedCount(shot);
  const parts = [outcome(shot)[0]];
  if (n) parts.push(`${n} moved`);
  if (shot.gone.length) parts.push(`${shot.gone.length} removed`);
  if (shot.protected.length) parts.push("protected stone out");
  return parts.join(" · ") + (shot.sure ? "" : " (?)");
}

/** The same in full sentences. */
export function describeFully(shot: Shot): string {
  const n = movedCount(shot), burned = shot.gone_to.filter((t) => t?.burned).length;
  const left = shot.gone_to.filter((t) => !t?.burned).map((t) => (t?.over ? `, ${OVER[t.over]}` : ""));
  const first = `The thrown ${shot.colour} stone ${outcome(shot)[1]}.`;
  if (!shot.before.length) return `${first} No other stones were in play.`;
  if (!n && !left.length && !burned) return `${first} No other stone moved.`;
  const others = [n && `${n} other${n > 1 ? "s" : ""} moved`,
    ...[...new Set(left)].map((over) => {
      const k = left.filter((o) => o === over).length;
      return `${k} other${k > 1 ? "s" : ""} went out of play${over}`;
    }),
    burned && `${burned} other${burned > 1 ? "s were" : " was"} burned`];
  const k = shot.protected.length;
  const early = !k ? "" : ` The throw took out ${k > 1 ? `${k} protected stones` : "a protected stone"} (free guard zone rule)${
    shot.protected_close ? `, unless ${k > 1 ? "one" : "it"} was touching the house: too close to tell` : ""}.`;
  return `${first} ${others.filter(Boolean).join("; ")}.${early}`;
}
