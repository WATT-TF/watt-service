// 운영보고서 목업(D4 생성·D1 목록·D2 보기). 본문은 계약 v1.0(BE 전달 자료 contract/) 모양을 줄인 것이고 숫자는 모두 가짜 값이다.
// 기간 검사는 be 요청 검증(2-2·2-3)과 같은 갈래로 422 를 낸다.
import { ApiError } from "./client.js";
import { mockFacilities } from "./mockHome.js";
import { comparePeriods, periodOf, periodProblem } from "../lib/reportPeriods.js";

const ALWAYS = ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"];
const OPTIONAL = { weekly: ["daily", "facility"], monthly: ["facility"] };
const PROBLEM_TEXT = {
  period_invalid: "주간은 월요일, 월간은 1일에 시작해야 함",
  out_of_range: "데이터 기간 밖",
  period_incomplete: "공개 상한까지 끝나지 않은 기간",
};

const num = (display, unit, value = null) => ({ value, unit, display, display_unit: unit, ...(value == null ? { reason: "목업 가짜 값" } : {}) });
const cmp = (to, display, unit, change) => ({ to, basis: "total", facility_basis: "all", current: num("—", unit), value: num(display, unit), change: num(change > 0 ? `+${change.toFixed(2)}` : `−${Math.abs(change).toFixed(2)}`, "%", change) });

// 계약 kpis 와 같은 키·모양(주간 6칸 = 시안 ②, 월간 6칸 = 시안 ④). 숫자는 모두 가짜 값.
function fakeKpis(weekly) {
  const alerts = { key: "alerts", label: "확인 요청", label_note: "정보 알림은 따로 셈", value: num("1", "건", 1), secondary: { label: "정보", value: num("6", "건", 6) }, compare: [] };
  const cf = { key: "capacity_factor", label: "평균 이용률", label_note: "설비-일 단순평균", value: num("12.34", "%"), compare: [cmp(weekly ? "prev_week" : "prev_month", "13.45", "%", -1.11)] };
  if (weekly) {
    return [
      { key: "generation", label: "주간 발전량", label_note: null, value: num("123.456", "MWh"), compare: [cmp("prev_week", "111.111", "MWh", 11.11)] },
      { key: "daily_mean_generation", label: "일평균 발전량", label_note: "날짜별 설비 합계의 평균", value: num("17.637", "MWh"), compare: [cmp("prev_week", "15.873", "MWh", 11.11)] },
      cf,
      { key: "settlement", label: "추정 정산액", label_note: "주간 SMP 기준 근사", value: num("12,345,678", "원"), compare: [cmp("prev_week", "11,111,111", "원", 11.11)] },
      alerts,
      { key: "missing_rows", label: "행 누락", label_note: "0 기록과 구분", value: num("1", "설비·일", 1), compare: [] },
    ];
  }
  return [
    { key: "generation", label: "월간 발전량", label_note: null, value: num("555.555", "MWh"), compare: [cmp("prev_month", "500.000", "MWh", 11.11)] },
    { key: "ytd_generation", label: "연 누계 발전량", label_note: null, value: num("2,222.222", "MWh"), compare: [cmp("prev_year_ytd", "2,000.000", "MWh", 11.11)] },
    cf,
    { key: "settlement", label: "추정 정산액", label_note: "주간 SMP 기준 근사", value: num("6,666.6", "만 원"), compare: [cmp("prev_month", "6,000.0", "만 원", 11.11)] },
    { key: "smp_daytime_mean", label: "SMP 주간평균의 월평균", label_note: "날짜별 단순평균", value: num("111.11", "원/kWh"), compare: [cmp("prev_month", "100.00", "원/kWh", 11.11)] },
    alerts,
  ];
}

