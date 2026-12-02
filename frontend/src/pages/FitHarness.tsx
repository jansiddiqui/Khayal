// TEMPORARY (fit-667 measurements only; not committed): one game round at a chosen level, with
// the real round row, in the real compact play layout. /__fit?game=clock_setting&level=3
import { useState } from "react";
import { Layout } from "../components/Layout";
import { copy } from "../copy";
import { findGame } from "../games";
import { RoundSayItAgain, SayItAgainSlot } from "../games/QuestionRow";

function seeded(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

export function FitHarness() {
  const params = new URLSearchParams(window.location.search);
  const game = findGame(params.get("game") ?? "");
  const level = Number(params.get("level") ?? "1");
  const round = Number(params.get("round") ?? "0");
  const [rng] = useState(() => seeded(Number(params.get("seed") ?? "7")));
  const [spoken, setSpoken] = useState("");
  if (!game) return <p>no game</p>;
  return (
    <Layout title={game.title} compact>
      <div className="flex min-h-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
          <p className="text-lg text-ink-soft">{copy.games.roundOf(1, 5)}</p>
          <div className="ms-auto">
            <RoundSayItAgain text={spoken} />
          </div>
        </div>
        <SayItAgainSlot.Provider value={setSpoken}>
          <div className="flex min-h-0 flex-1 flex-col">
            <game.Round level={level} roundIndex={round} rng={rng} onComplete={() => undefined} />
          </div>
        </SayItAgainSlot.Provider>
      </div>
    </Layout>
  );
}
