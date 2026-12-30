import { ReactNode } from "react";
import { Shot, ShotExit, ShotMove, ShotStone } from "../api";
import { zone, zoneEdges } from "./zones";

// Drawn in feet with the button at (0, 0), so the stones and rings are to scale.
const R = 0.475;
const STAR = "M0 -6.5L1.6 -2.3L6.2 -2L2.7 .9L3.8 5.3L0 2.8L-3.8 5.3L-2.7 .9L-6.2 -2L-1.6 -2.3Z";

type Colour = ShotStone["colour"] | "grey";        // grey: in the legend, for either
const FILL = { red: "#d0352b", yellow: "#f5c21b", grey: "#9aa5af" };
const INK = { red: "#a3241c", yellow: "#a87900", grey: "#5b6670" };

/** origin: where a stone lay before it was moved, with a dotted rim. */
function Stone({ s, thrown, faded = 1, origin }: { s: Point & { colour: Colour }; thrown?: boolean; faded?: number; origin?: boolean }) {
  return (
    <g transform={`translate(${s.x} ${s.y}) scale(${R / 10})`}>
      {faded < 1 && <circle r={10} fill="#f8fafb" />}{/* so the rings don't show through */}
      <g opacity={faded}>
        {origin
          ? <circle r={9.6} fill="none" stroke="#1b1b1b" strokeWidth={2} strokeDasharray="3 3.03" />
          : <circle r={10} fill="#4a4a4a" />}
        <circle r={thrown ? 8.5 : 7.5} fill={FILL[s.colour]} />
        {thrown
          ? <path d={STAR} fill={s.colour === "yellow" ? "#2c2c2c" : "#fff"} />
          : <rect x={-1.5} y={-5} width={3} height={10} rx={1.5} fill={s.colour === "yellow" ? "#4a4a4a" : "#fff"} />}
      </g>
    </g>
  );
}

interface Point { x: number; y: number }
interface Mark { colour: Colour; thrown?: boolean; guarded?: boolean; at: ShotExit }
interface Out { i: number | null; from?: ShotStone; colour: ShotStone["colour"]; thrown: boolean; guarded?: boolean; at: ShotExit | null }

const CROSS = "M-5.8 -5.8L5.8 5.8M5.8 -5.8L-5.8 5.8";

/** An X in place of a stone, no wider than the stone. Its arrow or ring has the stone's colour. */
function Cross({ colour }: { colour: string }) {
  return (
    <g fill="none" strokeLinecap="round">
      <path d={CROSS} stroke="#fff" strokeWidth={6} />
      <path d={CROSS} stroke={colour} strokeWidth={3.8} />
    </g>
  );
}

const SHIELD = "M0 -10L7.6 -8V-1.5C7.6 4.5 4.5 7 0 10C-4.5 7 -7.6 4.5 -7.6 -1.5V-8Z";

/** Instead of an X: a stone the throw wasn't allowed to take out. Never the thrown one, so it has the line. */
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

/** An X where a stone out of play lies: gray, or orange-red if a
 *  player touched it while it was sliding, where it last was before that. */
function CrossedOut(mark: Mark) {
  const { colour, guarded, at } = mark;
  return (
    <g transform={`translate(${at.x} ${at.y}) scale(${R / 10})`} role="img"
      aria-label={outLabel(mark, at.burned ? "burned" : "out of play")}>
      {guarded ? <Shield colour={colour} /> : <Cross colour={at.burned ? "#f4511e" : "#4a4a4a"} />}
    </g>
  );
}

/** A stone that's out of play and out of the picture: a ring where it left, pointing the way it went.
 *  empty: for the legend, as either mark can be in it. */
