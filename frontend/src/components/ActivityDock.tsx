import { ReactNode, useEffect, useState } from "react";
import { api, Batch, Download, Job, Stage, Task } from "../api";
import { ago, fmtDraw } from "../util";
import { isActive, Kind, useActivity } from "./activity";
import { AnalyzeIcon } from "./AnalyzeIcon";
import { DownloadIcon } from "./DownloadIcon";

const SEEN = "activity-seen", CLEARED = "activity-cleared";
const TABS: [Kind, string][] = [["streams", "Streams"], ["analyses", "Throw Analyses"], ["downloads", "Downloads"]];

function StreamIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" aria-hidden="true">
      <rect x="1.5" y="3.5" width="9" height="9" rx="1.5" /><path d="M10.5 7l4-2.2v6.4l-4-2.2" />
    </svg>
  );
}
const ICON: Record<Kind, ReactNode> = { streams: <StreamIcon />, analyses: <AnalyzeIcon />, downloads: <DownloadIcon /> };

const sum = <T,>(xs: T[], of: (x: T) => number) => xs.reduce((n, x) => n + of(x), 0);
const throwOf = (clip: string) => clip.replace(/^E0*(\d+)_S0*(\d+).*$/, "End $1, S$2");
const megabytes = (b: number) => b < 1e9 ? `${Math.round(b / 1e6)} MB` : `${(b / 1e9).toFixed(1)} GB`;

/** Which throws of the game it's about. */
const which = (label: string) => label === "game" ? "Game Throws" : label === "flagged" ? "Flagged Analyses" : label.startsWith("throw ") ? throwOf(label.slice(6))
  : label.startsWith("end ") ? `End ${label.slice(4)} Throws` : label || "Selected Throws";

/** How far the active ones are, short enough for the shrunk dock. */
const progress: { [K in Kind]: (tasks: Task[]) => string } = {
  streams: (ts) => ts.length > 1 ? `1 of ${ts.length}` : "1",
  analyses: (ts) => `${sum(ts as Batch[], (b) => b.done)} of ${sum(ts as Batch[], (b) => b.total)}`,
  downloads: (ts) => `${sum(ts as Download[], (d) => d.done)} of ${sum(ts as Download[], (d) => d.total)}`,
};

/** Of processing a stream: its short name, and what's being done. */
const STAGE: Record<Stage, [string, string]> = {
  replay: ["Replay", "Finding the replay"],
  download: ["Download", "Downloading the video"],
  throws: ["Throws", "Finding the throws"],
  clips: ["Clips", "Cutting the clips"],
  store: ["Store", "Storing the video"],
};
/** How many stages are behind it. */
const passed = (j: Job) => (j.stage ? Math.max(0, j.stages.indexOf(j.stage)) : 0);

/** The same as a fraction, for its bar. */
const fraction: { [K in Kind]: (tasks: Task[]) => number | null } = {
  streams: (ts) => sum(ts as Job[], (j) => j.status === "running" && j.stages?.length ? (passed(j) + j.part) / j.stages.length : 0) / Math.max(1, ts.length),
  analyses: (ts) => sum(ts as Batch[], (b) => b.done) / Math.max(1, sum(ts as Batch[], (b) => b.total)),
  downloads: (ts) => sum(ts as Download[], (d) => d.sent) / Math.max(1, sum(ts as Download[], (d) => d.size)),
};

function Bar({ part }: { part: number }) {
  return <span className="dock-part"><i style={{ width: `${100 * part}%` }} /></span>;
}

/** A bar with a piece for each stage of processing a stream. */
function Stages({ job }: { job: Job }) {
  const at = passed(job), percent = Math.floor(100 * job.part);
  return (
    <div className="dock-stages" role="progressbar" aria-label="Progress" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={Math.round(100 * (at + job.part) / job.stages.length)}
      aria-valuetext={`Step ${at + 1} of ${job.stages.length}: ${job.stage ? STAGE[job.stage][1] : "Starting"}${percent ? `, ${percent}%` : ""}`}>
      {job.stages.map((s, i) => (
        <span key={s} className={i < at ? "done" : i === at ? "now" : ""}>
          <Bar part={i < at ? 1 : i === at ? job.part : 0} />
          {STAGE[s][0]}{i === at && percent > 0 && ` ${percent}%`}
        </span>
      ))}
    </div>
  );
}

