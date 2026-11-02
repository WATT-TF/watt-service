// 운영보고서 목업(D4 생성·D1 목록·D2 보기). 숫자는 모두 가짜 값이다.
// 본문은 계약 v1.0 전체 모양(주간 mockWeekly.js, 월간 mockMonthly.js). 하루 값은 mockDays.js 에서 같이 쓴다.
// 기간 검사는 be 요청 검증(2-2·2-3)과 같은 갈래로 422 를 낸다.
import { ApiError } from "./client.js";
import { mockFacilities } from "./mockHome.js";
import { monthlyBody } from "./mockMonthly.js";
import { weeklyBody } from "./mockWeekly.js";
import { periodOf, periodProblem } from "../lib/reportPeriods.js";

const OPTIONAL = { weekly: ["daily", "facility"], monthly: ["facility"] };
const PROBLEM_TEXT = {
  period_invalid: "주간은 월요일, 월간은 1일에 시작해야 함",
  out_of_range: "데이터 기간 밖",
  period_incomplete: "공개 상한까지 끝나지 않은 기간",
};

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
  const args = { kind, period, start: period.start, ids, picked: Boolean(req.facility_ids?.length), sections, basis, isAuto, generatedAt: createdAt.toISOString() };
  const body = kind === "weekly" ? weeklyBody(args) : monthlyBody(args);
  // 계약 checks.records(기록 설비·일 / 기대 설비·일): 목업 서버가 설비별 기록일수를 모아 넣는다(화면은 더하지 않는다)
  const { note, ...rest } = body.checks;
  const records = { recorded: body.facility_table.reduce((n, r) => n + r.days_recorded, 0), expected: body.facility_table.reduce((n, r) => n + r.days_expected, 0) };
  body.checks = { note, records, ...rest };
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

// 처음 목록: 자동 보고서(최근 완결 주 3개·달 2개)와 수동 5건. 일반 모드 목업 기준.
// 2025-04 주·달은 단위 보정 정보 알림, 2023-11-06 주는 일사 관측 전·전주 비교 불가, 2026 주는 기상 미제공,
// 2026-04 달은 설비 구성 변경(공통 설비 비교)을 보여 준다.
export const SEED_REPORTS = [
  [{ report_kind: "weekly", period_start: "2026-08-24" }, true, 1],
  [{ report_kind: "monthly", period_start: "2026-08-01" }, true, 1],
  [{ report_kind: "weekly", period_start: "2026-08-17" }, true, 8],
  [{ report_kind: "weekly", period_start: "2026-08-10" }, true, 15],
  [{ report_kind: "monthly", period_start: "2026-07-01" }, true, 32],
  [{ report_kind: "weekly", period_start: "2025-04-14" }, false, 3],
  [{ report_kind: "weekly", period_start: "2025-04-14", facility_ids: ["BR-PV03", "SB-PV02"], sections: ["facility"] }, false, 4],
  [{ report_kind: "weekly", period_start: "2023-11-06" }, false, 5],
  [{ report_kind: "monthly", period_start: "2025-04-01" }, false, 6],
  [{ report_kind: "monthly", period_start: "2026-04-01" }, false, 7],
];
