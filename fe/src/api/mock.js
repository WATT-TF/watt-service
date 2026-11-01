// 목업 응답. 모양은 06 답변 스키마와 03_BE_공유사항.md의 V0 명세 수정안을 그대로 따른다. 숫자는 가짜 값이다.
// 개발 확인용으로 질문에 "차단"·"오류"·"고장"·"기상"·"만료"가 들어 있으면 해당 상태로 답한다(queries.js 참고).
import { ApiError } from "./client.js";

export const sleep = (ms, signal) =>
  new Promise((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("aborted", "AbortError"));
    });
  });

// 로그인 목업. 아이디·비밀번호가 비어 있지 않으면 통과하고, 새로고침해도 유지되게 sessionStorage 에 둔다.
// 상태 확인용: 비밀번호 "wrong" → 401 틀림 · 아이디 "locked" → 429 잠김 · 아이디 "down" → 503 서버 오류
const AUTH_KEY = "watt_mock_login";
const storage = {
  get: () => { try { return JSON.parse(sessionStorage.getItem(AUTH_KEY)); } catch { return null; } },
  set: (v) => { try { v ? sessionStorage.setItem(AUTH_KEY, JSON.stringify(v)) : sessionStorage.removeItem(AUTH_KEY); } catch { /* 저장 못 해도 이번 화면에서는 동작 */ } },
};

export const mockAuth = {
  async login(loginId, password) {
    await sleep(600);
    if (loginId === "down") throw new ApiError(503, "history_unavailable", "로그인할 수 없음");
    if (loginId === "locked") throw new ApiError(429, "too_many_attempts", "시도 초과", { retry_after_s: 42 });
    if (password === "wrong") throw new ApiError(401, "invalid_credentials", "아이디 또는 비밀번호가 맞지 않음");
    const me = { login_id: loginId, name: "목업 사용자", team: "목업팀" };
    storage.set(me);
    return me;
  },
  async logout() {
    await sleep(200);
    storage.set(null);
    return null;
  },
  async me() {
    await sleep(200);
    const me = storage.get();
    if (!me) throw new ApiError(401, "unauthenticated", "로그인 필요");
    return me;
  },
  expire() {
    storage.set(null);
  },
};

// 데이터 상태 목업. 개발 확인용으로 localStorage watt_mock_status 를 "replay"·"offline" 으로 두면 그 상태가 된다.
export function mockStatus() {
  let forced = null;
  try { forced = localStorage.getItem("watt_mock_status"); } catch { /* 기본값 */ }
  if (forced === "offline") throw new ApiError(0, "network_error", "응답 없음");
  if (forced === "replay") return { mode: "replay", publicUntil: "2025-03-31", asOfDate: "2025-04-01", latestDataDates: null, replayGeneration: 1 };
  return { mode: "normal", publicUntil: "2026-08-31", asOfDate: "2026-09-01", latestDataDates: null, replayGeneration: null };
}

export { mockDashboard, mockFacilities } from "./mockHome.js";