/** Per tab, up to when what ended has been looked at, or cleared. Only this browser's: the list is everyone's. */
type Upto = Partial<Record<Kind, number>>;
function read(key: string): Upto {
  try { return JSON.parse(localStorage.getItem(key) ?? "{}"); } catch { return {}; }
}
function write(key: string, upto: Upto) {
  try { localStorage.setItem(key, JSON.stringify(upto)); } catch { /* it's shown again next time */ }
}

/** Everything the server is doing, in the corner of every page: shrunk to its progress, or open at one of its tabs. */
export function ActivityDock() {
  const activity = useActivity();
  const { open, setOpen } = activity;
  const [last, setLast] = useState<Kind>("streams");
  const [seen, setSeen] = useState(() => read(SEEN));
  const [cleared, setCleared] = useState(() => read(CLEARED));
  const listed = (k: Kind) => (activity[k] as Task[]).filter((t) => isActive(t) || t.finished > (cleared[k] ?? 0));

  const latest = open ? Math.max(0, ...activity[open].map((t) => t.finished)) : 0;
  useEffect(() => {
    if (!open) return;
    setLast(open);
    if (latest <= (seen[open] ?? 0)) return;
    const now = { ...seen, [open]: latest };
    setSeen(now);
    write(SEEN, now);
  }, [open, latest]);

  const clear = (k: Kind) => {
    const now = { ...cleared, [k]: Math.max(cleared[k] ?? 0, ...activity[k].map((t) => t.finished)) };
    setCleared(now);
    write(CLEARED, now);
  };

  const active = (k: Kind) => (activity[k] as Task[]).filter(isActive);
  const failed = (k: Kind) => activity[k].some((t) => t.status === "failed" && t.finished > (seen[k] ?? 0));
  const idle = !TABS.some(([k]) => active(k).length || failed(k));
  const toggle = () => setOpen(open ? null : TABS.map(([k]) => k).find((k) => active(k).length || failed(k)) ?? last);

  return (
    <section className={`dock${open ? " open" : ""}`} aria-label="Activity">
      {open && <div className="dock-list"><List kind={open} tasks={listed(open)} onClear={() => clear(open)} /></div>}
      <div className="dock-bar">
        {!open && idle ? <button className="dock-tab" onClick={toggle}>Activity</button> : TABS.map(([k, name]) => {
          const n = active(k).length, part = open || !n ? null : fraction[k](active(k));
          return (
            <button key={k} className="dock-tab" aria-expanded={open === k} onClick={() => setOpen(open === k ? null : k)}
              title={open ? undefined : `${name}: ${n ? progress[k](active(k)) : "nothing running"}`} aria-label={open ? undefined : name}>
              {ICON[k]} <span>{open ? name : n ? progress[k](active(k)) : ""}{open && n > 0 && ` ${n}`}</span>
              {part !== null && <Bar part={part} />}
              {failed(k) && <i className="dock-failed" role="img" aria-label="Something failed" />}
            </button>
          );
        })}
        <button className="dock-toggle" onClick={toggle} aria-label={open ? "Shrink activity" : "Open activity"}>
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d={open ? "M2.5 4.5L6 8l3.5-3.5" : "M2.5 7.5L6 4l3.5 3.5"} />
          </svg>
        </button>
      </div>
    </section>
  );
}

const EMPTY: Record<Kind, string> = {
  streams: "No Streams Processing",
  analyses: "No Throw Analyses Running",
  downloads: "No Downloads Running",
};

