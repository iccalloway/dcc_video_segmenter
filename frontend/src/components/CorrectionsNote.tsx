import { useEffect, useState } from "react";
import { api, GameSummary } from "../api";

/** Says whether a game's throws and clips include its manual corrections, and
 *  applies them if they don't. Checks again while they're being applied. */
export function CorrectionsNote({ game, reload }: { game: GameSummary; reload: () => void }) {
  const c = game.corrections;
  const [error, setError] = useState("");
  useEffect(() => {
    if (c?.state !== "updating") return;
    const t = window.setInterval(reload, 1500);
    return () => window.clearInterval(t);
  }, [c?.state]);
  if (!c) return null;

  const apply = () =>
    api.applyCorrections(game.id).then(() => { setError(""); reload(); }, (e: Error) => setError(e.message));

  if (c.state === "updating") return <span className="status running" role="status">Applying corrections…</span>;
  if (c.state === "applied")
    return c.rows > 0 ? (
      <span className="status done" title="The throws, clips and downloads include your manual corrections">
        Corrected · {c.checked} of {c.rows} checked
      </span>
    ) : null;
  return (
    <span className="ask small">
      {c.state === "failed" ? `Corrections couldn't be applied: ${c.error}` : "Your corrections aren't in these clips yet."}
      <button className="btn" onClick={apply}>{c.state === "failed" ? "Try again" : "Apply corrections"}</button>
      {error && <span className="err-text" role="alert">{error}</span>}
    </span>
  );
}