export function mockAnswer(question, queryId, scope) {
  const start = scope?.start ?? "2026-08-01";
  const end = scope?.end ?? "2026-08-31";
  const base = {
    query_id: queryId,
    question,
    interpretation: null,
    chart: null,
    meta: { model: "mock-model", prompt_version: "mock-v0", generated_at: new Date().toISOString(), latency_ms: 1800, retry_count: 0 },
    validation: { schema_ok: true, figures_traceable: true, caveats_applied: true, rule_errors: [] },
  };
  if (question.includes("고장")) {
    return {
      ...base,
      status: "refused",
      answer_summary: "제공 데이터에는 고장 이력이 없어 답할 수 없어요. 대신 같은 설비의 0값 기록일이나 이용률이 낮았던 날은 조회할 수 있어요.",
      figures: [],
      evidence: [],
      data_caveats: ["OUT_OF_SCOPE"],
    };
  }
  const partial = question.includes("기상");
  return {
    ...base,
    status: partial ? "partial" : "answered",
    answer_summary: partial
      ? "발전량 합계는 1,938,887 kWh예요. 기상 데이터는 2025-12-31까지만 있어 이 기간의 기상 특징은 답하지 못해요."
      : "해당 기간 발전량 합계는 1,938,887 kWh이고 평균 이용률은 14.25%예요.",
    figures: [
      { name: "발전량 합계", value: 1938887.123, unit: "kWh", facility_id: "ALL", period_start: start, period_end: end, formula: "sum(발전량_kWh)", source_ref: 0 },
      ...(partial
        ? []
        : [{ name: "평균 이용률", value: 14.2487, unit: "%", facility_id: "ALL", period_start: start, period_end: end, formula: "mean(이용률)", source_ref: 0 }]),
    ],
    evidence: [
      {
        source_file: "04_통합_설비일별_발전x기상xSMP.csv",
        filter: `설비ID in [BR-PV01, SB-PV02] and ${start}<=일자<=${end}`,
        columns: ["설비ID", "일자", "발전량_kWh"],
        row_count: 62,
      },
    ],
    data_caveats: partial ? ["NO_WEATHER_2026"] : ["CAPACITY_FACTOR_SIMPLE"],
    chart: partial ? null : {
      type: "line",
      x: "일자",
      y: ["발전량_kWh"],
      title: "일별 발전량 (앞 7일 표시)",
      data: [61234.5, 58876.25, 40012.75, 63320.0, 65010.5, 52240.25, 47788.0].map((v, i) => ({ 일자: `${start.slice(0, 8)}${String(i + 1).padStart(2, "0")}`, 발전량_kWh: v })),
    },
  };
}

const DATA_BASIS = { mode: "normal", as_of_date: "2026-09-01", public_until: "2026-08-31", replay_generation: null };

// 보관함 문서 목업(D1·D2·D3·D4). 처음에 예시 문서를 몇 건 넣고, 화면에서 만든 문서는 새로고침해도 남게 sessionStorage 에 둔다.
const docs = [];
let docSeq = 0;
const DOCS_KEY = "watt_mock_docs";
const savedDocs = () => { try { return JSON.parse(sessionStorage.getItem(DOCS_KEY)) ?? []; } catch { return []; } };
function keepDoc(doc) {
  try { sessionStorage.setItem(DOCS_KEY, JSON.stringify([...savedDocs(), doc])); } catch { /* 이번 화면에서만 남음 */ }
}

function addDoc(doc, createdAt = new Date()) {
  docSeq += 1;
  const ymd = createdAt.toISOString().slice(0, 10).replaceAll("-", "");
  const saved = {
    ...doc,
    id: `doc_${docSeq}`,
    created_at: createdAt.toISOString(),
    footer: { ...doc.footer, report_no: `MOCK-${ymd}-${String(docSeq).padStart(4, "0")}` },
  };
  docs.unshift(saved);
  return saved;
}

function scrapDoc(answer, scope) {
  return {
    category: "question",
    format: "scrap",
    report_kind: null,
    title: answer.question,
    source: { type: "queries", query_ids: [answer.query_id] },
    answer_scope: scope ? { facility_ids: scope.facilityIds, period: { start: scope.start, end: scope.end } } : null,
    footer: { report_no: null, signature: "9f8e7d6c", model: answer.meta?.model ?? null, prompt_version: answer.meta?.prompt_version ?? null, query_ids: [answer.query_id] },
    data_basis: DATA_BASIS,
    data_scope: { source: "files", cap_applied: false, data_until: "2026-08-31" },
    body: answer,
  };
}

const daysAgo = (n, h = 10) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  d.setHours(h, 12, 0, 0);
  return d;
};

