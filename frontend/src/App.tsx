import { api } from "./api";
import { useHashRoute, usePoll } from "./util";
import { StreamsView } from "./views/StreamsView";
import { GamesView } from "./views/GamesView";
import { GameView } from "./views/GameView";

export default function App() {
  const [view, ...rest] = useHashRoute();
  const games = usePoll(api.games, 10000);
  const settings = usePoll(api.settings, 600000);
  const tab = view === "game" ? "games" : view;

  return (
    <>
      <header className="top">
        <a className="brand" href="#streams">DCC Stream Segmenter</a>
        <nav>
          <a href="#streams" className={tab === "streams" ? "active" : ""}>Streams</a>
          <a href="#games" className={tab === "games" ? "active" : ""}>Games</a>
        </nav>
      </header>
      <main>
        {view === "games" && <GamesView games={games.data} error={games.error} month={rest[0]} settings={settings.data} />}
        {view === "game" && <GameView key={rest.join("/")} id={rest.join("/")} />}
        {view !== "games" && view !== "game" && <StreamsView games={games.data ?? []} />}
      </main>
    </>
  );
}
