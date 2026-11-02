// 운영보고서 기간 규칙(BE 전달 자료 2-2): 주간 = 월요일 시작 7일, 월간 = 1일 시작 달력 월.
// 자료 기준(공개 상한)까지 끝난 기간만 만들 수 있다. 여기서는 날짜만 다루고 숫자는 계산하지 않는다.
import { addDays, ymd } from "./dataDates.js";
import { DATA_MAX, DATA_MIN } from "./facilities.js";

const parse = (s) => new Date(`${s}T00:00:00Z`);
const WEEKDAY = ["일", "월", "화", "수", "목", "금", "토"];
const dow = (day) => parse(day).getUTCDay();

export const REPORT_KINDS = [
  { kind: "weekly", tab: "주간 팀내", name: "주간 운영보고서", unit: "주" },
  { kind: "monthly", tab: "월간 운영진", name: "월간 운영보고서", unit: "달" },
];
export const reportKind = (kind) => REPORT_KINDS.find((k) => k.kind === kind) ?? { kind, tab: "운영보고서", name: "운영보고서", unit: "기간" };

// 고른 날짜가 든 기간의 시작일(주간은 그 주 월요일, 월간은 그달 1일)
export function snapStart(kind, day) {
  return kind === "weekly" ? addDays(day, -((dow(day) + 6) % 7)) : `${day.slice(0, 7)}-01`;
}

export function shiftStart(kind, start, n) {
  if (kind === "weekly") return addDays(start, 7 * n);
  const d = parse(start);
  return ymd(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1)));
}

export function periodOf(kind, start) {
  return { start, end: kind === "weekly" ? addDays(start, 6) : addDays(shiftStart("monthly", start, 1), -1) };
}

// 데이터 기간 안 첫 완결 기간(주간 2023-11-06, 월간 2023-11-01)
export function firstStart(kind) {
  const s = snapStart(kind, DATA_MIN);
  return s < DATA_MIN ? shiftStart(kind, s, 1) : s;
}

// 자료 기준까지 끝난 마지막 기간의 시작일
export function latestStart(kind, publicUntil) {
  const until = publicUntil < DATA_MAX ? publicUntil : DATA_MAX;
  const s = snapStart(kind, until);
  return periodOf(kind, s).end <= until ? s : shiftStart(kind, s, -1);
}

// 만들 수 있으면 null. 아니면 be 가 422 로 거절할 이유와 같은 갈래로 돌려준다.
export function periodProblem(kind, start, publicUntil) {
  if (!start || snapStart(kind, start) !== start) return "period_invalid";
  const { end } = periodOf(kind, start);
  if (start < DATA_MIN || end > DATA_MAX) return "out_of_range";
  if (end > publicUntil) return "period_incomplete";
  return null;
}

// 비교 기간(보고서 본문 comparisons 의 기간과 같은 규칙). 시작이 데이터 기간 앞이면 outside.
export function comparePeriods(kind, start) {
  const rows = kind === "weekly" ? [["prev_week", "전주", -1]] : [["prev_month", "전월", -1], ["prev_year_month", "전년 동월", -12]];
  return rows.map(([key, label, n]) => {
    const p = periodOf(kind, shiftStart(kind, start, n));
    return { key, label, ...p, outside: p.start < DATA_MIN };
  });
}

const dot = (d) => d.replaceAll("-", ".");
export const dayLabel = (d) => `${dot(d)}(${WEEKDAY[dow(d)]})`;
// "2025.04.14 ~ 2025.04.20" / 요일을 붙이면 "2025.04.14(월) ~ 2025.04.20(일)"
export const rangeLabel = ({ start, end }, withDay = false) => (withDay ? `${dayLabel(start)} ~ ${dayLabel(end)}` : `${dot(start)} ~ ${dot(end)}`);

export const SECTION_LABEL = { daily: "일별실적", facility: "설비별실적" };
