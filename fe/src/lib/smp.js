// SMP 현황(SMPV) 화면 표시 규칙. 값은 be GET /api/smp/overview 응답 그대로 쓰고, 여기서는 이름·표시 형식만 정한다.

// smp_kind(화면 명세 S1) → 화면 이름. 육지 SMP만 있다(제주 SMP는 제공 자료 없음).
export const SMP_KINDS = [
  { key: "weekday_avg", label: "주간평균(07~18시)" },
  { key: "kpx_weighted", label: "KPX 일가중평균" },
  { key: "simple_avg", label: "일 단순평균" },
  { key: "max", label: "일 최대" },
  { key: "min", label: "일 최소" },
];
export const DEFAULT_KIND = "weekday_avg";
export const kindLabel = (key) => SMP_KINDS.find((k) => k.key === key)?.label ?? key;
export const isKind = (key) => SMP_KINDS.some((k) => k.key === key);

// 표시 반올림만 한다(값은 반올림하지 않고 온다).
export const fmtSmp = (v) => (typeof v === "number" ? v.toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—");
export const fmtWon = (v) => (typeof v === "number" ? Math.round(v).toLocaleString("ko-KR") : "—");
export function fmtPct(v) {
  if (typeof v !== "number") return "—";
  const sign = v > 0 ? "+" : v < 0 ? "−" : "";
  return `${sign}${Math.abs(v).toFixed(1)}%`;
}
export const trendClass = (v) => (typeof v !== "number" || v === 0 ? "" : v > 0 ? "smp-up" : "smp-down");

// 전년 비교를 하지 않은 이유(be yoy.reason)
export const YOY_REASONS = {
  prev_incomplete: "전년 같은 기간에 빈 날이 있어 비교하지 않았어요",
  no_prev: "전년 같은 기간 자료가 없어요",
  no_current: "이 기간 자료가 없어요",
};
