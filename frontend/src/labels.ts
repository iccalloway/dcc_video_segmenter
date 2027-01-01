// Pure helpers for the Manual corrections page.
import { LabelRow } from "./api";

export type Row = LabelRow & { key: number };

export const AGREE = "all sources agree";

/** Unchecked rows with a note saying what's doubtful. */
export const needsLook = (r: LabelRow) => !r.checked && r.note !== "" && r.note !== AGREE;

export const byTime = (rows: Row[]) => [...rows].sort((a, b) => a.time_s - b.time_s);

export function fmtT(s: number) {
  const tenths = Math.round(s * 10);
  const m = Math.floor(tenths / 600);
  return `${m}:${((tenths % 600) / 10).toFixed(1).padStart(4, "0")}`;
}

/** "28:48.2", "1:02:03" or "1728.2" -> seconds; null if it isn't a time. */
export function parseT(text: string): number | null {
  const parts = text.trim().split(":");
  if (!parts.every((p) => /^\d+(\.\d+)?$/.test(p)) || parts.length > 3) return null;
  return parts.reduce((total, p) => total * 60 + parseFloat(p), 0);
}

const other = { red: "yellow", yellow: "red" } as const;

/** Number an end's throws 1, 2, 3... in time order, with alternating colours.
 *  Rows this changes go back to unchecked. */
export function renumber(rows: Row[], end: number, first: "red" | "yellow"): Row[] {
  const order = byTime(rows.filter((r) => r.kind === "throw" && r.end === end)).map((r) => r.key);
  return rows.map((r) => {
    const i = order.indexOf(r.key);
    if (i < 0) return r;
    const stone = i + 1;
    const colour = i % 2 ? other[first] : first;
    return r.stone === stone && r.colour === colour ? r : { ...r, stone, colour, checked: false };
  });
}

/** What looks wrong with an end, in words. */
export function endProblems(throws: Row[], size: number): string[] {
  const out: string[] = [];
  if (throws.length !== size) out.push(`${throws.length} of ${size} throws`);
  const seen = new Set<number>();
  const dup = new Set<number>();
  throws.forEach((r) => r.stone != null && (seen.has(r.stone) ? dup.add(r.stone) : seen.add(r.stone)));
  if (dup.size) out.push(`stone ${[...dup].join(", ")} used twice`);
  if (throws.some((r) => r.stone == null || !r.colour)) out.push("stone or colour missing");
  if (new Set(throws.map((r) => r.direction)).size > 1) out.push("both directions");
  const parity = new Set(
    throws.filter((r) => r.stone != null && r.colour).map((r) => (r.stone! % 2 === 1) === (r.colour === "yellow")),
  );
  if (parity.size > 1) out.push("colours don't alternate");
  if (throws.some((r, i) => i > 0 && r.stone != null && throws[i - 1].stone != null && r.stone < throws[i - 1].stone!))
    out.push("stones out of order");
  return out;
}

/** Number the rest of an end from `from` on: its own stone and colour stay, the
 *  throws after it count up with alternating colours. */
export function renumberFrom(rows: Row[], from: Row): Row[] {
  if (from.end == null || from.stone == null || !from.colour) return rows;
  const order = byTime(rows.filter((r) => r.kind === "throw" && r.end === from.end)).map((r) => r.key);
  const start = order.indexOf(from.key);
  return rows.map((r) => {
    const i = order.indexOf(r.key) - start;
    if (i <= 0 || !order.includes(r.key)) return r;
    const stone = from.stone! + i;
    const colour = i % 2 ? other[from.colour!] : from.colour!;
    return r.stone === stone && r.colour === colour ? r : { ...r, stone, colour, checked: false };
  });
}

/** Likely end, stone and colour for a throw at time t: one on from the throw before it. */
export function suggest(rows: Row[], t: number, size: number): Pick<Row, "end" | "stone" | "colour" | "direction"> {
  const { end, direction } = guessAt(rows, t);
  const inEnd = byTime(rows.filter((r) => r.kind === "throw" && r.end === end));
  const before = inEnd.filter((r) => r.time_s < t).pop();
  const next = inEnd.find((r) => r.time_s >= t);
  const stone = before ? (before.stone == null ? null : before.stone + 1) : 1;
  const beside = before?.colour ?? next?.colour;
  return { end, direction, stone: stone != null && stone > size ? null : stone, colour: beside ? other[beside] : null };
}

/** End and direction a new row at time t most likely belongs to: those of the nearest throw. */
export function guessAt(rows: Row[], t: number): Pick<Row, "end" | "direction"> {
  const near = rows
    .filter((r) => r.kind === "throw")
    .sort((a, b) => Math.abs(a.time_s - t) - Math.abs(b.time_s - t))[0];
  return { end: near?.end ?? 1, direction: near?.direction ?? "to_scoreboard_end" };
}

/** The end each row is listed under. A row that isn't a throw belongs to an end
 *  only if the throws just before and after it are both in that end. */
export function sectionEnds(sorted: Row[]): Map<number, number | null> {
  const nearest = (rows: Row[]) => {
    const m = new Map<number, number | null>();
    let end: number | null = null;
    rows.forEach((r) => {
      if (r.kind === "throw") end = r.end;
      m.set(r.key, end);
    });
    return m;
  };
  const before = nearest(sorted);
  const after = nearest([...sorted].reverse());
  return new Map(sorted.map((r) => [r.key, before.get(r.key) === after.get(r.key) ? before.get(r.key)! : null]));
}
