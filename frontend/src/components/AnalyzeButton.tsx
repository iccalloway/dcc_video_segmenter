import { ReactNode } from "react";
import { AnalyzeIcon } from "./AnalyzeIcon";
import { ShotResults } from "./shots";

/** Analyzes `clips`. `by` names the button, so it's off while what it started is running: the Activity dock shows how far that is. */
export function AnalyzeButton({ shots, by, clips, className = "btn", title, children }: {
  shots: ShotResults; by: string; clips: string[]; className?: string; title?: string; children: ReactNode;
}) {
  const batch = shots.started(by);
  if (batch && !by.startsWith("throw ")) {
    return <button className={className} disabled title="Being analyzed: see Throw Analyses below"><AnalyzeIcon /> <span>{children}</span></button>;
  }
  if (batch) {
    return (
      <span className="analyzing" role="status">
        {batch.status === "queued" ? "Waiting…" : "Analyzing…"}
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