const SEED_QUESTIONS = [
  "신보령 2호기 2026년 8월 발전량과 이용률은?",
  "BR-PV01 2025년 상반기 발전량 합계는?",
  "보령·신보령 태양광 8기 2026년 7월 추정 정산액 합계는?",
  "2026년 6월 동안 이용률이 가장 높은 설비와 가장 낮은 설비는?",
  "BR-PV05 2026년 8월 발전량과 그 기간 기상 특징은?",
  "BR-PV03 고장 이력 알려줘",
  "2026년 5월 동안 발전량이 0이거나 비어 있던 날이 있었어?",
  "SB-PV01 2025년 12월 발전량 합계는?",
  "2026년 4월 일사량과 발전량을 비교해서 효율이 제일 낮았던 날을 찾아줘",
];
const SEED_SCOPE = { facilityIds: ["BR-PV01", "SB-PV02"], start: "2026-08-01", end: "2026-08-31" };
[
  ["2026-03", 40], ["2026-04", 33], ["2026-05", 21], ["2026-06", 12], ["2026-07", 5], ["2026-08", 1],
].forEach(([month, ago]) => addDoc(mockReport(month), daysAgo(ago, 9)));
SEED_QUESTIONS.forEach((q, i) => addDoc(scrapDoc(mockAnswer(q, `q_seed_${i + 1}`, SEED_SCOPE), SEED_SCOPE), daysAgo(45 - i * 5, 14)));
addDoc(mockWeeklyReport(), daysAgo(2, 8));
addDoc(mockAlarmScrap(), daysAgo(3, 16));
savedDocs().forEach((d) => { docs.push(d); docSeq = Math.max(docSeq, Number(d.id.slice(4)) || 0); });
docs.sort((a, b) => b.created_at.localeCompare(a.created_at));

function createDoc(doc) {
  const saved = addDoc(doc);
  keepDoc(saved);
  return { document_ids: [saved.id] };
}

export const mockDocs = {
  createReport: (month) => createDoc(mockReport(month)),
  createScrap: (answer, scope) => createDoc(scrapDoc(answer, scope)),
  get(id) {
    const doc = docs.find((d) => d.id === id);
    if (!doc) throw new ApiError(404, "not_found", "문서 없음");
    return doc;
  },
  // D1: 범위(all·team·mine)·분류(category)·형식(format)·생성 일시·제목 검색·10행 페이지.
  // 목업에는 작성자가 없어 mine 은 이 브라우저에서 만든 문서만, team·all 은 전체로 본다.
  list({ scope = "all", category, format, start, end, q, page = 1, size = 10 }) {
    const mine = new Set(savedDocs().map((d) => d.id));
    const hit = docs.filter((d) =>
      (scope !== "mine" || mine.has(d.id)) &&
      (!category || d.category === category) &&
      (!format || d.format === format) &&
      (!start || d.created_at.slice(0, 10) >= start) &&
      (!end || d.created_at.slice(0, 10) <= end) &&
      (!q || d.title.includes(q)));
    const items = hit.slice((page - 1) * size, page * size)
      .map(({ id, category: c, format: f, report_kind, title, created_at, is_auto }) => ({ id, category: c, format: f, report_kind, title, created_at, is_auto: Boolean(is_auto) }));
    return { items, page, size, total: hit.length, total_all: docs.length };
  },
};

function fakeNum(value, unit, display, displayUnit = unit) { return { value, unit, display, display_unit: displayUnit }; }

// 운영보고서 본문 계약 v1.0 모양(be 전달 자료 contract/). 숫자는 가짜 값이다.
function mockWeeklyReport() {
  return {
    category: "report", format: "report", report_kind: "weekly", is_auto: true,
    title: "보령·신보령 태양광 주간 운영보고서 — 2026.08.24(월)~08.30(일) [목업]",
    source: { type: "report", report_key: "mock" },
    data_basis: DATA_BASIS,
    data_scope: { source: "files", cap_applied: true, data_until: "2026-08-30" },
    answer_scope: { facility_ids: [], period: { start: "2026-08-24", end: "2026-08-30" } },
    footer: { report_no: null, signature: "mock0001", model: null, prompt_version: null, query_ids: [] },
    body: {
      schema_version: "1.0", kind: "weekly", title: "주간 운영보고서 [목업]",
      period: { start: "2026-08-24", end: "2026-08-30", days: 7 },
      summary_sentences: ["주간 발전량은 123.456 MWh입니다(목업).", "전주 130.000 MWh보다 감소했습니다(목업).", "확인 사항은 행 누락 1건입니다(목업)."],
      kpis: [
        { key: "generation", label: "주간 발전량", value: fakeNum(123.456, "MWh", "123.456") },
        { key: "settlement", label: "추정 정산액", value: fakeNum(16000000, "원", "16,000,000") },
      ],
    },
  };
}