function OutOfFrame({ x, y, empty, ...mark }: Mark & Point & { empty?: boolean }) {
  const { colour, guarded, at } = mark;
  const fill = FILL[colour];
  return (
    <g transform={`translate(${x} ${y}) scale(${R / 10})`} role="img"
      aria-label={outLabel(mark, "out of play, out of the picture")}>
      <path d="M20 -9L32 0L20 9Z" transform={`rotate(${(Math.atan2(at.dy, at.dx) * 180) / Math.PI})`}
        fill={fill} stroke="#4a4a4a" strokeWidth={1} />
      <circle r={18} fill="#fff" stroke="#4a4a4a" strokeWidth={8} />
      <circle r={18} fill="none" stroke={fill} strokeWidth={6} />
      {!empty && (guarded ? <Shield colour={colour} /> : <Cross colour="#4a4a4a" />)}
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
const LENGTH = 26.73;                              // of the ice drawn, always the same: .watch in styles.css sizes the drawing by it
const bottom = (hog: number) => Math.max(LENGTH - 7.15, hog + 1);   // some way before the hog line, which differs a little between sheets
const EVERY_S = 1.5;                               // between ghosts; hits are always shown

interface Step extends Point { t?: number; hit?: number; origin?: boolean }

/** Where the thrown stone comes into the picture on its way to `steps`. */
function entry([a, b]: Point[], hog: number): Point {
  const y = bottom(hog) + R - 0.15;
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

/** The zone numbers down the side, with a tick between them, and lines in front of the house where there are no rings. */
function Zones({ hog }: { hog: number }) {
  const edges = zoneEdges(hog), all = [hog, ...edges, -6];
  return (
    <g aria-hidden="true">
      <path d={edges.map((y, i) => `M-7.5 ${y}${i < 3 ? "H7.5" : "h.6"}`).join("")} stroke="#8496a5" strokeWidth={0.04} strokeDasharray=".2 .2" />
      {all.slice(1).map((y, i) => (
        <text key={i} x={-6.9} y={(all[i] + y) / 2} dy=".35em" textAnchor="middle" fontSize={0.75} fill="#5f7282">{i + 1}</text>
      ))}
    </g>
  );
}

const BUTTON = 0.8;                                // as painted at the club, measured in the overhead view

function Sheet({ hog, label, children }: { hog: number; label: string; children: ReactNode }) {
  return (
    <svg className="sheet" viewBox={`-7.525 -7.125 15.05 ${bottom(hog) + 7.15}`} role="img" aria-label={label}>
      <g stroke="#5f7282" strokeWidth={0.04}>
        <circle r={6} fill="#5b9fc9" /><circle r={4} fill="#f8fafb" />
        <circle r={2} fill="#df7674" /><circle r={BUTTON} fill="#f8fafb" />
        <path d={`M0 -7.2V${bottom(hog) + 0.1}M-7.6 0H7.6M-7.6 -6H7.6`} />
      </g>
      <rect x={-7.6} y={hog} width={15.2} height={0.33} fill="#5f7282" />
      <Zones hog={hog} />
      {children}
    </svg>
  );
}

const count = (stones: ShotStone[]) =>
  `${stones.filter((s) => s.colour === "red").length} red, ${stones.filter((s) => s.colour === "yellow").length} yellow`;

export type When = "before" | "after";

/** The stones before or after a throw, drawn in the same place, so switching shows what changed. */
export function ShotDiagram({ shot, when, onWhen, children }: { shot: Shot; when: When; onWhen: (w: When) => void; children?: ReactNode }) {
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
  return (
    <div className="shot">
      <div className="shot-card">
        <div className="shot-tabs">
          <div className="seg small" role="radiogroup" aria-label="Show the stones">
            <label><input type="radio" checked={when === "before"} onChange={() => onWhen("before")} /> Before</label>
            <label><input type="radio" checked={when === "after"} onChange={() => onWhen("after")} /> After</label>
          </div>
          <span className="counts small" role="img" aria-label={`In play: ${count(shot[when])}`} title={`In play: ${count(shot[when])}`}>
            {(["red", "yellow"] as const).map((c) => (
              <span key={c}><i className={`swatch ${c}`} /> {shot[when].filter((s) => s.colour === c).length}</span>
            ))}
          </span>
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
      </div>
      {children}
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
          <Item text="Intermediate position (every ~1.5 s)"><Stone s={at} faded={0.35} /></Item>
          <Item text="Initial position (when moved)"><Stone s={at} origin faded={0.7} /></Item>
          <Item w={2.6} h={0.7} scale={17} text="Path"><Arrow {...arrow} thrown={false} /></Item>
        </ul>
      </div>
      <div className="outcome">
        <h3>Outcome</h3>
        <ul>
          <Item text="Collision"><Hit x={0} y={0} /></Item>
          <Item text="Burned"><CrossedOut colour="grey" at={{ ...STILL, burned: true }} /></Item>
          <Item text="Out of play"><CrossedOut colour="grey" at={STILL} /></Item>
          {guards && <Item text="Protected stone taken out"><CrossedOut colour="grey" guarded at={STILL} /></Item>}
          <Item w={3} h={2.4} scale={11} text="Out of frame"><OutOfFrame colour="grey" empty at={{ ...STILL, dx: 0.8, dy: -0.6 }} x={-0.2} y={0.1} /></Item>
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

const OVER = { back: "past the back line", side: "over the side line", hog: "back over the hog line" };

/** How the thrown stone ended up, for the list and in a sentence. */
function outcome(shot: Shot): [string, string] {
  const to = shot.thrown_to;
  if (shot.thrown !== null) {
    const { y } = shot.after[shot.thrown], n = zone(y, shot.hog);
    if (y > shot.hog - R) return ["Not Over\nHog Line", "came to rest not over the hog line, but is still in play"];      // it hit another
    return [String(n), `stopped in zone ${n}`];
  }
  if (to?.short) return ["Hogged", "was hogged, so it's out of play"];
  if (to?.burned) return ["Burned", "was burned"];
  if (to?.over) return [{ back: "Past\nBack Line", side: "Over\nSide Line", hog: "Back Over\nHog Line" }[to.over], `went out of play, ${OVER[to.over]}`];
  return ["Out", "went out of play"];
}

/** What the throw did, for the list's columns: the zone it stopped in or how it went out, and how many others moved and went out. */
export function summary(shot: Shot) {
  return { end: outcome(shot)[0], moved: movedCount(shot), out: shot.gone.length, early: shot.protected.length > 0 };
}

/** What the throw did in full sentences. */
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
  return `${first} ${others.filter(Boolean).join("; ")}. ${protectedOut(shot)}`.trim();
}

/** What the drawing has to guess or leave out. */
export function notDrawn(shot: Shot): string[] {
  const seen = shot.moves.find((m) => m.stone === null)?.points.some((p) => p.hit === undefined);
  const lost = [
    ...shot.gone.flatMap((i, k) => (shot.gone_to[k] ? [] : [`a ${shot.before[i].colour} stone`])),
    ...(shot.thrown === null && !shot.thrown_to ? ["the thrown stone"] : []),
  ];
  return [
    !shot.thrown_to?.short && !seen ? "The thrown stone's path is a guess: it wasn't seen on its way." : "",
    lost.length ? `Went out, but not seen where: ${lost.join(", ")}.` : "",
  ].filter(Boolean);
}

/** Says so if the throw took out stones it wasn't allowed to yet. */
export function protectedOut(shot: Shot): string {
  const k = shot.protected.length;
  return !k ? "" : `The throw took out ${k > 1 ? `${k} protected stones` : "a protected stone"} (free guard zone rule)${
    shot.protected_close ? `, unless ${k > 1 ? "one" : "it"} was touching the house: too close to tell` : ""}.`;
}
