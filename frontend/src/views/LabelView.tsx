import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, Game, LabelRow, media } from "../api";
import { byTime, endProblems, fmtT, needsLook, parseT, renumber, renumberFrom, Row, sectionEnds, suggest } from "../labels";
import { fmtDraw } from "../util";
import { useRenew } from "../renew";

type Filter = "look" | "unchecked" | "all";
const LEAD_IN = 5; // seconds shown before the delivery
const UNDO_MAX = 100;

const strip = ({ key: _, ...r }: Row): LabelRow => r;
const incomplete = (r: Row) => r.kind === "throw" && (r.end == null || r.stone == null || !r.colour);

/** The key that does what the control it's on does. */
const Key = ({ children }: { children: string }) => <kbd aria-hidden="true">{children}</kbd>;

/** Rows with undo, saved to the server shortly after every change. */
function useLabels(id: string) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [error, setError] = useState("");
  const [undoCount, setUndoCount] = useState(0);
  const current = useRef<Row[]>([]);
  const history = useRef<Row[][]>([]);
  const version = useRef("");
  const nextKey = useRef(1);
  const dirty = useRef(false);
  const busy = useRef(false);
  const timer = useRef(0);

  useEffect(() => {
    let live = true;
    api.labels(id).then(
      (d) => {
        if (!live) return;
        version.current = d.version;
        current.current = d.rows.map((r) => ({ ...r, key: nextKey.current++ }));
        setRows(current.current);
      },
      (e: Error) => live && setError(e.message),
    );
    return () => { live = false; };
  }, [id]);

  const flush = useCallback(async () => {
    window.clearTimeout(timer.current);
    if (busy.current) return; // the running save picks up later changes
    busy.current = true;
    try {
      while (dirty.current) {
        dirty.current = false;
        setStatus("saving");
        version.current = (await api.saveLabels(id, version.current, current.current.map(strip))).version;
      }
      setStatus((s) => (s === "saving" ? "saved" : s));
      setError("");
    } catch (e) {
      dirty.current = true;
      setStatus("error");
      setError((e as Error).message);
    } finally {
      busy.current = false;
    }
  }, [id]);

  const put = (next: Row[]) => {
    current.current = next;
    setRows(next);
    dirty.current = true;
    setStatus("saving");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(flush, 500);
  };
  const update = (f: (rows: Row[]) => Row[]) => {
    const next = f(current.current);
    if (next === current.current) return;
    history.current = [...history.current.slice(-UNDO_MAX + 1), current.current];
    setUndoCount(history.current.length);
    put(next);
  };
  const undo = () => {
    const prev = history.current.pop();
    setUndoCount(history.current.length);
    if (prev) put(prev);
  };

  // leaving the page: save now, or warn if the browser is closing
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty.current || busy.current) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      flush();
    };
  }, [flush]);

  return { rows, status, error, update, undo, undoCount, flush, newKey: () => nextKey.current++ };
}

