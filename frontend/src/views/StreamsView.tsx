import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, Cancelled, GameSummary, League, Stream, StreamList } from "../api";
import { DAYS, Draw, drawsOn, gameLength, hasDraw, leaguesOn, NEAR } from "../leagues";
import { ago, fmtDay, fmtTime, hhmm, isoDate, undated, usePoll } from "../util";
import { RunForm, Pick } from "../components/RunForm";
import { useActivity } from "../components/activity";

type Day = { date: string; label: string; t0: number; t1: number; lanes: Map<number, Stream[]> };

/** A live stream has no length yet: it's only known to run until the list was read. */
const streamEnd = (s: Stream, updated: number) => s.start + (s.duration ?? Math.max(updated - s.start, 900));

const MIN_HOURS = 8;  // a day shows at least this much, so a short stream isn't stretched
const HOUR_PX = 62;   // an hour is at least this wide: days that don't fit scroll

function groupByDay(streams: Stream[], updated: number): Day[] {
  const days = new Map<string, Day>();
  for (const s of streams) {
    const d = new Date(s.start * 1000);
    const key = isoDate(d);
    let day = days.get(key);
    if (!day) {
      day = { date: key, label: fmtDay(d), t0: Infinity, t1: -Infinity, lanes: new Map() };
      days.set(key, day);
    }
    day.t0 = Math.min(day.t0, s.start);
    day.t1 = Math.max(day.t1, streamEnd(s, updated));
    if (!day.lanes.has(s.sheet)) day.lanes.set(s.sheet, []);
    day.lanes.get(s.sheet)!.push(s);
  }
  // round the axis out to whole hours, and a short one to MIN_HOURS with the streams in the middle
  for (const day of days.values()) {
    day.t0 = Math.floor(day.t0 / 3600) * 3600;
    day.t1 = Math.ceil(day.t1 / 3600) * 3600;
    const more = MIN_HOURS - (day.t1 - day.t0) / 3600;
    if (more > 0) {
      const midnight = new Date(`${day.date}T00:00`).getTime() / 1000;
      day.t0 = Math.max(midnight, day.t0 - Math.floor(more / 2) * 3600);
      day.t1 = day.t0 + MIN_HOURS * 3600;
    }
  }
  return [...days.values()].sort((a, b) => b.date.localeCompare(a.date));
}

let last: StreamList | null = null; // shown at once when coming back to this page