function List({ kind, tasks, onClear }: { kind: Kind; tasks: Task[]; onClear: () => void }) {
  const activity = useActivity();
  if (!activity.known) return <p className="muted">{activity.error || "Loading…"}</p>;
  // running first, then waiting in the order they'll run, then the latest that ended
  const running = tasks.filter((t) => t.status === "running"), waiting = tasks.filter((t) => t.status === "queued").reverse();
  const over = tasks.filter((t) => !isActive(t)).slice(0, 12);
  return (
    <>
      {!running.length && !waiting.length && <p className="muted">{EMPTY[kind]}</p>}
      {[...running, ...waiting].map((t) => <Item key={t.id} kind={kind} task={t} />)}
      {over.length > 0 && <div className="dock-row dock-over"><span className="muted">Completed</span><button className="link" onClick={onClear}>Clear Completed</button></div>}
      {over.map((t) => <Item key={t.id} kind={kind} task={t} />)}
    </>
  );
}

function Item({ kind, task }: { kind: Kind; task: Task }) {
  const { reload } = useActivity();
  const [sure, setSure] = useState(false);
  const [error, setError] = useState("");
  const over = !isActive(task);

  const cancel = async () => {
    setSure(false);
    setError("");
    try {
      await api.cancel(kind, task.id);
    } catch (e) {
      setError((e as Error).message);
    }
    reload();
  };

  let what = "", doing = "", amount = "", part: number | null = null;
  if (kind === "streams") {
    const j = task as Job;
    what = fmtDraw(j.start);
    doing = j.stage ? STAGE[j.stage][1] : "Starting";
    amount = `${Math.max(0, Math.floor((Date.now() / 1000 - j.started) / 60))} min`;
  } else if (kind === "analyses") {
    const b = task as Batch;
    what = which(b.label);
    doing = b.held ? "Waiting for streams to finish" : b.running && b.total > 1 ? `Analyzing ${throwOf(b.running)}` : "Analyzing";
    [amount, part] = [`${b.done} of ${b.total}`, b.done / b.total];
  } else {
    const d = task as Download;
    what = which(d.label);
    doing = `Downloading ${megabytes(d.size)}`;
    [amount, part] = [`${d.done} of ${d.total}`, d.sent / Math.max(1, d.size)];
  }
  const state = task.status === "queued" ? (kind === "analyses" && (task as Batch).held ? "Waiting for streams to finish" : "Waiting") : task.status === "running" ? (task.cancelling ? "Cancelling…" : doing)
    : task.status === "done" ? (/isn't stored/.test(task.message) ? "Finished, but its video isn't stored yet" : "Finished") : task.status === "failed" ? "Failed" : "Cancelled";

  return (
    <div className="dock-item">
      <div className="dock-row">
        <b>{task.name}, Sheet {task.sheet}</b>
        {task.can_cancel && !sure && (
          // a stream can be minutes in, and others may be waiting for it
          <button className="link" onClick={() => (kind === "streams" && task.status === "running" ? setSure(true) : cancel())}
            aria-label={`Cancel ${task.name}, Sheet ${task.sheet}, ${what}`}>Cancel</button>
        )}
        {task.status === "done" && kind !== "downloads" && <a href={`#game/${task.game_id}`}>Open Game</a>}
      </div>
      <div className="dock-row muted">
        <span>{what} · <span className={task.status === "failed" ? "err-text" : ""}>{state}</span></span>
        <span>{over ? ago(task.finished) : task.status === "running" ? amount : kind === "analyses" && (task as Batch).total > 1 ? `${(task as Batch).total} throws` : ""}</span>
      </div>
      {part !== null && task.status === "running" && <Bar part={part} />}
      {kind === "streams" && task.status === "running" && (task as Job).stages?.length > 0 && <Stages job={task as Job} />}
      {sure && task.can_cancel && (
        <div className="dock-sure" role="group" aria-label="Confirm cancelling">
          Its progress is lost.
          <button className="btn" onClick={cancel}>Cancel it</button>
          <button className="btn" onClick={() => setSure(false)} autoFocus>Keep going</button>
        </div>
      )}
      {task.status === "failed" && task.message && <div className="err-text">{task.message}</div>}
      {error && <div className="err-text" role="alert">{error}</div>}
      {kind === "streams" && task.status === "failed" && (task as Job).log.length > 0 && (
        <details><summary>Details</summary><pre>{(task as Job).log.join("\n")}</pre></details>
      )}
    </div>
  );
}
