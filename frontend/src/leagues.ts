import { FreeGuardRule, League, Stream } from "./api";

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const NEAR = 30 * 60; // s a processed game's start may be off its draw's, as in leagues.py

export const usualRule = (stones: 16 | 10): FreeGuardRule => (stones === 10 ? "doubles" : "four");
export const gameLength = (stones: number | null) => (stones === 10 ? 120 : 135); // minutes, unless set

export type Draw = {
  league: League; time: string;
  start: number; end: number; // epoch seconds
  minutes: number; // how long its games last
};

/** The leagues that usually play on a day ("YYYY-MM-DD"), by their first draw. */
export function leaguesOn(leagues: League[], date: string): League[] {
  const weekday = (new Date(`${date}T12:00`).getDay() + 6) % 7; // 0 is Monday
  return leagues.filter((l) => l.weekday === weekday).sort((a, b) => a.times[0].localeCompare(b.times[0]));
}

/** The draws the leagues play on a day. A game lasts as long as its league
    says, else the usual time, or until the next draw if that comes sooner. */
export function drawsOn(leagues: League[], date: string): Draw[] {
  const at = (time: string) => new Date(`${date}T${time}`).getTime() / 1000;
  const draws = leaguesOn(leagues, date)
    .flatMap((league) => league.times.map((time) => ({ league, time, start: at(time) })))
    .sort((a, b) => a.start - b.start);
  return draws.map((d) => {
    const next = draws.find((x) => x.start > d.start)?.start ?? Infinity;
    const usual = gameLength(d.league.stones_per_end);
    const minutes = d.league.duration_min ?? Math.max(30, Math.min(usual, (next - d.start) / 60));
    return { ...d, minutes, end: Math.min(d.start + minutes * 60, next) };
  });
}

/** Whether a finished stream has a draw's game: the test find_replay (replays.py) makes. */
export const hasDraw = (s: Stream, d: Draw) =>
  s.status === "was_live" && s.layout !== "all" && s.duration !== null
  && s.start <= d.start + 600 && Math.min(d.end, s.start + s.duration) - Math.max(d.start, s.start) > 1800;
