import { ReactNode } from "react";
import { AnalyzeIcon } from "./AnalyzeIcon";
import { ShotResults } from "./shots";

/** Analyzes `clips`. `by` names the button, so its progress and Stop show up where it was clicked. */
export function AnalyzeButton({ shots, by, clips, className = "btn", title, children }: {
  shots: ShotResults; by: string; clips: string[]; className?: string; title?: string; children: ReactNode;
}) {
  const batch = shots.started(by);
  if (batch) {
    return (
      <span className="analyzing" role="status">
        {batch.cancelling ? "Stopping…" : batch.status === "queued" ? "Waiting…"
          : batch.total > 1 ? `Analyzing ${Math.min(batch.done + 1, batch.total)} of ${batch.total}…` : "Analyzing…"}
        {batch.total > 1 && batch.can_cancel && <button className="link" onClick={() => shots.stop(batch.id)}>Stop</button>}
      </span>
    );
  }
  if (!clips.length) return null;
  return (
    <button className={className} disabled={shots.asked === by} title={title} onClick={() => shots.analyse(clips, by)}>
      <AnalyzeIcon /> <span>{children}</span>
    </button>
  );
}
