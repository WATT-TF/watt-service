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

// 제공 파일 번호 → 공개 기관(README 원천 표, 11 가이드라인 기관명). 04는 01·02·03을 합친 표라 따로 적지 않는다.
const AGENCY = { "00": "한국중부발전", "01": "한국중부발전", "02": "기상청", "03": "한국전력거래소" };

// 보고용 문구(용어집 3절 가정 사용자의 "경영진 보고용 수치 준비"): 요약 3문장 + 자료 기준·출처 + 유의사항.
// 본문 문장을 잇기만 한다(숫자를 만들지 않음). 유의사항(limits.caveats)은 빼는 선택지를 두지 않는다(v2.1 9-5).
export function briefText(body, kind, name, basis) {
  const nos = body.sources.files.map((f) => f.file.slice(0, 2));
  const agencies = [...new Set(nos.map((n) => AGENCY[n]).filter(Boolean))];
  return [
    `[${name}] ${periodShort(kind, body.period)} · 대상 설비 ${body.facilities.label}`,
    ...body.summary_sentences.map((s, i) => `${i + 1}. ${s}`),
    `자료 기준 ${basis.until ?? "—"}(${basis.mode === "replay" ? "리플레이" : "일반"}) · 출처 제공 데이터 ${nos.join("·")}(${agencies.join("·")} 공개 데이터 기반)`,
    ...body.limits.caveats.map((c) => `※ ${c.text}`),
  ].join("\n");
}
