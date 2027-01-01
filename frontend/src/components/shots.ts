import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, FreeGuardRule, Game, Shot, Shots } from "../api";
import { isActive, useActivity } from "./activity";

/** What the throws of a game did (shots.py): the results so far, and having more of them analyzed.
 *  The server does that one throw at a time, whether or not this page stays open. */
export function useShots(id: string, game: Game | null) {
  const { analyses, reload } = useActivity();
  const [saved, setSaved] = useState<Shots | null>(null);
  const [error, setError] = useState("");
  const [asked, setAsked] = useState("");            // the button just pressed, until the server's list has it
  const latest = useRef(0);

  const load = useCallback(() => {
    const n = ++latest.current;
    api.shots(id).then((s) => {
      if (n !== latest.current) return;
      setSaved(s);
      setError("");
    }, (e: Error) => n === latest.current && setError(e.message));
  }, [id]);

  const mine = useMemo(() => analyses.filter((b) => b.game_id === id), [analyses, id]);
  const active = mine.filter((b) => isActive(b));
  // each throw that's finished brings a result; a correction or a re-run can change what a clip name stands for
  const done = mine.map((b) => `${b.id}:${b.done}`).join();
  useEffect(() => { if (game) load(); }, [game, load, done]);

  const results: Record<string, Shot> = saved?.shots ?? {};
  const failed: Record<string, string> = {};
  for (const b of mine) for (const [clip, why] of Object.entries(b.failed)) if (!results[clip]) failed[clip] ??= why;

  return {
    results, failed, error, asked,
    rule: saved?.rule ?? null,
    flagged: saved?.flagged ?? [],
    running: active.map((b) => b.running).filter(Boolean),
    // what waits in the background can still be asked for now
    queue: active.filter((b) => !b.cancelling && !b.background).flatMap((b) => b.clips),
    busy: active.some((b) => !b.held),
    /** What a button started, while that isn't finished. */
    started: (by: string) => active.find((b) => b.label === by && !b.held),
    /** by: the button, which is also how the activity list says which throws they are. */
    analyse: async (clips: string[], by: string) => {
      setAsked(by);
      setError("");
      try {
        await api.analyseShots(id, clips, by);
      } catch (e) {
        setError((e as Error).message);
      }
      await reload();
      setAsked("");
    },
    flag: async (clip: string, wrong: boolean) => {
      setError("");
      try {
        const s = await api.flagShot(id, clip, wrong);
        latest.current++; // one being loaded may be older
        setSaved(s);
      } catch (e) {
        setError(`That wasn't saved: ${(e as Error).message}`);
      }
    },
    setRule: (rule: FreeGuardRule) => {
      const was = saved;
      if (!was) return;
      setSaved({ ...was, rule });
      setError("");
      api.setShotRule(id, rule).then(setSaved, (e: Error) => {
        setSaved(was);
        setError(`The rule wasn't saved: ${e.message}`);
      });
    },
  };
}

export type ShotResults = ReturnType<typeof useShots>;
