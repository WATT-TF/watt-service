// 알림 목업(A1 요약·A2 목록·A3 상세). 숫자·날짜는 모두 가짜 값이다(제공 자료와 무관, 저장소 규칙 5번).
// 모양은 be routes_alarms.py 응답과 data/evidence/ALERT_API.md 8·10절을 따른다.
// 목업 서버 역할이라 구간 합계·건수를 여기서 만든다(화면 코드는 계산하지 않는다).
import { addDays } from "../lib/dataDates.js";
import { FACILITIES, FACILITY_NAMES } from "../lib/facilities.js";
import { ApiError } from "./client.js";

const PUBLIC_UNTIL = "2026-08-31";
const BASIS = { mode: "normal", as_of_date: "2026-09-01", public_until: PUBLIC_UNTIL, latest_data_dates: null, replay_generation: null };
const SCOPE = { source: "db", cap_applied: true, data_until: PUBLIC_UNTIL, load_id: "mock", replay_generation: null };
const GENERATED_AT = "2026-10-21T06:38:00Z";

// 유형 코드 → [표시 이름, 등급]. be 는 유형 목록을 고정하지 않는다(데이터 쪽 이름 그대로).
const TYPES = {
  MISSING_ROW: ["발전량 행 누락", "확인 요청"],
  ZERO_GEN: ["발전량 0 기록", "확인 요청"],
  LOW_EFFICIENCY: ["효율 저하일", "확인 요청"],
  SOURCE_MISMATCH: ["일별 실적 API와 값 다름", "확인 요청"],
  UNIT_CORRECTED: ["단위 보정 구간", "정보"],
  CAPACITY_CHANGE: ["설비용량 기록값 변경", "정보"],
};
const NOTES = { SOURCE_MISMATCH: "저장 근거 기준 불일치 · 최신 재확인 미실시" };

// [유형, 설비, 시작, 끝]. SOURCE_MISMATCH 는 화면이 거르는지 확인하려고 넣었다.
const SEED = [
  ["ZERO_GEN", "SB-PV01", "2026-08-30", "2026-08-31"],
  ["MISSING_ROW", "BR-PV04", "2025-05-20", "2025-05-21"],
  ["ZERO_GEN", "BR-PV05", "2025-10-14", "2025-10-14"],
  ["LOW_EFFICIENCY", "BR-PV03", "2025-03-18", "2025-03-18"],
  ["SOURCE_MISMATCH", "BR-PV04", "2025-07-08", "2025-07-08"],
  ["SOURCE_MISMATCH", "SB-PV02", "2025-02-11", "2025-02-12"],
  ["UNIT_CORRECTED", "BR-PV01", "2025-01-01", "2025-06-30"],
  ["UNIT_CORRECTED", "SB-PV02", "2025-01-01", "2025-06-30"],
  ["CAPACITY_CHANGE", "BR-PV05", "2025-02-01", "2025-02-01"],
  ["LOW_EFFICIENCY", "SB-PV02", "2024-11-05", "2024-11-06"],
  ["MISSING_ROW", "SB-PV02", "2024-09-03", "2024-09-03"],
  ["ZERO_GEN", "BR-PV01", "2024-06-11", "2024-06-12"],
  ["CAPACITY_CHANGE", "SB-PV02", "2024-03-01", "2024-03-01"],
];

const span = (start, end) => {
  const out = [];
  for (let d = start; d <= end; d = addDays(d, 1)) out.push(d);
  return out;
};
const seedOf = (s) => [...s].reduce((a, c) => a + c.charCodeAt(0), 0);
const fakeKwh = (fid, date) => Math.round((3200 + (seedOf(fid + date) % 900) * 3.7) * 1000) / 1000;
const fakeCapacity = (fid) => 1500 + (seedOf(fid) % 6) * 250;
const dataStart = (fid) => (["BR-PV06", "BR-PV07"].includes(fid) ? "2026-04-01" : "2023-11-01");

function makeAlarm([type, fid, start, end]) {
  const [label, level] = TYPES[type];
  // 단위 보정 구간은 기간 안 모든 날이 알림 날짜는 아니다(ALERT_API.md 8절 affected_dates)
  const dates = span(start, end).filter((d, i) => type !== "UNIT_CORRECTED" || i !== 40);
  return {
    id: `${type}-${fid}-${start}`,
    type,
    type_label: label,
    level,
    facility_id: fid,
    facility_name: FACILITY_NAMES[fid] ?? null,
    period: { start, end },
    affected_days: dates.length,
    end_confirmed: type === "CAPACITY_CHANGE" || end < PUBLIC_UNTIL,
    detected_at: GENERATED_AT,
    detection_basis: "evidence_build",
    updated_at: null,
    dates,
  };
}
const ALARMS = SEED.map(makeAlarm);
const strip = (alarm) => Object.fromEntries(Object.entries(alarm).filter(([k]) => k !== "dates"));

