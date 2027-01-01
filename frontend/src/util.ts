import { useCallback, useEffect, useRef, useState } from "react";

/** Fetch now and every `ms` while mounted, but not while the last one is still waiting: they'd
 *  pile up on a slow server. `ms = 0` fetches once. */
export function usePoll<T>(fetcher: () => Promise<T>, ms: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;

  const waiting = useRef(0);

  const reload = useCallback(async () => {
    waiting.current++;
    try {
      setData(await fetchRef.current());
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      waiting.current--;
    }
  }, []);

  useEffect(() => {
    reload();
    if (!ms) return;
    const t = setInterval(() => { if (!waiting.current) reload(); }, ms);
    return () => clearInterval(t);
  }, [ms, reload]);

  return { data, error, reload };
}

/** Current location hash, split on "/": "#game/a/b" -> ["game", "a", "b"]. */
export function useHashRoute(): string[] {
  const read = () => (window.location.hash.replace(/^#/, "") || "streams").split("/");
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

const pad = (n: number) => String(n).padStart(2, "0");

export const isoDate = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const hhmm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;

export const fmtDay = (d: Date) =>
  d.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });

export const fmtTime = (d: Date) => d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

export function fmtDraw(iso: string) {
  const d = new Date(iso);
  return isNaN(+d)
    ? iso
    : d.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export function ago(epochS: number) {
  if (!epochS) return "never";
  const m = Math.round((Date.now() / 1000 - epochS) / 60);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`;
}

/** A game's name without its date at the end, for where the date is shown anyway. */
export const undated = (g: { name: string; draw: string }) =>
  g.name.replace(new RegExp(` ${g.draw.slice(0, 10).replace(/-/g, "[- ]")}$`), "");
