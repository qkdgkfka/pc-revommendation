import React, { useEffect } from "react";
import { RESOLUTIONS } from "../domain/options.js";
import { useApp } from "../state/context.jsx";
import { FpsChart, WorkChart } from "./Charts.jsx";
import { SegmentedControl } from "./Controls.jsx";
import GamePicker from "./GamePicker.jsx";
import { WorkSelect } from "./WorkSelect.jsx";
import "./performance.css";

const PURPOSES = [
  { value: "game", label: "게임", id: "csModeGame" },
  { value: "work", label: "작업", id: "csModeWork" },
];

const NeedsParts = () => (
  <div className="no-spec">
    <div className="no-spec-text">CPU, GPU, RAM을 선택해주세요</div>
  </div>
);

function ResolutionChoice() {
  const { state, store } = useApp(["csRes"]);
  return (
    <div className="res-row" id="csResRow">
      {RESOLUTIONS.map(({ value, label, hint }) => (
        <button
          type="button"
          className={`res-chip${state.csRes === value ? " selected" : ""}`}
          key={value}
          data-res={value}
          aria-pressed={state.csRes === value}
          onClick={() => store.update({ csRes: value })}
        >
          {value === "2160" ? label : `${label} ${hint}`}
        </button>
      ))}
    </div>
  );
}

function GameEstimate() {
  const { state, store } = useApp(["csGame", "csRes", "fps", "games"]);
  const { data, error, loading } = state.fps;
  if (loading)
    return (
      <div className="fps-empty is-loading" role="status">
        <span className="spinner" /> 선택 구성의 벤치마크를 확인하고 있습니다.
      </div>
    );
  if (!data)
    return (
      <div className="fps-empty" role="status">
        {error || "FPS 정보를 불러오지 못했습니다."}
        <button
          type="button"
          className="mini-btn ghost"
          id="retryFpsBtn"
          onClick={() => store.estimateFps(true)}
        >
          FPS 다시 확인
        </button>
      </div>
    );
  const game = state.games.find(({ id }) => id === state.csGame);
  return (
    <FpsChart
      fps={data}
      game={game?.label || state.csGame}
      resolution={state.csRes}
    />
  );
}

/** What the selected parts achieve in a game or at work. */
export default function Performance() {
  const { state, store } = useApp([
    "selected",
    "csGame",
    "csRes",
    "refresh",
    "csMode",
    "fps",
    "workProfiles",
    "csWork",
  ]);
  const { gpu, cpu, ram } = state.selected;
  const ready = gpu && cpu && ram;
  useEffect(() => {
    void store.estimateFps();
    return () => store.cancelFps();
  }, [
    store,
    gpu?.id,
    cpu?.id,
    ram?.id,
    state.csGame,
    state.csRes,
    state.refresh,
    state.csMode,
  ]);
  return (
    <section className="pc-performance ui-panel">
      <h3>예상 성능</h3>
      <section className="use-panel">
        <SegmentedControl
          className="mode-toggle"
          label="예상 성능 용도"
          options={PURPOSES}
          value={state.csMode}
          onChange={(csMode) => store.update({ csMode })}
        />
        {state.csMode === "game" ? (
          <div id="csPanelGame">
            <div className="sec-title">해상도</div>
            <ResolutionChoice />
            <div className="sec-title">게임 선택</div>
            <GamePicker manual />
            <div className="sec-title" style={{ marginTop: 15 }}>
              예상 FPS (저옵 / 중옵 / 풀옵)
            </div>
            <div id="csGameChart" aria-busy={state.fps.loading}>
              {ready ? <GameEstimate /> : <NeedsParts />}
            </div>
          </div>
        ) : (
          <div id="csPanelWork">
            <div className="sec-title">세부 작업 선택</div>
            <WorkSelect manual />
            <div className="sec-title" style={{ marginTop: 15 }}>
              작업별 사양 적합도
            </div>
            <div id="csWorkChart">
              {ready ? (
                <WorkChart
                  profiles={state.workProfiles}
                  selected={state.csWork}
                  parts={state.selected}
                />
              ) : (
                <NeedsParts />
              )}
            </div>
          </div>
        )}
      </section>
    </section>
  );
}