function fakeBody({ kind, period, ids, picked, sections, basis, generatedAt }) {
  const weekly = kind === "weekly";
  const label = weekly ? `${period.start.replaceAll("-", ".")}(월)~${period.end.slice(5).replace("-", ".")}(일)` : `${period.start.slice(0, 4)}년 ${Number(period.start.slice(5, 7))}월`;
  return {
    schema_version: "1.0",
    kind,
    title: `보령·신보령 태양광 ${weekly ? "주간 운영보고서" : "월간 운영실적"} — ${label} [목업 · 가짜 값]`,
    period: { ...period, days: weekly ? 7 : Number(period.end.slice(8)) },
    comparisons: [
      ...comparePeriods(kind, period.start).map(({ key, label: l, start, end, outside }) => ({
        key, label: l, start, end, days: null, available: !outside, reason: outside ? "비교 기간 일부가 데이터 기간 밖" : null, common_facility_ids: null,
      })),
      ...(weekly ? [] : [{ key: "prev_year_ytd", label: "전년 동일 누계", start: null, end: null, days: null, available: true, reason: null, common_facility_ids: null }]),
    ],
    facilities: { rule: "first_record_on_or_before_end", ids, count: ids.length, label: picked ? `${ids.length}기(선택)` : `${ids.length}기(종료일까지 기록 확인)` },
    sections: { included: sections, excluded: OPTIONAL[kind].filter((s) => !sections.includes(s)), always: ALWAYS },
    basis: { mode: basis.mode, data_until: basis.publicUntil, generated_at: generatedAt, alerts: { source: "replay", load_id: null, replay_generation: basis.replayGeneration, external_data: false } },
    summary_sentences: [
      `${weekly ? "이번 주" : "이번 달"} 발전량은 123.456 MWh로 ${weekly ? "전주" : "전월"}보다 1.23% 증가했습니다(목업).`,
      `추정 정산액(주간 SMP 기준 근사)은 ${weekly ? "12,345,678원" : "6,666.6만 원"}으로 2.34% 증가했습니다(목업).`,
      "확인 요청 1건이 있으며, 원인은 제공 데이터로 확인할 수 없습니다(목업).",
    ],
    kpis: fakeKpis(weekly),
  };
}

// 요청 → 저장 문서. basis = mockStatus() 결과(일반·리플레이 목업).
export function mockReportDoc(req, basis, { isAuto = false, createdAt = new Date() } = {}) {
  const kind = req.report_kind;
  if (!OPTIONAL[kind]) throw new ApiError(422, "period_invalid", "report_kind 는 weekly·monthly");
  const problem = periodProblem(kind, req.period_start, basis.publicUntil);
  if (problem) throw new ApiError(422, problem, PROBLEM_TEXT[problem]);
  const period = periodOf(kind, req.period_start);
  const all = mockFacilities(period.end).map((f) => f.id);
  const ids = req.facility_ids?.length ? all.filter((id) => req.facility_ids.includes(id)) : all;
  const sections = (req.sections ?? OPTIONAL[kind]).filter((s) => OPTIONAL[kind].includes(s));
  const body = fakeBody({ kind, period, ids, picked: Boolean(req.facility_ids?.length), sections, basis, generatedAt: createdAt.toISOString() });
  return {
    category: "report",
    format: "report",
    report_kind: kind,
    is_auto: isAuto,
    title: body.title,
    source: { type: "report", report_key: `mock-${kind}-${period.start}` },
    data_basis: { mode: basis.mode, as_of_date: basis.asOfDate, public_until: basis.publicUntil, replay_generation: basis.replayGeneration },
    data_scope: { source: "db", cap_applied: true, data_until: basis.publicUntil },
    answer_scope: { facility_ids: ids, period },
    footer: { report_no: null, signature: null, model: null, prompt_version: null, query_ids: [] },
    body,
  };
}

// 처음 목록: 자동 보고서(최근 완결 주 3개·달 2개)와 수동 1건. 일반 모드 목업 기준.
export const SEED_REPORTS = [
  [{ report_kind: "weekly", period_start: "2026-08-24" }, true, 1],
  [{ report_kind: "monthly", period_start: "2026-08-01" }, true, 1],
  [{ report_kind: "weekly", period_start: "2026-08-17" }, true, 8],
  [{ report_kind: "weekly", period_start: "2026-08-10" }, true, 15],
  [{ report_kind: "monthly", period_start: "2026-07-01" }, true, 32],
  [{ report_kind: "weekly", period_start: "2025-04-14", facility_ids: ["BR-PV03", "SB-PV02"], sections: ["facility"] }, false, 4],
];
