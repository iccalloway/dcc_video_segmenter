// Typed client for the dcc-segment web API (src/dcc_segmenter/web/app.py).

export type Stream = {
  id: string;
  sheet: number;
  start: number; // epoch seconds
  duration: number | null; // seconds; null while live
  status: "was_live" | "is_live" | "is_upcoming" | string;
  layout?: "single" | "all" | "unknown";
};

export type StreamList = {
  updated: number;
  streams: Stream[];
  refreshing: boolean;
  error: string;
};

/** Something the server is doing, waiting to do, or has done since it started. */
export type Task = {
  id: number;
  game_id: string;
  name: string;
  sheet: number;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  message: string;
  created: number; // epoch seconds, as are the next two; 0 if not yet
  started: number;
  finished: number;
  cancelling: boolean;
  can_cancel: boolean;
};

export type Stage = "replay" | "download" | "throws" | "clips" | "store";

/** Processing a stream, or re-running a game. */
export type Job = Task & {
  start: string;
  stones_per_end: number;
  duration_min: number;
  preroll_min: number;
  stages: Stage[]; // those it goes through, in order
  stage: Stage | ""; // the one it's at
  part: number; // how far that is, 0 to 1
  log: string[];
};

/** Throws of a game to analyse. */
export type Batch = Task & {
  label: string; // the button that started it: "game", "end 3" or "throw <clip>"
  clips: string[]; // still waiting
  running: string; // the clip being analysed
  total: number;
  done: number; // with those that failed
  failed: Record<string, string>; // clip -> why
  background: boolean; // a whole game, by itself after processing: everything else goes first
  held: boolean; // it's waiting for streams being processed
};

/** A zip of clips being sent. */
export type Download = Task & { label: string; total: number; done: number; size: number; sent: number };

export type Activity = { streams: Job[]; analyses: Batch[]; downloads: Download[] };

export type JobRequest = {
  start: string; // "YYYY-MM-DDTHH:MM", local time
  sheet: number;
  stones_per_end: 16 | 10;
  name?: string;
  duration_min?: number;
  preroll_min?: number;
  rule?: FreeGuardRule; // kept for the game if it isn't its league's
  redo?: boolean;
  analyse?: boolean; // also analyze its throws afterwards
};

/** Manual corrections of a game, and whether its throws and clips include them. */
export type Corrections = {
  rows: number;
  checked: number;
  state: "applied" | "updating" | "waiting" | "failed";
  error: string;
};

export type GameSummary = {
  id: string; // "<folder>/sheet<N>"
  folder: string;
  sheet: number;
  name: string;
  draw: string;
  throws: number;
  ends: number;
  checks: number;
  flagged: number; // throws whose drawing someone said looks wrong
  clips: number;
  stones_per_end: number | null;
  video: string;
  has_game_video: boolean; // on the server or in the video store
  video_stored: boolean; // the video store has a copy
  video_on_disk: boolean;
  has_review: boolean;
  corrections: Corrections | null;
  outdated: boolean; // made with an older detection method than the app's
};

export type Throw = {
  end: string;
  stone: string;
  team: "yellow" | "red" | "";
  time_s: string;
  timestamp: string;
  direction: string;
  clip: string;
  check: string;
  flag: string;
};

export type Game = GameSummary & { rows: Throw[] };

// Hand-checked throws (src/dcc_segmenter/web/label_api.py).
export type LabelRow = {
  time_s: number;
  direction: "to_scoreboard_end" | "to_window_end";
  kind: "throw" | "practice"; // practice: anything that isn't a throw of the game
  end: number | null;
  stone: number | null;
  colour: "red" | "yellow" | null;
  checked: boolean;
  note: string;
};

export type Labels = { version: string; saved: boolean; rows: LabelRow[] };

// Stones before and after a throw (src/dcc_segmenter/shots.py). In feet from the
// button; y grows towards the hog line the stone came over.
export type ShotExit = {
  x: number; y: number; dx: number; dy: number; // where, and which way
  over?: "back" | "side" | "hog"; // the line it went out over
  short?: boolean; // hogged: it never cleared the hog line
  burned?: boolean;
  lies?: boolean; // it came to rest there, in the picture
};
export type ShotMove = {
  stone: number | null; // its index in `before`; null for the thrown one
  points: { x: number; y: number; t: number; hit?: number }[]; // where it was seen; `hit`: it touched that stone here
};
export type ShotStone = { x: number; y: number; colour: "red" | "yellow" };
export type Shot = {
  hog: number;
  colour: "red" | "yellow"; // of the thrown stone, as seen
  listed: "red" | "yellow"; // and in the throw list
  before: ShotStone[];
  after: ShotStone[];
  was: (number | null)[]; // for each stone after: the same stone's index before
  moves: ShotMove[]; // of the stones that were seen moving
  thrown_to: ShotExit | null; // where the thrown stone left play
  gone_to: (ShotExit | null)[]; // and those in `gone`
  gone: number[]; // stones before that are now out of play
  thrown: number | null; // the thrown stone's index after
  too_many: boolean; // more stones than have been thrown
  protected: number[]; // stones in `gone` that a throw this early may not take out
  protected_close: boolean; // one of them may have been touching the house, so not protected
  extra: number; // stones after that nothing explains
  sure: boolean;
};

