/** The graphics options of the calculator. */
export const OPTIONS = [
  { key: "low", label: "저옵", english: "Low" },
  { key: "medium", label: "중옵", english: "Medium" },
  { key: "high", label: "고옵", english: "High" },
  { key: "ultra", label: "최고옵", english: "Ultra" },
];

/** How an estimate came about. */
export const METHODS = {
  measured_benchmark: "동일 CPU·GPU 실측 참고",
  benchmark_calibrated: "실측 기반 보정 추정",
  model_estimate: "모델 추정 · 실측 자료 없음",
  mode_measurement: "해당 렌더링 모드 실측 참고",
  mode_calibrated_estimate: "실측 기반 렌더링 보정 추정",
  workload_estimate: "실측 처리 비용을 반영한 추정",
};
