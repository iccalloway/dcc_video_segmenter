import { AppSettings, GameSummary } from "../api";
import { isoDate } from "../util";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "2026-12" -> first day of that month; anything else -> null. */
function parseMonth(s: string | undefined): Date | null {
  const m = s?.match(/^(\d{4})-(\d{2})$/);
  return m ? new Date(+m[1], +m[2] - 1, 1) : null;
}

const monthKey = (d: Date) => isoDate(d).slice(0, 7);
const addMonths = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth() + n, 1);

const fmtShortTime = (d: Date) =>
  d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }).replace(":00", "");

export function GamesView({
  games,
  error,
  month,
  settings,
}: {
  games: GameSummary[] | null;
  error: string;
  month?: string;
  settings: AppSettings | null;
}) {
  // Month shown: from the URL (#games/2026-12), else the latest game's, else this month.
  const latest = games?.find((g) => !isNaN(+new Date(g.draw)));
  const shown = parseMonth(month) ?? (latest ? new Date(new Date(latest.draw).setDate(1)) : addMonths(new Date(), 0));
  shown.setHours(0, 0, 0, 0);

  const byDay = new Map<string, GameSummary[]>();
  for (const g of games ?? []) {
    const d = new Date(g.draw);
    if (isNaN(+d)) continue;
    const k = isoDate(d);
    byDay.set(k, [...(byDay.get(k) ?? []), g]);
  }
  for (const list of byDay.values()) list.sort((a, b) => a.draw.localeCompare(b.draw) || a.sheet - b.sheet);

  // Weeks covering the month, Sunday first.
  const first = new Date(shown);
  first.setDate(1 - first.getDay());
  const last = addMonths(shown, 1);
  last.setDate(0);
  const days: Date[] = [];
  for (const d = new Date(first); d <= last || d.getDay() !== 0; d.setDate(d.getDate() + 1)) days.push(new Date(d));

  const inMonth = (games ?? []).filter((g) => g.draw.startsWith(monthKey(shown)));
  const undated = (games ?? []).filter((g) => isNaN(+new Date(g.draw)));
  const today = isoDate(new Date());

  return (
    <>
      <div className="bar">
        <h1>Processed games</h1>
        <div className="grow" />
        {settings?.drive_link && (
          <a className="btn" href={settings.drive_link} target="_blank" rel="noreferrer">
            All games in Google Drive ↗
          </a>
        )}
      </div>
      {error && <div className="notice error">{error}</div>}
      {games && !games.length && (
        <p className="empty">No games yet. Pick one on the <a href="#streams">Streams</a> page.</p>
      )}

      <div className="cal-head">
        <a className="btn" href={`#games/${monthKey(addMonths(shown, -1))}`} aria-label="Previous month">←</a>
        <h2>{shown.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</h2>
        <a className="btn" href={`#games/${monthKey(addMonths(shown, 1))}`} aria-label="Next month">→</a>
        <a className="btn" href={`#games/${monthKey(new Date())}`}>This month</a>
        <span className="muted small">
          {inMonth.length} game{inMonth.length === 1 ? "" : "s"}
        </span>
      </div>

      <div className="cal">
        {WEEKDAYS.map((w) => (
          <div key={w} className="cal-wd">{w}</div>
        ))}
        {days.map((d) => {
          const k = isoDate(d);
          const list = byDay.get(k) ?? [];
          const cls = ["cal-day", d.getMonth() !== shown.getMonth() && "out", k === today && "today", !list.length && "none"];
          return (
            <div key={k} className={cls.filter(Boolean).join(" ")}>
              <div className="cal-date">
                <span className="cal-wd-inline">{WEEKDAYS[d.getDay()]} </span>
                {d.getDate()}
              </div>
              {list.map((g) => (
                <a
                  key={g.id}
                  className="cal-game"
                  href={`#game/${g.id}`}
                  title={`${g.name} · Sheet ${g.sheet}\n${g.ends} ends · ${g.throws} throws${
                    g.checks ? ` · ${g.checks} to check` : ""
                  }${g.drive_link ? "\nIn Google Drive" : ""}`}
                >
                  <span className="meta">
                    <span className="t">{fmtShortTime(new Date(g.draw))}</span>
                    <span className="s">Sheet {g.sheet}</span>
                    {g.checks > 0 && <span className="warn-dot" aria-label="ends to check" />}
                  </span>
                  <span className="n">{g.name}</span>
                </a>
              ))}
            </div>
          );
        })}
      </div>
      <p className="muted small legend-note">
        <span className="warn-dot" /> has ends to check · hover a game for details
      </p>

      {undated.length > 0 && (
        <>
          <h2>Without a date</h2>
          <div className="games">
            {undated.map((g) => (
              <a key={g.id} className="gcard" href={`#game/${g.id}`}>
                <div className="title">{g.name}</div>
                <div className="when">Sheet {g.sheet}</div>
              </a>
            ))}
          </div>
        </>
      )}
    </>
  );
}