/** A throw whose drawing was flagged as wrong: as it was then, and as it is now. */
export type Marked = {
  game_id: string; name: string; draw: string; sheet: number;
  key: string; clip: string; time: number;
  at: string; // when it was flagged, ISO local time
  version: number; // of the analysis then
  note: string;
  marked: Shot;
  now: Shot | null;
  state: "same" | "changed" | "none" | "gone"; // none: not analyzed since the analysis was improved; gone: the throw was corrected
};

export type FreeGuardRule = "four" | "five" | "doubles" | "off";

/** A league's draws and rules (src/dcc_segmenter/web/leagues.py). */
export type League = {
  name: string;
  weekday: number; // 0 is Monday
  times: string[]; // "HH:MM"
  stones_per_end: 16 | 10;
  rule: FreeGuardRule;
  duration_min: number | null; // null: the usual
  preroll_min: number | null;
};
/** "YYYY-MM-DD" -> the names of the leagues that don't play that day. */
export type Cancelled = Record<string, string[]>;
/** source: the club's scoreboard, or an estimate from where the stones lay. colour null: a blank end. */
export type EndScore = { end: string; source: "board" | "stones"; colour: "red" | "yellow" | null; points: number };
/** flagged: the clips whose drawing looks wrong. */
export type Shots = { rule: FreeGuardRule; flagged: string[]; shots: Record<string, Shot> };

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  // reading takes well under a second, so say so when the server is stuck rather than wait for ever
  const stuck = (text: string) => (e: Error) => { throw e.name === "TimeoutError" ? new Error(text) : e; };
  const r = await fetch(url, init ?? { signal: AbortSignal.timeout(20000) })
    .catch(stuck("The server isn't answering. It may be busy; try again in a minute."));
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const body = await r.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(msg);
  }
  return r.json().catch(stuck("The server's answer stopped partway. The connection may be bad; reload to try again."));
}

export const api = {
  streams: () => call<StreamList>("api/streams"),
  refreshStreams: () => call<{ refreshing: boolean }>("api/streams/refresh", { method: "POST" }),
  activity: () => call<Activity>("api/activity"),
  cancel: (kind: keyof Activity, id: number) => call<unknown>(`api/activity/${kind}/${id}`, { method: "DELETE" }),
  submitJob: (req: JobRequest) =>
    call<Job>("api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    }),
  leagues: () => call<League[]>("api/leagues"),
  saveLeagues: (leagues: League[]) =>
    call<League[]>("api/leagues", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ leagues }),
    }),
  cancelledLeagues: () => call<Cancelled>("api/leagues/cancelled"),
  cancelLeagues: (date: string, leagues: string[], cancelled: boolean) =>
    call<Cancelled>(`api/leagues/cancelled/${date}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ leagues, cancelled }),
    }),
  games: () => call<GameSummary[]>("api/games"),
  applyCorrections: (id: string) =>
    call<{ state: string }>(`api/games/${id}/corrections/apply`, { method: "POST" }),
  rerun: (id: string) => call<Job>(`api/games/${id}/rerun`, { method: "POST" }),
  game: (id: string) => call<Game>(`api/games/${id}`),
  /** The first time, the server reads the video for it. */
  scores: (id: string) => call<EndScore[]>(`api/scores/${id}`, { signal: AbortSignal.timeout(180000) }),
  shots: (id: string) => call<Shots>(`api/shots/${id}`),
  setShotRule: (id: string, rule: FreeGuardRule) =>
    call<Shots>(`api/shots/${id}/rule`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rule }),
    }),
  marked: () => call<Marked[]>("api/marked"),
  noteMarked: (id: string, key: string, note: string) =>
    call<Marked[]>(`api/marked/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key, note }),
    }),
  unmark: (id: string, key: string) => call<Marked[]>(`api/marked/${id}?key=${encodeURIComponent(key)}`, { method: "DELETE" }),
  flagShot: (id: string, clip: string, wrong: boolean) =>
    call<Shots>(`api/shots/${id}/${encodeURIComponent(clip)}/flag`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ wrong }),
    }),
  /** One after the other, on the server; the results are in `shots` as they come. */
  analyseShots: (id: string, clips: string[], label: string) =>
    call<Batch>(`api/shots/${id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clips, label }),
    }),
  labels: (id: string) => call<Labels>(`api/labels/${id}`),
  saveLabels: (id: string, version: string, rows: LabelRow[]) =>
    call<{ version: string }>(`api/labels/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version, rows }),
    }),
};

export const media = {
  clip: (gameId: string, clip: string) => `media/${gameId}/clips/${encodeURIComponent(clip)}`,
  clipDownload: (gameId: string, clip: string) => `${media.clip(gameId, clip)}?download=true`,
  gameVideo: (gameId: string) => `media/${gameId}/game.mp4`,
  review: (gameId: string) => `media/${gameId}/review.jpg`,
  /** clips: only these, instead of the whole game's. label: which they are, for the activity list */
  exportZip: (gameId: string, clips?: string[], label = "") =>
    `api/games/${gameId}/export.zip${clips ? `?clips=${encodeURIComponent(clips.join(","))}&label=${encodeURIComponent(label)}` : ""}`,
};
