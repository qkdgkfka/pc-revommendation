import React from "react";
import { BUILDER_PARTS } from "../../domain/parts.js";
import { pricePerFrame, workValueText } from "../../domain/performance.js";
import { buildPrice, money, wonText } from "../../domain/prices.js";
import { useApp } from "../../state/context.jsx";
import { FpsChart, WorkChart } from "../Charts.jsx";
import { Compatibility } from "../Compatibility.jsx";
import AnimatedNumber from "../motion/AnimatedNumber.jsx";
import BuildPriceTrend from "./BuildPriceTrend.jsx";
import RecommendationPart from "./RecommendationPart.jsx";
import "./recommendation-card.css";

const TIERS = {
  low: { title: "실속 구성", description: "필요한 성능을 합리적인 가격으로" },
  mid: { title: "균형 구성", description: "가격과 성능을 균형 있게" },
  high: { title: "고성능 구성", description: "더 여유로운 성능을 원한다면" },
};

function NoBuild({ tier, note }) {
  const { title } = TIERS[tier];
  return (
    <article className={`card ai-result-card ${tier}`} aria-label={title}>
      <h4 className="tier-name">{title}</h4>
      <p className="chart-note" style={{ marginTop: 8 }}>
        {note ||
          "판매가와 제품 사진이 확인된 부품으로 조건에 맞는 구성을 찾지 못했습니다. 예산이나 선호 조건을 조정해주세요."}
      </p>
    </article>
  );
}

function BuildHeader({ tier, result, input, price }) {
  const { title, description } = TIERS[tier];
  return (
    <header className="card-hdr">
      <h4 className="tier-name">{title}</h4>
      <p className="ai-tier-description">{description}</p>
      {result.tier_upgrade?.summary ? (
        <p className="chart-note">{result.tier_upgrade.summary}</p>
      ) : null}
      <strong className="tier-badge">
        <AnimatedNumber value={price.total} format={money} />
      </strong>
      <span className="ai-price-caption">
        부품 합계{price.missing ? " · 미확인 가격 제외" : ""}
      </span>
      {input.budget_mode === "unlimited" ? (
        <p className="ai-hint">금액 설정 안함 · 사양 우선 추천</p>
      ) : result.budget_overrun > 0 ? (
        <p className="ai-hint">
          목표 예산보다 {money(result.budget_overrun)} 초과
        </p>
      ) : null}
    </header>
  );
}

function WorkPerformance({ result, work, price }) {
  const { state } = useApp(["workProfiles"]);
  const entry = result.work_scores?.[work];
  return (
    <>
      <WorkChart
        profiles={state.workProfiles}
        selected={work}
        parts={result.parts}
        scores={result.work_scores}
        compact
      />
      <div className="val-row">
        <div className="val-lbl">작업 가성비</div>
        <div className="val-sub">
          {workValueText(Number(entry?.score ?? entry) || 0, price.total)}
        </div>
      </div>
    </>
  );
}

function GamePerformance({ fps, input, price }) {
  const { state } = useApp(["games"]);
  const id = fps.game || input.game;
  const game = state.games.find((known) => known.id === id)?.label || id;
  const average = fps.fps_by_option?.high;
  const value = price.missing ? null : pricePerFrame(price.total, average);
  return (
    <>
      <FpsChart fps={fps} game={game} resolution={input.resolution} compact />
      {fps.target_fps > 0 && average != null ? (
        <p className="chart-note">
          목표 {fps.target_fps}fps · 풀옵 추정 기준{" "}
          {average >= fps.target_fps
            ? "목표 충족"
            : "목표 미달 · 옵션 조정이 필요할 수 있어요"}
        </p>
      ) : null}
      <div className="frame-value" aria-live="polite">
        <span className="frame-value-label">1프레임당 가격</span>
        <strong>{value === null ? "계산 대기" : wonText(value)}</strong>
        <span className="frame-value-detail">
          {game} · {input.resolution}p · 풀옵
        </span>
      </div>
    </>
  );
}

export default function RecommendationCard({ tier, result, input }) {
  const { state, store } = useApp(["panelWork", "recommendation"]);
  const { title } = TIERS[tier];
  const parts = result?.parts;
  if (!parts || !Object.keys(parts).length)
    return <NoBuild tier={tier} note={result?.note} />;
  const summed = buildPrice(Object.values(parts).filter(Boolean));
  const stated = Number(
    result.totalPrice || result.total_price || result.debug?.total_price,
  );
  const price = { ...summed, total: stated > 0 ? stated : summed.total };
  return (
    <article className={`card ai-result-card ${tier}`} aria-label={title}>
      <BuildHeader tier={tier} result={result} input={input} price={price} />
      <BuildPriceTrend title={title} parts={parts} />
      <div className="ai-parts">
        {BUILDER_PARTS.filter(({ key }) => parts[key]).map(({ key, short }) => (
          <RecommendationPart
            key={key}
            label={short}
            part={parts[key]}
            type={key}
          />
        ))}
      </div>
      <Compatibility parts={parts} check={result} />
      <div className="ai-performance">
        {input.mode === "work" ? (
          <WorkPerformance
            result={result}
            work={input.work_profile || state.panelWork}
            price={price}
          />
        ) : (
          <GamePerformance fps={result.fps || {}} input={input} price={price} />
        )}
      </div>
      <button
        type="button"
        className="tier-import-btn"
        data-import-tier={tier}
        disabled={state.recommendation.loading}
        onClick={() => store.importRecommendation(tier)}
      >
        직접 사양 선택
      </button>
    </article>
  );
}