function mockAlarmScrap() {
  return {
    category: "alarm", format: "scrap", report_kind: null,
    title: "발전량 행 누락 근거 확인 [목업]",
    source: { type: "alarm", alarm_id: "MISSING_ROW-BR-PV03-2025-04-17", load_id: "mock", replay_generation: null },
    data_basis: DATA_BASIS,
    data_scope: { source: "db", cap_applied: true, data_until: "2026-08-31" },
    answer_scope: { facility_ids: ["BR-PV03"], period: { start: "2025-04-17", end: "2025-04-17" } },
    footer: { report_no: null, signature: "mock0002", model: null, prompt_version: null, query_ids: [] },
    body: { alert_id: "MISSING_ROW-BR-PV03-2025-04-17", type_label: "발전량 행 누락", observed_fact: "BR-PV03의 발전량 행이 1일 없습니다(목업).", period: { start: "2025-04-17", end: "2025-04-17" } },
  };
}

export function mockReport(month) {
  const [y, m] = month.split("-").map(Number);
  const eight = month >= "2026-04";
  const ids = ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05", "BR-PV06", "BR-PV07", "SB-PV01", "SB-PV02"];
  const caps = [1010, 990, 1020, 1000, 640, 700, 1180, 1100];
  const total = eight ? 7640 : 6300;
  const rows = ids.map((id, i) => {
    const has = eight || (id !== "BR-PV06" && id !== "BR-PV07");
    return {
      facility_id: id,
      capacity_kw_prev: has ? caps[i] : null,
      capacity_kw: has ? caps[i] : null,
      capacity_diff: has ? 0 : null,
      share_pct: has ? Math.round((caps[i] / total) * 1000) / 10 : null,
      zero_days: has && i === 0 ? 2 : 0,
      missing_days: has && i === 3 ? 1 : 0,
      zero_dates: has && i === 0 ? [`${month}-09`, `${month}-10`] : [],
      missing_dates: has && i === 3 ? [`${month}-21`] : [],
    };
  });
  const days = new Date(y, m, 0).getDate();
  const daily = Array.from({ length: days }, (_, d) => ({
    date: `${month}-${String(d + 1).padStart(2, "0")}`,
    kpx_weighted: Math.round((120 + 25 * Math.sin(d / 4)) * 100) / 100,
    weekday_avg_07_18: Math.round((95 + 30 * Math.sin(d / 4 + 1)) * 100) / 100,
  }));
  const last = daily[daily.length - 1];
  return {
    category: "report",
    format: "report",
    report_kind: "monthly",
    title: `${y}년 ${m}월 보령 태양광 운영실적`,
    source: { type: "month", month },
    footer: { report_no: null, signature: "a1b2c3d4", model: null, prompt_version: null, query_ids: [] },
    data_basis: DATA_BASIS,
    data_scope: { source: "db", cap_applied: true, data_until: "2026-08-31" },
    body: {
      month,
      facility_count: eight ? 8 : 6,
      capacity_kw_total: rows.reduce((s, r) => s + (r.capacity_kw ?? 0), 0),
      facilities: rows,
      // 아래 두 키는 FE 제안(handoff B-10·D-2). 목업이라 여기서 더한다.
      facility_count_by_region: { BR: eight ? 6 : 4, SB: 2 },
      totals: {
        capacity_kw_prev: rows.reduce((s, r) => s + (r.capacity_kw_prev ?? 0), 0),
        capacity_kw: rows.reduce((s, r) => s + (r.capacity_kw ?? 0), 0),
        capacity_diff: 0,
        zero_days: rows.reduce((s, r) => s + r.zero_days, 0),
        missing_days: rows.reduce((s, r) => s + r.missing_days, 0),
      },
      smp: {
        latest: { date: last.date, kpx_weighted: last.kpx_weighted, weekday_avg_07_18: last.weekday_avg_07_18, max: 180.5, min: 60.2 },
        month_avg: { kpx_weighted: 121.3, weekday_avg_07_18: 96.8, max: 195.1, min: 48.7 },
        daily,
      },
      settlement: { amount_krw: 412345678, basis: "SMP_주간평균_07to18", scope: "facilities_sum" },
      data_caveats: rows.some((r) => r.zero_days || r.missing_days) ? ["ESTIMATED_SETTLEMENT", "ZERO_OR_MISSING_DAYS"] : ["ESTIMATED_SETTLEMENT"],
    },
  };
}

