import { api } from "./api";
import { useHashRoute, usePoll } from "./util";
import { LeaguesView } from "./views/LeaguesView";
import { StreamsView } from "./views/StreamsView";
import { GamesView } from "./views/GamesView";
import { GameView } from "./views/GameView";
import { LabelsView } from "./views/LabelsView";
import { LabelView } from "./views/LabelView";

export default function App() {
  const [route, ...rest] = useHashRoute();
  // tabs' old addresses
  const view = route === "label" ? "corrections" : route !== "shots" ? route : rest.length ? "game" : "games";
  const games = usePoll(api.games, 10000);
  const tab = view === "game" ? "games" : view === "leagues" ? "streams" : view;

  return (
    <>
      <header className="top">
        <a className="brand" href="#streams">DCC Stream Segmenter</a>
        <nav>
          <a href="#streams" className={tab === "streams" ? "active" : ""}>Streams</a>
          <a href="#games" className={tab === "games" ? "active" : ""}>Games</a>
          <a href="#corrections" className={tab === "corrections" ? "active" : ""}>Manual corrections</a>
        </nav>
      </header>
      <main>
        {view === "games" && <GamesView games={games.data} error={games.error} reload={games.reload} />}
        {view === "game" && <GameView key={rest.join("/")} id={rest.join("/")} />}
        {view === "corrections" && (rest.length
          ? <LabelView key={rest.join("/")} id={rest.join("/")} />
          : <LabelsView games={games.data} error={games.error} />)}
        {view === "leagues" && <LeaguesView />}
        {!["games", "game", "corrections", "leagues"].includes(view) && <StreamsView games={games.data ?? []} />}
      </main>
    </>
  );
}
