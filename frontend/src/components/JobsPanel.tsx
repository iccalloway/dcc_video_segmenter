import { Job } from "../api";
import { fmtDraw } from "../util";

export function JobsPanel({ jobs }: { jobs: Job[] }) {
  return (
    <div className="card">
      <h2>Jobs</h2>
      <div className="jobs">
        {!jobs.length && <p className="muted small">Nothing running. Jobs started here show up below.</p>}
        {jobs.map((j) => (
          <div className="job" key={j.id}>
            <div className="head">
              <span className="name">{j.name}</span>
              <span className={`status ${j.status}`}>{j.status}</span>
            </div>
            <div className="muted small">
              Sheet {j.sheet} · {fmtDraw(j.start)} · {j.stones_per_end === 10 ? "doubles" : "fours"}
            </div>
            {j.status === "done" && <a href={`#game/${j.game_id}`}>Open game →</a>}
            {j.status === "failed" && <div className="notice error">{j.message}</div>}
            {(j.status === "running" || j.status === "failed") && j.log.length > 0 && (
              <pre>{j.log.slice(-6).join("\n")}</pre>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