// 검증 로그 목업(L1·L2·L3). 예시 로그 + 이번 화면에서 한 질문. 질문 기록도 sessionStorage 에 남긴다.
// result: pass · retry_pass · blocked · refused · failed
const LOGS_KEY = "watt_mock_logs";
const logs = [];

function logFrom({ queryId, question, at, scope, state, answer, reason, errorCode, retry = 0, x06 = true }) {
  const result = state === "blocked" ? "blocked" : state === "failed" ? "failed"
    : answer?.status === "refused" ? "refused" : retry > 0 ? "retry_pass" : "pass";
  const latency = state === "failed" && errorCode === "timeout" ? 120000 : state === "failed" ? 2600 : 1000 + (state === "blocked" ? 3 : retry + 1) * 2500;
  const answered = state === "done";
  const tries = state === "blocked" ? 3 : retry + 1;
  const ruleErr = reason ? [reason] : ["요약의 숫자 14.3 이 figures 에 없음"];
  return {
    query_id: queryId,
    question,
    at: at.toISOString(),
    result,
    scope: scope ? { facility_ids: scope.facilityIds, period: { start: scope.start, end: scope.end } } : null,
    env: { model: "mock-model", prompt_version: "mock-v0", latency_ms: latency, retry_count: state === "blocked" ? 2 : retry },
    validation: state === "failed" ? null : {
      schema_ok: answered, figures_traceable: answered, caveats_applied: true, rule_errors: answered ? [] : ruleErr,
    },
    attempts: state === "failed" || !x06 ? [] : Array.from({ length: tries }, (_, i) => ({
      n: i + 1, result: answered && i === tries - 1 ? "pass" : "fail", rule_errors: answered && i === tries - 1 ? [] : ruleErr, ms: 2200 + i * 300,
    })),
    timing_ms: state === "failed" || !x06 ? null : { plan: 820, tools: 140, compose: 1460 * tries, validate: 30 * tries },
    tool_calls: state === "failed" || !x06 || answer?.status === "refused" ? [] : [
      { tool: "get_generation", args: { facility_ids: scope?.facilityIds ?? ["BR-PV01"], start: scope?.start ?? "2026-08-01", end: scope?.end ?? "2026-08-31", metric: "발전량_kWh" }, row_count: 62, expected: { value: 62, unit: "일" }, ms: 90 },
      { tool: "get_capacity_factor", args: { facility_ids: scope?.facilityIds ?? ["BR-PV01"], start: scope?.start ?? "2026-08-01", end: scope?.end ?? "2026-08-31" }, row_count: 62, expected: { value: 2, unit: "설비" }, ms: 50 },
    ],
    answer: answered ? answer : null,
    blocked: state === "blocked" ? { retry_count: 2, reason: ruleErr[0], rule_errors: ruleErr, last_draft: "해당 기간 발전량 합계는 약 194만 kWh이고 평균 이용률은 14.3%예요." } : null,
    error: state === "failed" ? { error_code: errorCode ?? "other_error", message: null } : null,
  };
}

