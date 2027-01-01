import { useRef, type SyntheticEvent } from "react";

type E = SyntheticEvent<HTMLVideoElement>;

/** Keeps a full game video going. A stored video's address stops working after
 *  some hours; the same source then leads to a new one. The browser has
 *  forgotten the moment by then, so it's followed here: give the handlers to the
 *  video. `resume` goes back to it. */
export function useRenew(resume: (v: HTMLVideoElement, t: number, paused: boolean) => void) {
  const at = useRef(0), last = useRef(0);
  const follow = (e: E) => {
    const v = e.currentTarget;
    if (v.readyState > 0 && !v.error) at.current = v.currentTime;
  };
  const onError = (e: E) => {
    const v = e.currentTarget, paused = v.paused;
    if (Date.now() - last.current < 30_000) return;      // a new address didn't help
    last.current = Date.now();
    v.load();
    resume(v, at.current, paused);
  };
  return { follow, onError };
}
