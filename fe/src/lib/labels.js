// 보령 태양광 PoC 화면 UI 키트 — 표시 라벨과 숫자·날짜 형식 (v1.0)
// 06 답변 스키마의 값을 화면 문구로 옮길 때 이 표를 그대로 씁니다.

export const STATUS_LABEL = {
  answered: { label: "답변", chip: "poc-chip--answered", icon: "CircleCheck" },
  partial: { label: "일부 답변", chip: "poc-chip--partial", icon: "CircleAlert" },
  refused: { label: "답변 불가", chip: "poc-chip--refused", icon: "Ban" },
};
// 검증 실패(validation.* 가 false)는 답변 화면에 내보내지 않고, 이력·로그 화면에서만 씁니다.
export const FAILED_LABEL = { label: "검증 실패", chip: "poc-chip--failed", icon: "CircleX" };

export const CAVEAT_LABEL = {
  UNIT_CORRECTED_2025H1: {
    label: "2025년 상반기 단위 보정",
    text: "2025.01~06 발전량은 원본을 1,000으로 나눈 보정값입니다.",
  },
  NO_IRRADIANCE_BEFORE_2024_03: {
    label: "2024.03 이전 일사 없음",
    text: "일사 관측은 2024.03.07부터 있습니다.",
  },
  NO_WEATHER_2026: {
    label: "2026년 기상 없음",
    text: "기상 데이터는 2025.12.31까지입니다.",
  },
  SHORT_HISTORY_FACILITY: {
    label: "운영 기간 짧은 설비",
    text: "BR-PV06·BR-PV07은 2026.04.01 이후 데이터만 있습니다.",
  },
  ESTIMATED_SETTLEMENT: {
    label: "추정 정산액",
    text: "발전량 × SMP 주간 평균으로 계산한 근사치이며 실제 정산액과 다릅니다.",
  },
  CAPACITY_FACTOR_SIMPLE: {
    label: "단순 이용률",
    text: "발전량 ÷ 용량 ÷ 24로 계산했으며 방위·경사·인버터 손실은 반영하지 않았습니다.",
  },
  ZERO_OR_MISSING_DAYS: {
    label: "0·누락일 포함",
    text: "계산 기간에 발전량 0인 날이나 데이터가 없는 날이 있습니다(원인 미확인).",
  },
  OUT_OF_SCOPE: {
    label: "데이터 범위 밖",
    text: "제공 데이터에 없는 항목이거나 데이터 기간(2023.11.01~2026.08.31) 밖입니다.",
  },
};

// 단위별 표시 자릿수. 원래 값은 상세 보기(JSON)에 그대로 둡니다.
const DIGITS = {
  kWh: 0, kW: 0, "%": 1, 원: 0, "원/kWh": 2, "MJ/m2": 1, hr: 1, mm: 1,
  "°C": 1, 일: 0, 건: 0, "kWh/MJ": 2, "kWh/kW/MJ": 3, 배: 1,
};
const ATTACHED = new Set(["%", "°C"]); // 숫자에 붙여 쓰는 단위

export function formatValue(value, unit) {
  const d = DIGITS[unit] ?? 2;
  const n = Number(value).toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
  if (!unit) return n;
  return ATTACHED.has(unit) ? `${n}${unit}` : `${n} ${unit}`;
}

// "2025-02-01" → "2025.02.01"
export function formatDate(iso) {
  return iso ? String(iso).slice(0, 10).replaceAll("-", ".") : "";
}

export function formatPeriod(start, end) {
  if (!start && !end) return "";
  if (start === end) return formatDate(start);
  return `${formatDate(start)} ~ ${formatDate(end)}`;
}

export function isVerified(answer) {
  const v = answer?.validation ?? {};
  return v.schema_ok === true && v.figures_traceable === true && v.caveats_applied === true;
}