// 알림 날짜의 제공 01 상태(목업 규칙)
function providedOn(alarm, date) {
  const capacity = fakeCapacity(alarm.facility_id);
  if (alarm.dates.includes(date)) {
    if (alarm.type === "MISSING_ROW") return { status: "행 없음", generation_kwh: null, capacity_kw: null };
    if (alarm.type === "ZERO_GEN") return { status: "0값", generation_kwh: 0, capacity_kw: capacity };
  }
  if (date < dataStart(alarm.facility_id)) return { status: "설비 기간 밖", generation_kwh: null, capacity_kw: null };
  return { status: "값 있음", generation_kwh: fakeKwh(alarm.facility_id, date), capacity_kw: capacity };
}

function segment(alarm, name, label, start, end) {
  const days = span(start, end).map((date) => {
    const p = providedOn(alarm, date);
    return { date, in_alert: name === "event" ? alarm.dates.includes(date) : null, in_facility_period: p.status !== "설비 기간 밖", ...p, unit_corrected: false };
  });
  const inPeriod = days.filter((d) => d.in_facility_period);
  const valued = inPeriod.filter((d) => d.generation_kwh != null);
  const counts = {};
  days.forEach((d) => { counts[d.status] = (counts[d.status] ?? 0) + 1; });
  const complete = inPeriod.length > 0 && valued.length === inPeriod.length;
  return {
    name, label, start, end, calendar_days: days.length, expected_days: inPeriod.length, valid_days: valued.length, status_counts: counts,
    sum_kwh: valued.length ? Math.round(valued.reduce((a, d) => a + d.generation_kwh, 0) * 1000) / 1000 : null,
    sum_complete: complete,
    not_comparable_reason: valued.length === 0 ? "구간에 값이 있는 날이 없음" : complete ? null : "기대 일수 중 값이 없는 날이 있음",
    days,
  };
}

function lowEfficiency(alarm) {
  const daily = alarm.dates.map((date, i) => {
    const baseline = (81 + (seedOf(date) % 7)) / 100;
    const ratio = Math.round((0.52 - i * 0.03) * 10000) / 10000;
    return {
      date, efficiency: Math.round(baseline * ratio * 1e6) / 1e6, baseline, ratio, comparison_days: 14, comparison_zero_days: 0,
      comparison_start: addDays(date, -58), comparison_end: addDays(date, -2), cloud: 1.2, rain_mm: 0, irradiance_mj: 18.4,
    };
  });
  const low = daily.reduce((a, b) => (b.ratio < a.ratio ? b : a));
  return {
    rule_version: "v1", representative_ratio: low.ratio, representative_date: low.date, data_caveats: [],
    prior_alerts: [], same_day_facilities: alarm.facility_id === "SB-PV02" ? ["BR-PV04"] : [], daily,
    comparison_text: "같은 설비 직전 60일 맑은 날 효율 중앙값과 비교한 값입니다(목업).",
  };
}

const FACTS = {
  MISSING_ROW: (a, span_) => `${a.facility_id}의 ${span_} 발전량 행이 제공 데이터에 없습니다(${a.affected_days}일, 목업).`,
  ZERO_GEN: (a, span_) => `${a.facility_id}의 ${span_} 발전량이 0 kWh로 기록되어 있습니다(${a.affected_days}일, 목업).`,
  LOW_EFFICIENCY: (a, span_) => `${a.facility_id}의 ${span_} 맑은 날 효율이 직전 기준값의 60% 이하입니다(목업).`,
  UNIT_CORRECTED: (a, span_) => `${a.facility_id}의 ${span_} 발전량은 단위를 맞춘 값입니다(목업).`,
  CAPACITY_CHANGE: (a) => `${a.facility_id}의 설비용량 기록값이 ${a.period.start}에 바뀌었습니다(목업).`,
  SOURCE_MISMATCH: (a, span_) => `${a.facility_id}의 ${span_} 값이 일별 실적 API와 다릅니다(목업).`,
};

