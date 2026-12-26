import { Throw } from "../api";

type Team = Throw["team"];
export type Line = { first: Throw[]; hammer: Throw[] };   // normally one throw each; more if a number is used twice

/** The teams throw in turn and the hammer is the last stone, so even stones are the hammer team's. */
export const hasHammer = (r: Throw) => Number(r.stone) % 2 === 0;

/** The colour of each side: what most of its throws are, so one wrong colour doesn't change it. */
export function sides(rows: Throw[]): { first: Team; hammer: Team } {
  let n = 0; // above 0: red has the hammer
  rows.forEach((r) => { if (r.team) n += (r.team === "red") === hasHammer(r) ? 1 : -1; });
  return n > 0 ? { first: "yellow", hammer: "red" } : n < 0 ? { first: "red", hammer: "yellow" } : { first: "", hammer: "" };
}

/** The throws of an end, two to a line: 1 and 2, 3 and 4, and so on. A throw that's missing leaves its place empty. */
export function lines(rows: Throw[]): Line[] {
  const m = new Map<number, Line>();
  rows.forEach((r) => {
    const k = Math.ceil(Number(r.stone) / 2);
    const line = m.get(k) ?? { first: [], hammer: [] };
    line[hasHammer(r) ? "hammer" : "first"].push(r);
    m.set(k, line);
  });
  return [...m.entries()].sort(([a], [b]) => a - b).map(([, line]) => line);
}
