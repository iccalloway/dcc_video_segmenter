import { ReactNode } from "react";
import { AnalyzeIcon } from "./AnalyzeIcon";
import { ShotResults } from "./shots";

/** How far the analysis is that was started from `by`, in place of the button that started it. */
export function AnalyzeProgress({ shots, by, of }: { shots: ShotResults; by: string; of?: string }) {
  if (!shots.busy || shots.by !== by) return null;
  const many = shots.total > 1;
  return (
    <span className="analyzing" role="status">
      {of && `${of}: `}
      {shots.stopping ? "Stopping…" : many ? `Analyzing ${shots.total - shots.queue.length} of ${shots.total}…` : "Analyzing…"}
      {many && shots.queue.length > 0 && <button className="link" onClick={shots.stop}>Stop</button>}
    </span>
  );
}

/** Analyzes `clips`. `by` names the button, so progress and Stop show up where it was clicked. */
export function AnalyzeButton({ shots, by, clips, className = "btn", title, children }: {
  shots: ShotResults; by: string; clips: string[]; className?: string; title?: string; children: ReactNode;
}) {
  if (shots.busy && shots.by === by) return <AnalyzeProgress shots={shots} by={by} />;
  if (!clips.length) return null;
  return (
    <button className={className} disabled={shots.busy} title={title} onClick={() => shots.analyse(clips, by)}>
      <AnalyzeIcon /> <span>{children}</span>
    </button>
  );
}
