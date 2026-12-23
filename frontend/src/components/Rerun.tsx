import { useEffect, useRef, useState } from "react";
import { api, GameSummary, Job } from "../api";
import { usePoll } from "../util";

const active = (j?: Job) => j?.status === "queued" || j?.status === "running";

/** The newest job per game; calls onFinished when one of them ends. */
export function useGameJobs(onFinished: () => void) {
  const { data, reload } = usePoll(api.jobs, 3000);
  const byGame = new Map<string, Job>();
  (data ?? []).forEach((j) => byGame.has(j.game_id) || byGame.set(j.game_id, j)); // newest first
  const busy = (data ?? []).filter(active).map((j) => j.id).join();
  const before = useRef("");
  useEffect(() => {
    const now = busy.split(",");
    if (before.current && before.current.split(",").some((id) => !now.includes(id))) onFinished();
    before.current = busy;
  }, [busy]);
  return { byGame, reload };
}

export const isActive = active;

/** Button that asks first, then re-runs the given games. */
export function RerunButton({ games, text, onQueued }: { games: GameSummary[]; text: string; onQueued: () => void }) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const many = games.length > 1;

  const run = async () => {
    setAsking(false);
    setError("");
    for (const g of games) {
      try {
        await api.rerun(g.id);
      } catch (e) {
        setError(`${g.name}: ${(e as Error).message}`);
      }
    }
    onQueued();
  };

  if (!asking) {
    return (
      <>
        <button className="btn" onClick={() => setAsking(true)}>{text}</button>
        {error && <span className="small err-text" role="alert">{error}</span>}
      </>
    );
  }
  return (
    <span className="ask small" role="group" aria-label="Confirm re-run">
      This replaces the clips and throw list{many ? ` of ${games.length} games` : ""}. Manual corrections are kept.
      It takes a few minutes{many ? " per game" : ""}.
      <button className="btn primary" onClick={run} autoFocus>Re-run</button>
      <button className="btn" onClick={() => setAsking(false)}>Cancel</button>
    </span>
  );
}

/** What a game's latest re-run is doing, if anything worth saying. */
export function RerunStatus({ job }: { job?: Job }) {
  if (job?.status === "queued") return <span className="status">Waiting to run</span>;
  if (job?.status === "running") return <span className="status running">Running…</span>;
  if (job?.status === "failed") return <span className="status failed" title={job.message}>Last run failed</span>;
  return null;
}
