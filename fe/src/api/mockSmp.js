// SMP 현황 목업. 숫자는 모두 가짜 값이다(제공 자료와 무관, 저장소 규칙 5번).
// 모양은 docs/guides/운영보고서_BE전달/contract/smp_overview_fake.json(README 9-3)을 따른다.
// 목업 서버 역할이라 평균·최고·최저·월별·전년 비교를 여기서 만든다(화면 코드는 계산하지 않는다).
import { addDays, lastCompleteMonth } from "../lib/dataDates.js";
import { ApiError } from "./client.js";
import { DATA_MIN } from "../lib/facilities.js";

const COLUMNS = {
  weekday_avg: "SMP_주간평균_07to18",
  kpx_weighted: "SMP_일가중평균_KPX",
  simple_avg: "SMP_단순평균",
  max: "SMP_최대",
  min: "SMP_최소",
};
const OFFSET = { weekday_avg: 0, kpx_weighted: -8, simple_avg: -10, max: 42, min: -36 };
const BASIS = { smp_column: "SMP_주간평균_07to18", label: "추정 정산액 · 일별 발전량 × 주간평균 SMP(07~18시)의 합" };

const r2 = (v) => Math.round(v * 100) / 100;
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
const yearBack = (day) => `${Number(day.slice(0, 4)) - 1}${day.slice(4)}`.replace(/-02-29$/, "-02-28");

const monthStart = (day) => `${day.slice(0, 7)}-01`;
const monthEnd = (month) => addDays(`${nextMonth(month)}-01`, -1);
function nextMonth(month) {
  const y = Number(month.slice(0, 4));
  const m = Number(month.slice(5, 7));
  return m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, "0")}`;
}

// be 기본 기간과 같은 규칙: 둘 다 생략 = 최근 완료월(끝난 달이 자료 시작 전이면 그 달 1일 ~ 공개 상한),
// 끝만 주면 그 달 1일부터, 시작만 주면 공개 상한까지.
function defaultPeriod(start, end, publicUntil) {
  if (end) return { start: start || monthStart(end), end };
  if (start) return { start, end: publicUntil };
  const full = lastCompleteMonth(publicUntil, DATA_MIN);
  return full.end < DATA_MIN ? { start: monthStart(publicUntil), end: publicUntil } : { start: monthStart(full.end), end: full.end };
}

// 날짜마다 같은 가짜 값(계절 곡선 + 날짜별 흔들림)
function fakeValue(day, kind) {
  const t = Date.parse(`${day}T00:00:00Z`) / 86_400_000;
  const seed = [...day].reduce((a, c) => a + c.charCodeAt(0), 0) % 13;
  return r2(118 + 22 * Math.sin(t / 58) + seed + OFFSET[kind]);
}

function series(start, end, kind, publicUntil) {
  const out = [];
  for (let d = start < DATA_MIN ? DATA_MIN : start; d <= end && d <= publicUntil; d = addDays(d, 1)) out.push({ date: d, value: fakeValue(d, kind) });
  return out;
}

function extreme(days, pick) {
  const target = pick(...days.map((d) => d.value));
  const hits = days.filter((d) => d.value === target);
  return { value: target, date: hits[0].date, tie: hits.length > 1 };
}

// 전월 대비는 그 달과 앞 달이 모두 조회 기간 안에 한 달 전체로 들어올 때만(be 와 같다)
function monthly(days, first, last) {
  const groups = new Map();
  for (const d of days) groups.set(d.date.slice(0, 7), [...(groups.get(d.date.slice(0, 7)) ?? []), d.value]);
  const means = new Map([...groups].map(([month, vs]) => [month, mean(vs)]));
  const whole = (month) => first <= `${month}-01` && monthEnd(month) <= last;
  return [...groups].map(([month, vs]) => {
    const before = [...means.keys()].find((k) => nextMonth(k) === month);
    const prev = before && whole(month) && whole(before) ? means.get(before) : null;
    return { month, mean: means.get(month), max: Math.max(...vs), min: Math.min(...vs), observed_days: vs.length,
      change_pct: prev == null ? null : ((means.get(month) - prev) / prev) * 100 };
  });
}

const ranked = (days, high) => [...days].sort((a, b) => (high ? b.value - a.value : a.value - b.value) || a.date.localeCompare(b.date))
  .slice(0, 5).map((d, i) => ({ rank: i + 1, ...d }));

export function mockSmpOverview({ smpKind = "weekday_avg", start, end, publicUntil = "2026-08-31" }) {
  const { start: first, end: last } = defaultPeriod(start, end, publicUntil);
  // be 와 같은 거절 순서: 범위 밖(공개 상한 뒤·자료 시작 전) → 시작 > 끝
  if ((first > last ? first : last) > publicUntil) throw new ApiError(422, "out_of_range", `공개 상한 ${publicUntil} 뒤 날짜`);
  if (first < DATA_MIN) throw new ApiError(422, "out_of_range", `제공 데이터 시작 ${DATA_MIN} 전 날짜: ${first}`);
  if (first > last) throw new ApiError(422, "bad_period", `시작 ${first}이 끝 ${last}보다 늦음`);
  const days = series(first, last, smpKind, publicUntil);
  const prevStart = yearBack(first);
  const prevEnd = monthEnd(last.slice(0, 7)) === last ? monthEnd(yearBack(last).slice(0, 7)) : yearBack(last); // 말일이면 전년 말일(윤년 2/29)
  const prev = series(prevStart, prevEnd, smpKind, publicUntil);
  const span = (Date.parse(prevEnd) - Date.parse(prevStart)) / 86_400_000 + 1;
  const curMean = days.length ? mean(days.map((d) => d.value)) : null;
  const prevMean = prev.length ? mean(prev.map((d) => d.value)) : null;
  const yoyReason = !prev.length ? "no_prev" : !days.length ? "no_current" : prev.length < span ? "prev_incomplete" : null;
  const source = { mode: "normal", replay_generation: null, load_id: "mock", public_until: publicUntil, cap_applied: true };
  return {
    data_basis: { mode: "normal", as_of_date: addDays(publicUntil, 1), public_until: publicUntil, replay_generation: null },
    calc_version: "smp-v1",
    request: { smp_kind: smpKind, column: COLUMNS[smpKind], start: first, end: last, facility_ids: null },
    status: days.length ? "ok" : "no_data",
    reason: days.length ? null : "no_row",
    unit: "원/kWh",
    summary: days.length ? { mean: curMean, high: extreme(days, Math.max), low: extreme(days, Math.min), observed_days: days.length,
      missing_days: (Date.parse(last) - Date.parse(first)) / 86_400_000 + 1 - days.length } : null,
    yoy: { status: yoyReason ? "no_data" : "ok", reason: yoyReason, start: prevStart, end: prevEnd, observed_days: prev.length,
      mean: yoyReason ? null : prevMean, change_pct: yoyReason ? null : ((curMean - prevMean) / prevMean) * 100 },
    daily: days,
    prev_daily: prev,
    monthly: monthly(days, first, last),
    top5: ranked(days, true),
    bottom5: ranked(days, false),
    hourly: days.length ? Array.from({ length: 24 }, (_, i) => ({ hour: i + 1, mean: r2(92 + (i >= 6 && i <= 18 ? 30 : 0) + (i % 5)), days: days.length })) : [],
    settlement: { status: days.length ? "ok" : "no_data", total_won: days.length ? days.reduce((a, d) => a + fakeValue(d.date, "weekday_avg") * 31_500, 0) : null,
      facility_ids: null, observed_days: days.length, smp_missing_days: 0, blank_generation_rows: 0, settlement_basis: BASIS },
    source,
  };
}