const SEED_LOGS = [
  { i: 1, retry: 0 }, { i: 2, retry: 1 }, { i: 3, retry: 0 }, { i: 4, retry: 0 }, { i: 5, retry: 0, x06: false },
  { i: 6, retry: 0 }, { i: 7, retry: 2 }, { i: 8, retry: 0 }, { i: 9, retry: 0 },
];
SEED_LOGS.forEach(({ i, retry, x06 }) => {
  const q = SEED_QUESTIONS[i - 1];
  const queryId = `q_seed_${i}`;
  logs.push(logFrom({ queryId, question: q, at: daysAgo(45 - (i - 1) * 5, 13), scope: SEED_SCOPE, state: "done", answer: mockAnswer(q, queryId, SEED_SCOPE), retry, x06 }));
});
logs.push(logFrom({ queryId: "q_seed_blocked", question: "BR-PV04 2026년 7월 이용률 차단 예시", at: daysAgo(8, 11), scope: SEED_SCOPE, state: "blocked" }));
logs.push(logFrom({ queryId: "q_seed_timeout", question: "2024년 전체 설비 일별 발전량 비교해줘", at: daysAgo(3, 16), scope: SEED_SCOPE, state: "failed", errorCode: "timeout" }));
logs.push(logFrom({ queryId: "q_seed_error", question: "SB-PV02 2026년 6월 발전량은?", at: daysAgo(2, 9), scope: SEED_SCOPE, state: "failed", errorCode: "llm_unavailable" }));
(() => { try { return JSON.parse(sessionStorage.getItem(LOGS_KEY)) ?? []; } catch { return []; } })().forEach((l) => logs.push(l));
logs.sort((a, b) => b.at.localeCompare(a.at));

const inRange = (l, { start, end }) => (!start || l.at.slice(0, 10) >= start) && (!end || l.at.slice(0, 10) <= end);

export const mockLogs = {
  record(entry) {
    const log = logFrom({ ...entry, at: new Date() });
    logs.unshift(log);
    try {
      const saved = JSON.parse(sessionStorage.getItem(LOGS_KEY)) ?? [];
      sessionStorage.setItem(LOGS_KEY, JSON.stringify([...saved, log]));
    } catch { /* 이번 화면에서만 남음 */ }
  },
  summary({ start, end }) {
    const hit = logs.filter((l) => inRange(l, { start, end }));
    const count = (r) => hit.filter((l) => l.result === r).length;
    const total = hit.length;
    const pct = (n) => (total ? Math.round((n / total) * 1000) / 10 : 0);
    const retried = hit.filter((l) => l.result === "retry_pass");
    const lat = hit.map((l) => l.env.latency_ms / 1000);
    return {
      total,
      pass_rate_pct: pct(count("pass") + count("retry_pass")),
      first_pass: { count: count("pass"), pct: pct(count("pass")) },
      retry_pass: { count: retried.length, avg_retry: retried.length ? retried.reduce((s, l) => s + l.env.retry_count, 0) / retried.length : 0 },
      blocked: count("blocked"), refused: count("refused"), failed: count("failed"),
      latency_s: { avg: lat.length ? Math.round((lat.reduce((s, v) => s + v, 0) / lat.length) * 10) / 10 : 0, max: lat.length ? Math.max(...lat) : 0 },
    };
  },
  list({ result = [], model, q, start, end, page = 1, size = 10 }) {
    const hit = logs.filter((l) => (!result.length || result.includes(l.result)) && (!model || l.env.model === model)
      && (!q || l.question.includes(q)) && inRange(l, { start, end }));
    const items = hit.slice((page - 1) * size, page * size).map((l) => ({
      query_id: l.query_id, at: l.at, question: l.question, model: l.env.model, result: l.result, latency_s: l.env.latency_ms / 1000,
    }));
    return { items, facets: { models: [...new Set(logs.map((l) => l.env.model))] }, page, size, total: hit.length, total_all: logs.length };
  },
  get(queryId) {
    const log = logs.find((l) => l.query_id === queryId);
    if (!log) throw new ApiError(404, "not_found", "로그 없음");
    return log;
  },
};
