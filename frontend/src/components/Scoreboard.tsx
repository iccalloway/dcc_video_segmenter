import { useEffect, useRef } from "react";
import { EndScore, Throw } from "../api";
import { sides } from "./hammer";

const TEAMS = ["red", "yellow"] as const;
const NAME = { red: "Red", yellow: "Yellow" };

/** The score of the game, end by end. Each end is a button that lists its throws. */
export function Scoreboard({ ends, scores: read, chosen, onChoose }: {
  ends: [string, Throw[]][]; scores: EndScore[] | null; chosen: string; onChoose: (end: string) => void;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const scores = read ?? [];
  const of = new Map(scores.map((s) => [s.end, s]));

  // where the ends don't all fit, the chosen one stays in sight
  useEffect(() => {
    const box = strip.current, at = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && at) box.scrollLeft = at.offsetLeft - (box.clientWidth - at.offsetWidth) / 2;
  }, [chosen]);

  const guess = (s?: EndScore) => s?.source === "stones";
  const total = (team: string) => {
    if (!read) return "…";
    const got = scores.filter((s) => s.colour === team);
    return scores.length ? `${got.reduce((n, s) => n + s.points, 0)}${got.some(guess) ? "?" : ""}` : "";
  };
  const say = (end: string, rows: Throw[]) => {
    const s = of.get(end), { hammer } = sides(rows);
    const score = !s ? "" : `${s.colour ? `${NAME[s.colour]} scored ${s.points}` : "Nobody scored"}${guess(s) ? " (estimated from the stones: it isn't on the club's scoreboard)" : ""}`;
    return [`End ${end}`, score, hammer && `${NAME[hammer]} had the hammer`, `${rows.length} throw${rows.length > 1 ? "s" : ""}`, rows[0].check]
      .filter(Boolean).join(". ");
  };

  return (
    <nav className="scoreboard" aria-label="Score and ends">
      <div className="names">
        <span>Team</span>
        {TEAMS.map((t) => <span className={t} key={t}>{NAME[t]}</span>)}
      </div>
      <div className="ends" ref={strip}>
        {ends.map(([end, rows]) => {
          const s = of.get(end);
          return (
            <button key={end} aria-current={end === chosen || undefined} aria-label={say(end, rows)} title={say(end, rows)}
              onClick={() => onChoose(end)}>
              <span><b className={sides(rows).hammer || "none"}>{end}</b></span>
              {TEAMS.map((t) => (
                <span key={t} className={s?.colour === t ? "won" : ""}>
                  {s ? (s.colour === t ? s.points : 0) : ""}{guess(s) && (s!.colour === t || !s!.colour) && <i>?</i>}
                </span>
              ))}
            </button>
          );
        })}
      </div>
      <div className="total" title={read ? undefined : "Reading the scoreboard in the video. This takes a few seconds the first time."}>
        <span>Total</span>
        {TEAMS.map((t) => <span key={t}>{total(t)}</span>)}
      </div>
    </nav>
  );
}
