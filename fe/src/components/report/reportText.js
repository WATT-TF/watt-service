// 운영보고서 화면 글자 도우미. 날짜·알림 유형을 글자로만 바꾸고 숫자는 만들지 않는다.

// "2025-04-17" → "04.17"
export const md = (d) => d.slice(5).replace("-", ".");

// 알림 기간: 하루면 "04.17 (목)"(요일은 그날 일별 행 값), 여러 날이면 "04.15 ~ 04.20"
export function alertDate(a, byDate = {}) {
  if (a.start !== a.end) return `${md(a.start)} ~ ${md(a.end)}`;
  const wd = byDate[a.start]?.weekday;
  return wd ? `${md(a.start)} (${wd})` : md(a.start);
}

// 칩에 쓰는 짧은 유형 이름
const SHORT = { MISSING_ROW: "행 누락", ZERO_GEN: "0 기록", LOW_EFFICIENCY: "효율 저하일", UNIT_CORRECTED: "단위 보정", CAPACITY_CHANGE: "용량 변경" };
export const shortType = (a) => SHORT[a.type] ?? a.type_label;

// 확인사항 상세의 "사실 확인" 칸(시안 ③). 원인은 쓰지 않는다.
const FACT = { MISSING_ROW: "기록 없음", ZERO_GEN: "0 kWh 기록", LOW_EFFICIENCY: "효율 저하일 탐지(원인 미확인)" };
export const factText = (a) => FACT[a.type] ?? a.type_label;

// 보고서 기간 짧은 표기: 주간 "2025.04.14 - 04.20", 월간 "2025년 04월"
export function periodShort(kind, p) {
  if (!p) return "";
  if (kind === "monthly") return `${p.start.slice(0, 4)}년 ${p.start.slice(5, 7)}월`;
  const s = p.start.replaceAll("-", ".");
  return p.start.slice(0, 4) === p.end.slice(0, 4) ? `${s} - ${md(p.end)}` : `${s} - ${p.end.replaceAll("-", ".")}`;
}