function detailOf(alarm) {
  const { start, end } = alarm.period;
  const n = Math.min(31, alarm.dates.length);
  const daily = alarm.dates.map((date) => ({ date, provided: providedOn(alarm, date), evidence_text: null, summary_text: null }));
  const counts = {};
  daily.forEach((d) => { counts[d.provided.status] = (counts[d.provided.status] ?? 0) + 1; });
  const peers = FACILITIES.map((f) => f.id);
  const peerDates = alarm.dates.slice(0, 31);
  const label = start === end ? start : `${start}~${end}`;
  return {
    data_basis: BASIS,
    data_scope: SCOPE,
    alarm: strip(alarm),
    note: NOTES[alarm.type] ?? null,
    facility: { id: alarm.facility_id, name: alarm.facility_name },
    affected_dates: alarm.dates,
    summary: { affected_days: alarm.affected_days, provided_status_counts: counts, cause_status: "원인 미확인" },
    observed_fact: FACTS[alarm.type](alarm, label),
    comparison_text: null,
    next_action: null,
    detail: alarm.type === "LOW_EFFICIENCY" ? lowEfficiency(alarm) : {},
    daily,
    sources: [],
    limitations: [],
    comparisons: {
      before_after: {
        window_days: 7,
        segments: [segment(alarm, "before", "이전", addDays(start, -7), addDays(start, -1)), segment(alarm, "event", "사건", start, end),
          ...(end < PUBLIC_UNTIL ? [segment(alarm, "after", "이후", addDays(end, 1), [addDays(end, 7), PUBLIC_UNTIL].sort()[0])] : [])],
        limitations: ["값은 제공 01 기준이며 API 값은 쓰지 않음", "구간 합계는 값이 있는 날(값 있음·0값)만 더한 값이며 행 없음·값 결측일은 0으로 보지 않음", "기간 비교는 원인 판정이 아님"],
      },
      previous_same_length: { window_days: n, segment: segment(alarm, "before", "이전", addDays(start, -n), addDays(start, -1)) },
      peers_same_day: {
        alert_facility_id: alarm.facility_id,
        dates: peerDates,
        by_date: peerDates.map((date) => {
          const by = {};
          peers.forEach((fid) => {
            const s = fid === alarm.facility_id ? providedOn(alarm, date).status : date < dataStart(fid) ? "설비 기간 밖" : "값 있음";
            (by[s] ??= []).push(fid);
          });
          return { date, facilities_by_status: by };
        }),
        limitations: ["같은 날짜에 다른 설비에도 행 없음·0값이 있어도 공통 원인이라고 판정하지 않음", "설비 기간 밖은 그 설비의 데이터 대상 기간이 아니라는 뜻이며 누락이 아님"],
      },
    },
    recheck: null,
    build_id: "mock",
    schema_version: "mock",
  };
}

// be 와 같은 필터 규칙: 유형(반복)·등급·설비(반복)·기간(발생 기간과 하루라도 겹치면 포함)
function matching({ type, level, facility_id: fids, start, end }) {
  const types = type ?? [];
  const known = new Set(ALARMS.map((a) => a.type));
  const unknown = types.filter((t) => !known.has(t));
  if (unknown.length) throw new ApiError(422, "bad_request", `현재 적재에 없는 알림 유형: ${unknown.join(", ")}`);
  if ((start && start > PUBLIC_UNTIL) || (end && end > PUBLIC_UNTIL)) throw new ApiError(422, "out_of_range", `공개 상한(${PUBLIC_UNTIL}) 뒤 기간입니다`);
  return ALARMS.filter((a) => (!types.length || types.includes(a.type))
    && (!level || a.level === level)
    && (!fids?.length || fids.includes(a.facility_id))
    && (!start || a.period.end >= start)
    && (!end || a.period.start <= end));
}

export const mockAlarms = {
  summary(filter) {
    const rows = matching(filter);
    const count = (key) => rows.reduce((m, a) => (a[key] ? { ...m, [a[key]]: (m[a[key]] ?? 0) + 1 } : m), {});
    const byFacility = Object.entries(count("facility_id")).sort((x, y) => y[1] - x[1] || x[0].localeCompare(y[0]));
    return {
      data_basis: BASIS, data_scope: SCOPE, total: rows.length, by_type: count("type"), by_level: count("level"),
      top_facility: byFacility.length ? { facility_id: byFacility[0][0], count: byFacility[0][1] } : null,
    };
  },
  list({ page = 1, size = 10, ...filter }) {
    const rows = matching(filter).sort((x, y) => y.period.end.localeCompare(x.period.end) || y.period.start.localeCompare(x.period.start) || x.id.localeCompare(y.id));
    return { data_basis: BASIS, data_scope: SCOPE, items: rows.slice((page - 1) * size, page * size).map(strip), page, size, total: rows.length, total_all: ALARMS.length };
  },
  get(id) {
    const alarm = ALARMS.find((a) => a.id === id);
    if (!alarm) throw new ApiError(404, "not_found", "알림 없음");
    return detailOf(alarm);
  },
};