export function StreamsView({ games }: { games: GameSummary[] }) {
  const streams = usePoll(() => api.streams().then((s) => (last = s)), 4000);
  const data = streams.data ?? last;
  const activity = useActivity();
  const leagues = usePoll(api.leagues, 0);
  const [pick, setPick] = useState<Pick | null>(null);
  const stored = usePoll(api.cancelledLeagues, 0);
  const [changed, setChanged] = useState<Cancelled | null>(null);
  const cancelled = changed ?? stored.data ?? {};
  const [refreshErr, setRefreshErr] = useState("");

  const side = useRef<HTMLElement>(null);
  const choose = (p: Pick) => {
    setPick(p);
    // in a narrow window the form is below the streams: go to it
    if (side.current && getComputedStyle(side.current).position === "static") side.current.scrollIntoView({ behavior: "smooth" });
  };

  const list = data?.streams ?? [];
  const updated = data?.updated ?? 0;
  const days = useMemo(() => groupByDay(list, updated), [list, updated]);
  const sheets = useMemo(() => {
    const s = new Set<number>([1, 2, 3, 4, 5]);
    list.forEach((x) => s.add(x.sheet));
    return [...s].sort((a, b) => a - b);
  }, [list]);

  const refresh = async () => {
    try {
      await api.refreshStreams();
      setRefreshErr("");
      streams.reload();
    } catch (e) {
      setRefreshErr((e as Error).message);
    }
  };

  const cancel = async (date: string, names: string[], off: boolean) => {
    setChanged(await api.cancelLeagues(date, names, off));
    // the form isn't for that league any more
    setPick((p) => (off && p?.league && p.date === date && names.includes(p.league.name) ? { ...p, league: undefined, minutes: undefined } : p));
  };

  const status = !data ? (streams.error ? "" : "Loading…") : data.refreshing
    ? "Checking the club's channel…"
    : `Updated ${ago(updated)}`;

  return (
    <div className="stream-page">
      <aside className="side" ref={side} aria-label="Process a Game">
        <RunForm pick={pick} sheets={sheets} onSubmitted={() => { activity.setOpen("streams"); activity.reload(); }} />
      </aside>
      <div className="stage">
        <div className="bar">
          <h1>Available streams</h1>
          <span className="muted">{status}</span>
          <button className="btn" onClick={refresh} disabled={data?.refreshing}>
            Refresh
          </button>
          <span className="grow" />
          <a className="btn" href="#leagues">League Settings</a>
        </div>
        <p className="muted small">
          Each sheet streams a whole session as one video. Click your league's draw to fill in the form, or
          anywhere else on a bar at roughly the time your game started.
        </p>
        <div className="legend">
          <span><i className="replay-key" />Replay available</span>
          <span><i className="draw-key" />League draw</span>
          <span><i className="live-key" />Still live</span>
          <span><i className="mosaic-key" />All sheets in one video (can't be analyzed)</span>
          <span><i className="game-key" />Already processed</span>
        </div>
        {(streams.error || data?.error || refreshErr || leagues.error || stored.error) && (
          <div className="notice error">{streams.error || data?.error || refreshErr || leagues.error || stored.error}</div>
        )}
        {!list.length && data?.refreshing && (
          <p className="empty">Listing streams; this takes a few minutes the first time.</p>
        )}
        {days.map((d) => (
          <DayTimeline key={d.date} day={d} updated={updated} games={games} leagues={leagues.data ?? []}
            cancelled={cancelled[d.date] ?? []} onCancel={(names, off) => cancel(d.date, names, off)} pick={pick} onPick={choose} />
        ))}
      </div>
    </div>
  );
}

/** Who played and when, on a block of a stream's bar. The weekday is left out where there's little room. */
function Label({ name, at }: { name: string; at: number }) {
  const weekday = DAYS.find((w) => name.startsWith(`${w} `)) ?? "";
  return <>
    <span className="who">{weekday && <span className="day-word">{weekday} </span>}{name.slice(weekday.length).trim()}</span>
    <span className="at">{fmtTime(new Date(at * 1000)).replace(/\s*[AP]M$/i, "")}</span>
  </>;
}

/** Which of a day's streamed leagues play. Cancelled ones aren't marked on its streams. */
function DayLeagues({ label, leagues, cancelled, onCancel }: {
  label: string; leagues: League[]; cancelled: string[]; onCancel: (names: string[], off: boolean) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const names = leagues.map((l) => l.name);
  const off = names.filter((n) => cancelled.includes(n)), none = off.length === names.length;

  const save = async (which: string[], cancel: boolean) => {
    setBusy(true);
    setError("");
    try {
      await onCancel(which, cancel);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="day-head">
      <h3>{label}</h3>
      {names.length > 0 && <>
        {off.length > 0 && <span className="muted small">{none ? "No leagues this day" : `Cancelled: ${off.join(", ")}`}</span>}
        <button className="link" aria-expanded={open} aria-label={`Leagues on ${label}`} onClick={() => setOpen(!open)}>{open ? "Done" : "Leagues This Day"}</button>
        {open && (
          <div className="day-leagues small" role="group" aria-label={`Leagues playing on ${label}`}>
            <span className="muted">Playing:</span>
            {names.map((n) => (
              <label key={n}><input type="checkbox" checked={!off.includes(n)} disabled={busy} onChange={(e) => save([n], !e.target.checked)} /> {n}</label>
            ))}
            {names.length > 1 && <button className="btn" disabled={busy} onClick={() => save(names, !none)}>{none ? "All Playing" : "Cancel All"}</button>}
          </div>
        )}
        {error && <div className="err-text small" role="alert">{error}</div>}
      </>}
    </div>
  );
}

function DayTimeline({
  day, updated, games, leagues, cancelled, onCancel, pick, onPick,
}: { day: Day; updated: number; games: GameSummary[]; leagues: League[]; cancelled: string[]; onCancel: (names: string[], off: boolean) => Promise<void>; pick: Pick | null; onPick: (p: Pick) => void }) {
  const span = day.t1 - day.t0;
  const pct = (t: number) => `${((t - day.t0) / span) * 100}%`;
  const hours: number[] = [];
  for (let t = day.t0; t <= day.t1; t += 3600) hours.push(t);

  const clickBar = (e: React.MouseEvent<HTMLDivElement>, s: Stream) => {
    const box = e.currentTarget.parentElement!.getBoundingClientRect();
    const t = day.t0 + ((e.clientX - box.left) / box.width) * span;
    const snapped = Math.round(t / 900) * 900; // nearest 15 min
    const d = new Date(snapped * 1000);
    onPick({ date: isoDate(d), time: hhmm(d), sheet: s.sheet, at: snapped });
  };

  // leagues to choose from: those with a draw on the day's streams, and any that's cancelled
  const streamed = drawsOn(leagues, day.date).filter((d) => [...day.lanes.values()].some((ss) => ss.some((s) => hasDraw(s, d))));
  const listed = leaguesOn(leagues, day.date).filter((l) => cancelled.includes(l.name) || streamed.some((d) => d.league === l));

  const sheetGames = (sheet: number) =>
    games.filter((g) => g.sheet === sheet && g.draw.startsWith(day.date));

  // league draws with a replay on this sheet that aren't processed yet
  const draws = drawsOn(leagues.filter((l) => !cancelled.includes(l.name)), day.date);
  const open = (sheet: number, ss: Stream[]) => draws.filter((d) => ss.some((s) => hasDraw(s, d))
    && !sheetGames(sheet).some((g) => Math.abs(new Date(g.draw).getTime() / 1000 - d.start) <= NEAR));
  // a day that scrolls opens at its first draw or game, or else where its streams start
  const played = [...streamed.map((d) => d.start), ...games.filter((g) => g.draw.startsWith(day.date)).map((g) => new Date(g.draw).getTime() / 1000)];
  const first = Math.min(...(played.length ? played : [...day.lanes.values()].flat().map((s) => s.start)));
  const scroller = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const box = scroller.current, track = box?.querySelector<HTMLElement>(".axis");
    if (box && track) box.scrollLeft = ((first - 1200 - day.t0) / span) * track.offsetWidth;
  }, [first, day.t0]); // eslint-disable-line react-hooks/exhaustive-deps

  const pickDraw = (sheet: number, d: Draw) =>
    onPick({ date: day.date, time: d.time, sheet, at: d.start, league: d.league, minutes: d.minutes });

  return (
    <div className="day">
      <DayLeagues label={day.label} leagues={listed} cancelled={cancelled} onCancel={onCancel} />
      <div className="day-scroll" ref={scroller}><div style={{ minWidth: 80 + (span / 3600) * HOUR_PX }}>
      <div className="lane hours">
        <div className="label" />
        <div className="axis">
          {hours.map((t) => <span key={t} style={{ left: pct(t) }}>{fmtTime(new Date(t * 1000)).replace(":00", "")}</span>)}
        </div>
      </div>
      {[...day.lanes.entries()].sort((a, b) => a[0] - b[0]).map(([sheet, ss]) => (
        <div className="lane" key={sheet}>
          <div className="label">Sheet {sheet}</div>
          <div className="track" style={{ ["--hour" as string]: `${(3600 / span) * 100}%` }}>
            {ss.map((s) => {
              const live = s.status === "is_live";
              const mosaic = s.layout === "all";
              const usable = !live && !mosaic;
              const title = mosaic
                ? "This stream shows all sheets at once; it can't be analysed."
                : live
                  ? "Live when last checked: wait for the replay."
                  : `${fmtTime(new Date(s.start * 1000))}–${fmtTime(new Date(streamEnd(s, updated) * 1000))}. Click at your game's start.`;
              return (
                <div
                  key={s.id}
                  className={`stream${live ? " live" : ""}${mosaic ? " mosaic" : ""}`}
                  style={{ left: pct(s.start), width: `calc(${pct(streamEnd(s, updated))} - ${pct(s.start)})` }}
                  title={title}
                  onClick={usable ? (e) => clickBar(e, s) : undefined}
                />
              );
            })}
            {open(sheet, ss).map((d) => {
              const on = pick?.sheet === sheet && pick.at === d.start && pick.league?.name === d.league.name;
              const time = fmtTime(new Date(d.start * 1000));
              const end = Math.min(d.end, day.t1);
              return (
                <button
                  key={`${d.league.name} ${d.time}`}
                  className={`draw${on ? " on" : ""}`}
                  style={{ left: pct(d.start), width: `calc(${pct(end)} - ${pct(d.start)} - 2px)` }}
                  title={`${d.league.name}, ${time} draw. Click to fill in the form.`}
                  aria-label={`${d.league.name}, ${day.label} ${time}, sheet ${sheet}`}
                  aria-pressed={on}
                  onClick={() => pickDraw(sheet, d)}
                >
                  <Label name={d.league.name} at={d.start} />
                </button>
              );
            })}
            {sheetGames(sheet).map((g) => {
              const t = new Date(g.draw).getTime() / 1000;
              // as long as its league's draw, else the usual time or until the next draw
              const from = (d: Draw) => Math.abs(d.start - t);
              const own = draws.filter((d) => from(d) <= NEAR).sort((a, b) => from(a) - from(b))[0];
              const next = draws.find((d) => d.start > t + NEAR)?.start ?? Infinity;
              const end = Math.min(own?.end ?? Math.min(t + gameLength(g.stones_per_end) * 60, next), day.t1);
              return (
                <a
                  key={g.id}
                  href={`#game/${g.id}`}
                  className="game-mark"
                  style={{ left: pct(t), width: `calc(${pct(end)} - ${pct(t)})` }}
                  title={`Processed: ${g.name}. Click to open.`}
                >
                  <Label name={undated(g)} at={t} />
                </a>
              );
            })}
            {pick && !pick.league && pick.sheet === sheet && pick.date === day.date && (
              <div className="pick" style={{ left: pct(pick.at) }} />
            )}
          </div>
        </div>
      ))}
      </div></div>
    </div>
  );
}


