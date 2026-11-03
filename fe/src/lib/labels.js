// 보령 태양광 PoC 화면 UI 키트 — 표시 라벨과 숫자·날짜 형식 (v1.0)
// 06 답변 스키마의 값을 화면 문구로 옮길 때 이 표를 그대로 씁니다.
import { formatDateTime } from "./dates.js";

// 칩 글자는 V0 와이어프레임(Answer NOTE F)을 따른다.
export const STATUS_LABEL = {
  answered: { label: "답변 완료", chip: "poc-chip--answered", icon: "CircleCheck" },
  partial: { label: "부분 답변", chip: "poc-chip--partial", icon: "CircleAlert" },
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

// figures.value 는 반올림하지 않는다(Answer NOTE K). 천 단위 쉼표만 넣고 자릿수는 그대로 둔다.
export function formatRaw(value) {
  if (value == null) return "–";
  return Number(value).toLocaleString("ko-KR", { maximumFractionDigits: 20 });
}

// 답변 수치 표시(팀 규칙: 소수점 3자리). 정수는 그대로, 소수는 3자리로 맞춘다. 원본 값은 바꾸지 않고
// 화면 글자만 바꾸므로 원본은 title 등으로 함께 보인다(formatRaw).
export function formatFigure(value) {
  if (value == null) return "–";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return Number.isInteger(n) ? n.toLocaleString("ko-KR") : n.toLocaleString("ko-KR", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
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

// 응답 [n]초 · 재시도 [n]회 (meta.latency_ms · retry_count, 없으면 "–")
export function metaText(meta = {}) {
  const sec = meta.latency_ms != null ? `${(meta.latency_ms / 1000).toFixed(1)}초` : "–";
  return `응답 ${sec} · 재시도 ${meta.retry_count ?? "–"}회`;
}

// 보관함 문서 구분(DOCUS): 질문 스크랩 · 월간 보고서
export function docKindLabel(doc) {
  if (doc.format === "scrap") return "질문 스크랩";
  if (doc.report_kind === "monthly") return "월간 보고서";
  return "보고서";
}

// 문서 머리: "생성 일시 [YYYY.MM.DD HH:mm] · 자료 기준 ~[public_until] [· 모의 수집]" (02 6절)
export function docStamp(doc) {
  const basis = doc.data_basis ?? {};
  const until = basis.public_until ?? doc.data_scope?.data_until;
  return `생성 일시 ${formatDateTime(doc.created_at)} · 자료 기준 ~${until}${basis.mode === "replay" ? " · 모의 수집" : ""}`;
}

// 검증 로그 결과(LOGS): L2·L3 result 코드 → 필터·칩 글자
export const RESULT_LABEL = {
  pass: { label: "통과", chip: "poc-chip--answered" },
  retry_pass: { label: "재시도 후 통과", chip: "poc-chip--partial" },
  blocked: { label: "차단", chip: "poc-chip--failed" },
  refused: { label: "범위 밖 거절", chip: "poc-chip--refused" },
  failed: { label: "시스템 오류", chip: "poc-chip--failed" },
};

// 시스템 오류 구분(02 4-2): 시간 초과 / 그 밖의 오류
export const ERROR_TEXT = {
  timeout: "시간 초과(timeout)",
  llm_unavailable: "모델 연결 실패(llm_unavailable)",
  other_error: "그 밖의 오류(other_error)",
};
