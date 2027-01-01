import { createContext, ReactNode, useContext, useState } from "react";
import { Activity, api } from "../api";
import { usePoll } from "../util";

export type Kind = keyof Activity;

const NOTHING: Activity = { streams: [], analyses: [], downloads: [] };

/** Running or waiting. */
export const isActive = (t?: { status: string }) => t?.status === "queued" || t?.status === "running";

function useServerActivity() {
  const [busy, setBusy] = useState(false);
  const { data, error, reload } = usePoll(async () => {
    const a = await api.activity();
    setBusy(Object.values(a).some((tasks) => tasks.some(isActive)));
    return a;
  }, busy ? 1500 : 5000);
  const [open, setOpen] = useState<Kind | null>(null);           // the tab that's open, if the dock is
  return { ...(data ?? NOTHING), known: data !== null, error, reload, open, setOpen };
}

const Context = createContext<ReturnType<typeof useServerActivity> | null>(null);

/** What the server is working on, for the dock and for the pages that started it. */
export function ActivityProvider({ children }: { children: ReactNode }) {
  return <Context.Provider value={useServerActivity()}>{children}</Context.Provider>;
}

export function useActivity() {
  const a = useContext(Context);
  if (!a) throw new Error("no ActivityProvider");
  return a;
}
