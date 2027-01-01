import { api } from "./api";
import { ActivityProvider } from "./components/activity";
import { ActivityDock } from "./components/ActivityDock";
import { useHashRoute, usePoll } from "./util";
import { LeaguesView } from "./views/LeaguesView";
import { StreamsView } from "./views/StreamsView";
import { GamesView } from "./views/GamesView";
import { GameView } from "./views/GameView";
import { FlaggedView } from "./views/FlaggedView";
import { LabelView } from "./views/LabelView";

export default function App() {
  const [route, ...rest] = useHashRoute();
  // tabs' old addresses
  const view = route === "label" || route === "corrections" ? (rest.length ? "corrections" : "games")
    : route !== "shots" ? route : rest.length ? "game" : "games";
  const games = usePoll(api.games, 10000);
  const tab = view === "game" || view === "corrections" || view === "flagged" ? "games" : view === "leagues" ? "streams" : view;

  return (
    <ActivityProvider>
      <header className="top">
        <a className="brand" href="#streams">Detroit CC Stream Analyzer</a>
        <nav>
          <a href="#streams" className={tab === "streams" ? "active" : ""}>Streams</a>
          <a href="#games" className={tab === "games" ? "active" : ""}>Games</a>
        </nav>
      </header>
      <main>
        {view === "games" && <GamesView games={games.data} error={games.error} reload={games.reload} />}
        {view === "game" && <GameView key={rest.join("/")} id={rest.join("/")} />}
        {view === "corrections" && <LabelView key={rest.join("/")} id={rest.join("/")} />}
        {view === "flagged" && <FlaggedView key={rest.join("/")} id={rest.join("/")} />}
        {view === "leagues" && <LeaguesView />}
        {!["games", "game", "corrections", "flagged", "leagues"].includes(view) && <StreamsView games={games.data ?? []} />}
      </main>
      <ActivityDock />
    </ActivityProvider>
  );
}
