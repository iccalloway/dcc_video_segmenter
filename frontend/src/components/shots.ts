import { useCallback, useEffect, useRef, useState } from "react";
import { api, FreeGuardRule, Game, Shot, Shots } from "../api";

/** What the throws of a game did (shots.py): the results so far, and analysing more of them. */
export function useShots(id: string, game: Game | null) {
  const [saved, setSaved] = useState<Shots | null>(null);
  const [fresh, setFresh] = useState<Record<string, Shot>>({});
  const [failed, setFailed] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [running, setRunning] = useState("");
  const [queue, setQueue] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [by, setBy] = useState("");                  // the button that started it
  const [stopping, setStopping] = useState(false);
  const latest = useRef(0);

  const load = useCallback(() => {
    const n = ++latest.current;
    api.shots(id).then((s) => {
      if (n !== latest.current) return;
      setSaved(s);
      setFresh({});
      setError("");
    }, (e: Error) => n === latest.current && setError(e.message));
  }, [id]);

  // a correction or a re-run can change what a clip name stands for
  useEffect(() => {
    if (!game) return;
    setQueue([]);
    setFailed({});
    load();
  }, [game, load]);

  // one clip at a time; the queue is how a whole end is analysed
  useEffect(() => {
    if (running || !queue.length) return;
    const [next, ...rest] = queue;
    const n = latest.current;
    setRunning(next);
    setQueue(rest);
    api.analyseShot(id, next)
      .then((s) => {
        if (n !== latest.current) return load();
        setFresh((f) => ({ ...f, [next]: s }));
        setFailed(({ [next]: _, ...f }) => f);
      }, (e: Error) => n === latest.current && setFailed((f) => ({ ...f, [next]: e.message })))
      .finally(() => setRunning(""));
  }, [queue, running, id, load]);

  return {
    results: { ...saved?.shots, ...fresh } as Record<string, Shot>,
    rule: saved?.rule ?? null,
    error, failed, running, queue, total, by, stopping: stopping && running !== "",
    busy: running !== "" || queue.length > 0,
    analyse: (clips: string[], from: string) => {
      setBy(from);
      setStopping(false);
      setTotal(clips.length);
      setQueue(clips);
    },
    stop: () => {
      setStopping(true);
      setQueue([]);
    },
    setRule: (rule: FreeGuardRule) => {
      const was = saved;
      if (!was) return;
      setSaved({ ...was, rule });
      setError("");
      api.setShotRule(id, rule).then((s) => {
        setSaved(s);
        setFresh({});
      }, (e: Error) => {
        setSaved(was);
        setError(`The rule wasn't saved: ${e.message}`);
      });
    },
  };
}

export type ShotResults = ReturnType<typeof useShots>;
