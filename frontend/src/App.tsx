import { api } from "./api";
import { useHashRoute, usePoll } from "./util";
import { StreamsView } from "./views/StreamsView";
import { GamesView } from "./views/GamesView";
import { GameView } from "./views/GameView";
import { LabelsView } from "./views/LabelsView";
import { ShotsView, ShotView } from "./views/ShotsView";
import { LabelView } from "./views/LabelView";

export default function App() {
  const [route, ...rest] = useHashRoute();
  const view = route === "label" ? "corrections" : route; // the tab's old address
  const games = usePoll(api.games, 10000);
  const tab = view === "game" ? "games" : view;

  return (
    <>
      <header className="top">
        <a className="brand" href="#streams">DCC Stream Segmenter</a>
        <nav>
          <a href="#streams" className={tab === "streams" ? "active" : ""}>Streams</a>
          <a href="#games" className={tab === "games" ? "active" : ""}>Games</a>
          <a href="#corrections" className={tab === "corrections" ? "active" : ""}>Manual corrections</a>
          <a href="#shots" className={tab === "shots" ? "active" : ""}>Shots</a>
        </nav>
      </header>
      <main>
        {view === "games" && <GamesView games={games.data} error={games.error} reload={games.reload} />}
        {view === "game" && <GameView key={rest.join("/")} id={rest.join("/")} />}
        {view === "corrections" && (rest.length
          ? <LabelView key={rest.join("/")} id={rest.join("/")} />
          : <LabelsView games={games.data} error={games.error} />)}
        {view === "shots" && (rest.length
          ? <ShotView key={rest.join("/")} id={rest.join("/")} />
          : <ShotsView games={games.data} error={games.error} />)}
        {!["games", "game", "corrections", "shots"].includes(view) && <StreamsView games={games.data ?? []} />}
      </main>
    </>
  );
}