export function LabelView({ id }: { id: string }) {
  const [game, setGame] = useState<Game | null>(null);
  const [gameError, setGameError] = useState("");
  const { rows, status, error, update, undo, undoCount, flush, newKey } = useLabels(id);
  const [selected, setSelected] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [speed, setSpeed] = useState(1);
  const video = useRef<HTMLVideoElement>(null);

  const renew = useRenew((v, t, paused) => v.addEventListener("loadedmetadata", () => {
    v.currentTime = t;
    v.playbackRate = speed;            // loading it again resets this
    if (!paused) v.play().catch(() => {});
  }, { once: true }));

  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.game(id).then(setGame, (e: Error) => setGameError(e.message));
  }, [id]);

  const sorted = useMemo(() => byTime(rows ?? []), [rows]);
  const counts = {
    look: sorted.filter(needsLook).length,
    unchecked: sorted.filter((r) => !r.checked).length,
    all: sorted.length,
  };
  const shown = (r: Row) => filter === "all" || (filter === "look" ? needsLook(r) : !r.checked);
  const visible = sorted.filter((r) => shown(r) || r.key === selected);
  const row = sorted.find((r) => r.key === selected) ?? null;
  const size = game?.stones_per_end ?? (Math.max(0, ...sorted.map((r) => r.stone ?? 0)) > 10 ? 16 : 10);

  const seek = (t: number, play = true) => {
    const v = video.current;
    if (!v) return;
    const go = () => {
      v.currentTime = Math.max(0, t);
      if (play) v.play().catch(() => {});
    };
    if (v.readyState >= 1) go();
    else v.addEventListener("loadedmetadata", go, { once: true });
  };
  const select = (r: Row | null) => {
    setSelected(r?.key ?? null);
    if (r) seek(r.time_s - LEAD_IN);
  };
  useEffect(() => {
    // scroll the list only, so the page (and the video) stays put
    const box = list.current;
    const el = box?.querySelector(".lrow.playing");
    if (!box || !el) return;
    const b = box.getBoundingClientRect();
    const e = el.getBoundingClientRect();
    const head = 60; // the sticky end header
    if (e.top < b.top + head) box.scrollTop -= b.top + head - e.top;
    else if (e.bottom > b.bottom) box.scrollTop += e.bottom - b.bottom;
  }, [selected]);
  useEffect(() => {
    if (video.current) video.current.playbackRate = speed;
  }, [speed, game]);

  const playPause = () => {
    const v = video.current;
    if (v) v.paused ? v.play().catch(() => {}) : v.pause();
  };
  const nudge = (d: number) => video.current && seek(video.current.currentTime + d, false);

  const throwFields = (): Partial<Row> => {
    const { end, stone, colour } = suggest(sorted, row!.time_s, size);
    return { kind: "throw", end, stone, colour };
  };
  const edit = (change: Partial<Row>) => {
    if (!row) return;
    // changing what a row says means it needs confirming again
    const recheck = "note" in change || "checked" in change ? {} : { checked: false };
    // giving a "not a throw" row an end, stone or colour makes it a throw
    const asThrow = row.kind === "practice" && (change.end || change.stone || change.colour) ? throwFields() : {};
    update((rs) => rs.map((r) => (r.key === row.key ? { ...r, ...recheck, ...asThrow, ...change } : r)));
  };
  const setKind = (kind: Row["kind"]) => {
    if (!row || row.kind === kind) return;
    edit(kind === "throw"
      ? throwFields()
      : { kind, end: null, stone: null, colour: null });
  };
  const step = (d: number) => {
    if (!visible.length) return;
    const i = visible.findIndex((r) => r.key === selected);
    select(visible[i < 0 ? 0 : Math.min(visible.length - 1, Math.max(0, i + d))]);
  };
  const confirm = () => {
    if (!row || incomplete(row)) return;
    edit({ checked: true });
    const i = visible.findIndex((r) => r.key === row.key);
    const next = [...visible.slice(i + 1), ...visible.slice(0, i)].find((r) => !r.checked);
    if (next) select(next);
  };
  const add = () => {
    const t = Math.round((video.current?.currentTime ?? 0) * 10) / 10;
    const key = newKey();
    update((rs) => [...rs, { key, time_s: t, kind: "throw", ...suggest(sorted, t, size), checked: false,
      note: "added by hand" }]);
    setSelected(key);
  };
  const remove = () => {
    if (!row) return;
    const i = visible.findIndex((r) => r.key === row.key);
    const next = visible[i + 1] ?? visible[i - 1] ?? null;
    update((rs) => rs.filter((r) => r.key !== row.key));
    select(next);
  };

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (["Enter", " "].includes(e.key) && ["BUTTON", "A"].includes(el.tagName)) return;
      const keys: Record<string, () => void> = {
        ArrowRight: () => (e.shiftKey ? nudge(2) : step(1)),
        ArrowLeft: () => (e.shiftKey ? nudge(-2) : step(-1)),
        Enter: confirm,
        " ": playPause,
        a: () => row && seek(row.time_s - LEAD_IN),
        y: () => row && edit({ colour: "yellow" }),
        r: () => row && edit({ colour: "red" }),
        x: () => row && setKind(row.kind === "throw" ? "practice" : "throw"),
        e: () => row && update((rs) => renumberFrom(rs, row)),
        n: add,
        z: undo,
      };
      const f = keys[e.key];
      if (!f) return;
      e.preventDefault();
      e.stopPropagation(); // the focused video would also act on arrows and space
      f();
    };
    window.addEventListener("keydown", on, true);
    return () => window.removeEventListener("keydown", on, true);
  });

  if (gameError || (error && !rows)) return <div className="notice error">{gameError || error}</div>;
  if (!game || !rows) return <p className="empty">Loading…</p>;

  // list sections, in time order: one per run of rows that belong to the same end
  const endOf = sectionEnds(sorted);
  const sections: { end: number | null; rows: Row[] }[] = [];
  visible.forEach((r) => {
    const end = endOf.get(r.key) ?? null;
    const last = sections[sections.length - 1];
    if (last && last.end === end) last.rows.push(r);
    else sections.push({ end, rows: [r] });
  });
  const inEnd = (end: number) => sorted.filter((r) => r.kind === "throw" && r.end === end);

  return (
    // a click leaves the keys working: a button that kept the focus would take Enter and Space for itself
    <div className="label-page" onClick={(e) => { if (e.detail) document.activeElement?.closest<HTMLElement>("button")?.blur(); }}>
      <aside className="side" aria-label="Throws">
        <div className="bar tight"><div className="seg" role="radiogroup" aria-label="Show">
          {([["look", "Doubtful"], ["unchecked", "Unchecked"], ["all", "All"]] as const).map(([f, name]) => (
            <label key={f}>
              <input type="radio" checked={filter === f} onChange={() => setFilter(f)} /> {name} {counts[f]}
            </label>
          ))}
        </div></div>
        <div className="throws" ref={list}>
          {!visible.length && <p className="empty pad">Nothing left here.</p>}
          {sections.map((s, i) => {
            const all = s.end == null ? [] : inEnd(s.end);
            const problems = s.end == null ? [] : endProblems(all, size);
            return (
              <div key={i}>
                <div className="end-head wrap">
                  <b>{s.end != null ? `End ${s.end}` : s.rows.some((r) => r.kind === "throw") ? "No end set" : "Between or outside ends"}</b>
                  {s.end != null && (
                    <>
                      <span className="muted">{all.filter((r) => r.checked).length} of {all.length} checked</span>
                      <span className="grow" />
                      <span className="muted" title="Number this end's throws 1, 2, 3… in time order, alternating colours">Renumber</span>
                      {(["yellow", "red"] as const).map((c) => (
                        <button key={c} className={`swatch ${c}`} aria-label={`Renumber End ${s.end}, ${c} first`}
                          title={`Renumber End ${s.end} from stone 1, ${c} first`}
                          onClick={() => update((rs) => renumber(rs, s.end!, c))} />
                      ))}
                      <button className="link" disabled={all.every((r) => r.checked) || all.some(incomplete)}
                        title={`Mark all ${all.length} throws of End ${s.end} as checked`}
                        onClick={() => update((rs) => rs.map((r) =>
                          r.kind === "throw" && r.end === s.end ? { ...r, checked: true } : r))}>
                        Check all
                      </button>
                    </>
                  )}
                  {problems.length > 0 && <span className="note full">⚠ {problems.join("; ")}</span>}
                </div>
                {s.rows.map((r) => (
                  <div key={r.key} className={`throw lrow${r.key === selected ? " playing" : ""}`} onClick={() => select(r)}>
                    <span className="ok">{r.checked ? "✓" : ""}</span>
                    <span>{r.kind === "throw" ? `S${r.stone ?? "?"}` : "–"}</span>
                    <span className={`swatch ${r.colour ?? "none"}`} title={r.colour ?? (r.kind === "throw" ? "colour not set" : "not a throw")} />
                    <span className="t">{fmtT(r.time_s)}</span>
                    <span className={needsLook(r) ? "why warn" : "why"} title={r.note}>
                      {r.kind === "practice" ? "Not a throw" : ""}
                      {needsLook(r) && `${r.kind === "practice" ? ": " : ""}${r.note.replace(/^suspect: /, "")}`}
                    </span>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      </aside>
      <div className="stage">
      <div className="bar">
        <a href="#games" className="back">← Games</a>
        <h1>{game.name}</h1>
        <span className="muted">Manual corrections · {fmtDraw(game.draw)} · Sheet {game.sheet}</span>
        <span className="grow" />
        <span className="muted small saving" role="status">{status === "saving" ? "Saving…" : status === "saved" ? "Saved" : ""}</span>
        <a className="small" href={`#game/${game.id}`}>See the clips</a>
        <button className="btn" onClick={undo} disabled={!undoCount} title="Undo (Z)">Undo<Key>Z</Key></button>
      </div>
      {status === "error" && (
        <div className="notice error">
          Not saved: {error}{" "}
          <button className="btn" onClick={flush}>Try again</button>{" "}
          <button className="btn" onClick={() => window.location.reload()}>Reload</button>
        </div>
      )}
          {game.has_game_video ? (
            <div className="player"><video ref={video} src={media.gameVideo(id)} controls playsInline preload="metadata"
              onTimeUpdate={renew.follow} onSeeking={renew.follow} onError={renew.onError} /></div>
          ) : (
            <div className="notice error">The full game video isn't in this game's folder, so there's nothing to watch.</div>
          )}
          <div className="player-bar">
            <button className="btn" onClick={() => step(-1)} title="Previous row (←)" aria-label="Previous row">←</button>
            <button className="btn" onClick={() => step(1)} title="Next row (→)" aria-label="Next row">→</button>
            <button className="btn" onClick={playPause} disabled={!game.has_game_video} title="Play or pause (Space)">Play / pause<Key>Space</Key></button>
            <button className="btn" onClick={() => row && seek(row.time_s - LEAD_IN)} disabled={!row} title="Watch again (A)">Watch again<Key>A</Key></button>
            <button className="btn" onClick={() => nudge(-2)} title="Back 2 s (Shift ←)">−2 s<Key>⇧←</Key></button>
            <button className="btn" onClick={() => nudge(2)} title="Forward 2 s (Shift →)">+2 s<Key>⇧→</Key></button>
            <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Speed">
              {[0.5, 1, 1.5, 2, 4].map((s) => <option key={s} value={s}>{s}×</option>)}
            </select>
            <span className="grow" />
            <button className="btn" onClick={add} title="Add a throw at the video's current time (N)">Add missed throw<Key>N</Key></button>
          </div>
          {row ? (
            <RowEditor key={row.key} row={row} size={size} edit={edit} setKind={setKind} confirm={confirm} remove={remove}
              numberRest={() => update((rs) => renumberFrom(rs, row))}
              restDone={renumberFrom(sorted, row).every((r, i) => r === sorted[i])}
              now={() => video.current?.currentTime ?? row.time_s} />
          ) : (
            <div className="card muted">Select a row to watch and correct it.</div>
          )}
      </div>
    </div>
  );
}

function RowEditor({ row, size, edit, setKind, confirm, remove, now, numberRest, restDone }: {
  row: Row;
  size: number;
  edit: (change: Partial<Row>) => void;
  setKind: (kind: Row["kind"]) => void;
  confirm: () => void;
  remove: () => void;
  now: () => number;
  numberRest: () => void;
  restDone: boolean; // the throws after this one already follow on from it
}) {
  const [time, setTime] = useState(fmtT(row.time_s));
  const [note, setNote] = useState(row.note);
  useEffect(() => setTime(fmtT(row.time_s)), [row.time_s]);
  useEffect(() => setNote(row.note), [row.note]);
  const commitTime = () => {
    const t = parseT(time);
    if (t == null) setTime(fmtT(row.time_s));
    else if (Math.abs(t - row.time_s) >= 0.05) edit({ time_s: Math.round(t * 10) / 10 });
  };
  const blurOnEnter = (e: React.KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && e.currentTarget.blur();
  const num = (v: string) => (v ? +v : null);

  return (
    <div className="card editor">
      <div className="fields">
        <div className="seg" role="radiogroup" aria-label="What is it" title="Switch between them (X)">
          <label><input type="radio" checked={row.kind === "throw"} onChange={() => setKind("throw")} /> Throw</label>
          <label><input type="radio" checked={row.kind === "practice"} onChange={() => setKind("practice")} /> Not a throw</label>
          <Key>X</Key>
        </div>
        <label>End
          <select value={row.end ?? ""} onChange={(e) => edit({ end: num(e.target.value) })}>
            <option value="">–</option>
            {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
          </select>
        </label>
        <label>Stone
          <select value={row.stone ?? ""} onChange={(e) => edit({ stone: num(e.target.value) })}>
            <option value="">–</option>
            {Array.from({ length: size }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
          </select>
        </label>
        <div className="seg" role="radiogroup" aria-label="Colour">
          {(["yellow", "red"] as const).map((c) => (
            <label key={c} title={c === "yellow" ? "Yellow (Y)" : "Red (R)"}>
              <input type="radio" checked={row.colour === c} onChange={() => edit({ colour: c })} />
              <span className={`swatch inline first ${c}`} />{c === "yellow" ? "Yellow" : "Red"}<Key>{c === "yellow" ? "Y" : "R"}</Key>
            </label>
          ))}
        </div>
      </div>
      <div className="fields">
        <label>Toward
          <select value={row.direction} onChange={(e) => edit({ direction: e.target.value as Row["direction"] })}>
            <option value="to_scoreboard_end">Scoreboard End</option>
            <option value="to_window_end">Window End</option>
          </select>
        </label>
        <label>Time
          <input className="time" value={time} onChange={(e) => setTime(e.target.value)} onBlur={commitTime} onKeyDown={blurOnEnter} />
        </label>
        <button className="link small" onClick={() => edit({ time_s: Math.round(now() * 10) / 10 })}
          title="Set the delivery time to the video's current time">Use video time</button>
        <label className="noteline">Note
          <input value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} onKeyDown={blurOnEnter}
            onBlur={() => note !== row.note && edit({ note })} />
        </label>
      </div>
      <div className="bar tight actions">
        <button className="btn primary" onClick={confirm} disabled={incomplete(row)}
          title={incomplete(row) ? "Set the end, stone and colour first" : "Mark checked and go to the next (Enter)"}>
          Correct, next<Key>Enter</Key>
        </button>
        {row.checked && <span className="ok">✓ Checked</span>}
        {incomplete(row) && <span className="warn-text small">Set the end, stone and colour first</span>}
        <span className="grow" />
        <button className="btn" onClick={numberRest} disabled={row.kind !== "throw" || incomplete(row) || restDone}
          title="Number the throws after this one in the end: next stone, other colour, and so on (E)">
          Number the rest of the end<Key>E</Key>
        </button>
        <button className="btn danger" onClick={remove}>Delete row</button>
      </div>
    </div>
  );
}
