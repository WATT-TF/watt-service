// 화면이 쓰는 API 호출 층. 목업/실제 전환은 VITE_USE_MOCK (기본 목업, "false"면 실제 API).
// 에러 형태(HTTP 5xx + detail.error_code / HTTP 200 + state)는 여기서 같은 상태로 바꾼다.
import { ApiError, ask, notifyUnauthorized, request } from "./client.js";
import { mockAnswer, mockAuth, mockDashboard, mockDocs, mockFacilities, mockLogs, mockQueries, mockStatus, sleep } from "./mock.js";
import { mockAlarms } from "./mockAlarms.js";

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== "false";
export const IS_MOCK = USE_MOCK;

// 데이터 상태(ST1). 결과 { mode: normal|replay, publicUntil, asOfDate, latestDataDates, replayGeneration }.
// ST1 이 아직 없으면 /api/health 로 대신한다(03 2-10).
export const STATUS_POLL_MS = 60_000;
const STATUS_TIMEOUT_MS = 10_000;
const FALLBACK_STATUS = { mode: "normal", publicUntil: "2026-08-31", asOfDate: null, latestDataDates: null, replayGeneration: null };

export function toStatus(res) {
  const b = res?.data_basis ?? {};
  return {
    mode: b.mode ?? "normal",
    publicUntil: b.public_until ?? FALLBACK_STATUS.publicUntil,
    asOfDate: b.as_of_date ?? null,
    latestDataDates: b.latest_data_dates ?? null,
    replayGeneration: b.replay_generation ?? null,
  };
}

// 설비 목록(C2). 목록·용량은 API, 표시 이름은 FE 정의(11/01 BE 회신). 리플레이면 be 가 시계 기준으로 자른다.
// be 응답 순서는 설비 ID 순이 아니라서 표시 순서만 ID 순으로 맞춘다.
export async function fetchFacilities(publicUntil) {
  if (USE_MOCK) {
    await sleep(150);
    return mockFacilities(publicUntil);
  }
  const res = await request("GET", "/facilities");
  return [...(res.items ?? [])].sort((x, y) => x.facility_id.localeCompare(y.facility_id)).map((f) => ({
    id: f.facility_id,
    region: f.region ?? null,
    capacityKw: f.capacity_kw ?? null,
    dataStart: f.data_start ?? null,
    dataEnd: f.data_end ?? null,
  }));
}

// 홈 요약(신규 요청, BE 전달 자료 9-1). be 에 아직 없으면(404·405·501) not_implemented 로 바꿔 화면이 "준비 중"을 그린다.
export async function fetchDashboardSummary(date) {
  if (USE_MOCK) {
    await sleep(250);
    return mockDashboard(date);
  }
  try {
    return await request("GET", "/dashboard/summary", { query: { date } });
  } catch (e) {
    if (e instanceof ApiError && [404, 405, 501].includes(e.status)) throw new ApiError(e.status, "not_implemented", "홈 요약 API 준비 중");
    throw e;
  }
}

export async function fetchStatus() {
  if (USE_MOCK) {
    await sleep(100);
    return mockStatus();
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), STATUS_TIMEOUT_MS);
  try {
    const res = await request("GET", "/status", { signal: controller.signal });
    return toStatus(res);
  } catch (e) {
    if (!(e instanceof ApiError) || ![404, 501].includes(e.status)) throw e;
    await request("GET", "/health", { signal: controller.signal });
    return FALLBACK_STATUS;
  } finally {
    clearTimeout(timer);
  }
}

// 로그인(AU1·AU2·C1). 성공 응답 { login_id, name, team } 은 성공 판단에만 쓰고 화면에 보이지 않는다.
export async function login(loginId, password) {
  if (USE_MOCK) return mockAuth.login(loginId, password);
  return request("POST", "/auth/login", { body: { login_id: loginId, password } });
}

// 공개 가입(P3-B05). 성공하면 바로 로그인(세션 쿠키)되고 { login_id, name, team } 을 돌려준다.
// 409 login_taken(같은 아이디) · 422 bad_request(형식) · 429 too_many_attempts · 404 signup_unavailable(dev 모드).
export async function register({ loginId, name, team, password }) {
  if (USE_MOCK) return mockAuth.register(loginId, name, team, password);
  return request("POST", "/auth/register", { body: { login_id: loginId, name, team: team || null, password } });
}

export async function logout() {
  if (USE_MOCK) return mockAuth.logout();
  return request("POST", "/auth/logout");
}

// 로그인 안 됨이면 null. 그 밖의 오류는 그대로 던진다.
export async function fetchMe() {
  try {
    if (USE_MOCK) return mockAuth.me();
    return await request("GET", "/me");
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}
export const CLIENT_TIMEOUT_MS = 130_000; // 서버 120초 + 여유. 넘으면 시스템 오류(시간 초과) 카드

const verified = (a) => a?.validation?.schema_ok && a?.validation?.figures_traceable && a?.validation?.caveats_applied;

async function mockRun({ question, queryId, scope }, signal) {
  await sleep(1500, signal);
  if (question.includes("만료")) {
    mockAuth.expire();
    notifyUnauthorized();
    return { state: "failed", errorCode: "other_error" };
  }
  const answer = mockAnswer(question, queryId, scope);
  const result = question.includes("차단") ? { state: "blocked", reason: "요약의 숫자가 수치 목록에 없음" }
    : question.includes("오류") ? { state: "failed", errorCode: "other_error" }
    : { state: "done", answer, ...(answer.status === "refused" ? { alternatives: ["BR-PV03 2026년 8월 동안 발전량이 0이거나 비어 있던 날이 있었어?"] } : {}) };
  mockLogs.record({ queryId, question, scope, ...result });
  mockQueries.save({ queryId, question, scope, ...result, stored: true });
  return { ...result, stored: true };
}

// 서버 질의 결과(Q2. POST·GET /queries 가 같은 모양) → 화면 결과. stored = 서버 이력에 있어 GET 으로 다시 읽을 수 있음.
function fromServer(res) {
  const id = res.query_id ?? res.answer?.query_id;
  const withId = (r) => ({
    ...r,
    stored: true,
    ...(id ? { queryId: id } : {}),
    ...(res.elapsed_ms != null ? { elapsedMs: res.elapsed_ms } : {}),
    ...(res.alternatives?.length ? { alternatives: res.alternatives } : {}),
    ...(res.answer_scope ? { answerScope: res.answer_scope } : {}),
    ...(res.data_scope ? { dataScope: res.data_scope } : {}),
    ...(res.references?.length ? { references: res.references } : {}),
  });
  if (res.state === "blocked") return withId({ state: "blocked", reason: res.blocked?.reason, retryCount: res.blocked?.retry_count });
  if (res.state === "failed") return withId({ state: "failed", errorCode: res.error?.error_code ?? "other_error" });
  const answer = res.answer ?? res;
  if (!verified(answer)) return withId({ state: "blocked", reason: (answer?.validation?.rule_errors ?? []).join(", ") });
  return withId({ state: "done", answer });
}

// 저장된 질의 결과 다시 읽기(새로고침·검증로그에서 이동). 결과는 runQuery 와 같은 모양 + question·scope.
// 없는 ID 는 ApiError(404).
export async function getQueryResult(queryId) {
  if (USE_MOCK) {
    await sleep(300);
    return mockQueries.get(queryId);
  }
  const res = await request("GET", `/queries/${encodeURIComponent(queryId)}`);
  const s = res.scope;
  return {
    ...fromServer(res),
    question: res.question,
    scope: s ? { facilityIds: s.facility_ids ?? [], start: s.period?.start ?? null, end: s.period?.end ?? null } : null,
  };
}

// 결과: { state: "done" | "blocked" | "failed", queryId, elapsedMs, stored?, answer?, alternatives?, errorCode?, reason? }
// queryId 는 검증로그 보기(/logs/:queryId)에 쓴다. 서버가 다른 값을 주면 그 값을 따른다(handoff B-13).
// elapsedMs 는 서버 elapsed_ms 가 있으면 그 값, 없으면 화면에서 잰 시간(handoff B-14).
export async function runQuery(args) {
  const startedAt = Date.now();
  const result = await runQueryInner(args);
  return { queryId: args.queryId, elapsedMs: Date.now() - startedAt, ...result };
}

async function runQueryInner({ question, queryId, scope, references }) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CLIENT_TIMEOUT_MS);
  try {
    if (USE_MOCK) return await mockRun({ question, queryId, scope }, controller.signal);
    return fromServer(await ask(question, queryId, scope, controller.signal, references));
  } catch (e) {
    if (e?.name === "AbortError") return { state: "failed", errorCode: "timeout" };
    if (e instanceof ApiError) {
      if (e.code === "schema_invalid") return { state: "blocked", reason: e.message };
      return { state: "failed", errorCode: e.code };
    }
    return { state: "failed", errorCode: "other_error" };
  } finally {
    clearTimeout(timer);
  }
}

// 질문 1건 = 스크랩 1건(D3). 응답 { document_ids }.
export async function scrapQuery(answer, scope) {
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.createScrap(answer, scope);
  }
  return request("POST", "/documents/scraps", { body: { source: { type: "queries", query_ids: [answer.query_id] } } });
}

// 운영보고서 만들기(D4, BE 전달 자료 2-1). 만들어지는 즉시 저장된다.
// 요청 { report_kind, period_start, facility_ids?, sections } → 201 { document_id, attempt_id }.
// facility_ids 를 빼면 be 가 "보고서 종료일까지 첫 기록이 확인된 설비"로 만든다. sections 는 ["daily","facility"]의 부분집합.
// 경로가 없으면(404·405) not_connected 로 바꿔 화면이 "be 연결 뒤 제공"을 보인다. be 가 아직 못 만드는 종류는 501 not_implemented(#117 전의 월간).
// 그 밖의 오류 코드·detail 은 그대로 넘긴다(report_check_failed 의 단계는 detail.check.stage).
export async function createReport({ kind, periodStart, facilityIds = null, sections }) {
  const body = { report_kind: kind, period_start: periodStart, ...(facilityIds ? { facility_ids: facilityIds } : {}), sections };
  if (USE_MOCK) {
    await sleep(1200);
    return mockDocs.createReport(body);
  }
  try {
    return await request("POST", "/documents/reports", { body });
  } catch (e) {
    if (e instanceof ApiError && [404, 405].includes(e.status)) throw new ApiError(e.status, "not_connected", "보고서 만들기 API 준비 중");
    if (e instanceof ApiError && e.status === 501) throw new ApiError(501, "not_implemented", e.message, e.detail);
    throw e;
  }
}

// 운영보고서 목록(D1). 지금 be 는 format=report 로 거른다(category=report 는 아직 422).
// report_kind 필터는 BE 전달 자료 2-1 요청이고 모르는 인자는 be 가 무시하므로, 받은 쪽에서도 한 번 더 거른다.
// 화면의 대상기간·자료기준 칸(answer_scope·data_basis, 상세와 같은 모양)은 목록 응답에 키가 있으면 값이 null 이어도 그대로 쓴다(null = 미기록).
// 키가 없는 동안(be 목록 보완 전)만 문서 상세(D2)로 채운다. 상세도 못 읽으면 칸을 비운 채(undefined) 둔다.
export async function listReports({ kind = "", q, page = 1 }) {
  const query = { scope: "all", format: "report", report_kind: kind || undefined, q, page, size: 10 };
  let res;
  if (USE_MOCK) {
    await sleep(300);
    res = mockDocs.list(query);
  } else {
    res = await request("GET", "/documents", { query });
  }
  const rows = (res.items ?? []).filter((d) => !kind || d.report_kind === kind);
  const items = await Promise.all(rows.map(async (d) => {
    if ("answer_scope" in d && "data_basis" in d) return d;
    const full = await getDocument(d.id).catch(() => null);
    if (!full) return d;
    return { ...d, answer_scope: full.answer_scope ?? null, data_basis: full.data_basis ?? null };
  }));
  return { ...res, items };
}

// 문서 1건(D2): 보고서·스크랩 본문과 꼬리 줄.
export async function getDocument(id) {
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.get(id);
  }
  return request("GET", `/documents/${encodeURIComponent(id)}`);
}

// 보고서 실행 기록(BE 전달 자료 2-1 `GET /api/documents/{id}/events`): 시작·검증 완료·저장 완료·중복 건너뜀·출력 완료·실패.
// 결과 [{ attempt_id, event, trigger, stage, error_code, message, detail, occurred_at }]. 계산·검증 근거 화면(⑦)이 쓴다.
// be 에 경로가 아직 없으면(404 "Not Found"·405·501) not_implemented 로 바꾼다. 문서가 없는 404(not_found)는 그대로 둔다.
export async function getReportEvents(id) {
  if (USE_MOCK) {
    await sleep(250);
    return mockDocs.events(id);
  }
  try {
    const res = await request("GET", `/documents/${encodeURIComponent(id)}/events`);
    return Array.isArray(res) ? res : res?.items ?? [];
  } catch (e) {
    const routeMissing = e instanceof ApiError && ((e.status === 404 && e.code !== "not_found") || [405, 501].includes(e.status));
    if (routeMissing) throw new ApiError(e.status, "not_implemented", "실행 기록 API 준비 중");
    throw e;
  }
}

// 보고서 내려받기(D7a). 실패하면 이유를 숨기지 않고 ApiError 를 던진다(401은 로그인, 5xx·미구현은 화면이 안내).
// 브라우저 인쇄는 printPage() 로 따로 고른다(v2 5절). format: pdf | hwpx(한글, 월간만 — 주간은 be 501).
// 404 not_found 는 문서 없음. 보고서(report: true)의 경로 없음(404 "Not Found"·405)·501(그 종류 템플릿 없음)은 not_implemented.
// 스크랩: be 가 출력하지 않는다(501 not_implemented, #100) → unsupported. 목업은 mock.
async function exportError(res, report) {
  const detail = (await res.json().catch(() => ({}))).detail ?? {};
  if (res.status === 401) notifyUnauthorized();
  const missingDoc = res.status === 404 && detail.error_code === "not_found";
  const unsupported = !report && res.status === 501;
  const code = missingDoc ? "not_found" : unsupported ? "unsupported"
    : [404, 405, 501].includes(res.status) ? "not_implemented" : detail.error_code ?? "export_failed";
  return new ApiError(res.status, code, detail.message ?? res.statusText);
}

async function downloadExport(id, title, { report = false, format }) {
  if (USE_MOCK) throw new ApiError(501, "mock", `목업에는 ${format.toUpperCase()} 파일이 없어요`);
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}/export?format=${format}`);
  if (!res.ok) throw await exportError(res, report);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: `${title || id}.${format}` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const downloadPdf = (id, title, { report = false } = {}) => downloadExport(id, title, { report, format: "pdf" });
export const downloadHwpx = (id, title) => downloadExport(id, title, { report: true, format: "hwpx" });

export const printPage = () => window.print();

// 보고서 화면 미리 보기(be export format=html&preview=true, #163): PDF 와 같은 템플릿의 HTML 문자열.
// 출력이 아니어서 be 가 출력 완료 기록을 남기지 않는다(근거 화면 출력 이력·PDF 출력 횟수에 들지 않음). 오류는 내려받기와 같은 코드.
export async function getReportPreview(id) {
  if (USE_MOCK) throw new ApiError(501, "mock", "목업에는 미리 보기가 없어요");
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}/export?format=html&preview=true`);
  if (!res.ok) throw await exportError(res, true);
  return res.text();
}

export const PREVIEW_ERROR_TEXT = {
  not_implemented: "이 보고서의 미리 보기는 아직 준비 중이에요. PDF를 내려받아 보세요.",
  mock: "목업 화면에는 미리 보기가 없어요.",
  not_found: "문서를 찾을 수 없어요. 목록에서 다시 열어 주세요.",
  export_failed: "미리 보기를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.",
};

export const PDF_ERROR_TEXT = {
  not_implemented: "이 보고서의 PDF 출력은 아직 준비 중이에요. 지금은 브라우저 인쇄를 쓰세요.",
  unsupported: "스크랩은 PDF 출력을 지원하지 않아요. 브라우저 인쇄를 쓰세요.",
  mock: "목업 화면에는 PDF가 없어요. 브라우저 인쇄를 쓰세요.",
  not_found: "문서를 찾을 수 없어요. 목록에서 다시 열어 주세요.",
  export_failed: "PDF를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.",
};

export const HWPX_ERROR_TEXT = {
  not_implemented: "한글(HWPX) 내려받기는 월간 보고서만 지원해요. PDF를 쓰세요.",
  mock: "목업 화면에는 한글 파일이 없어요. PDF 또는 브라우저 인쇄를 쓰세요.",
  not_found: "문서를 찾을 수 없어요. 목록에서 다시 열어 주세요.",
  export_failed: "한글(HWPX) 파일을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.",
};

// 보관함 목록(D1). scope: all|mine|team, kind: ""(전체)|question|alarm|report → category·format 으로 바꾼다.
const KIND_QUERY = { question: { category: "question", format: "scrap" }, alarm: { category: "alarm", format: "scrap" }, report: { format: "report" } };
export async function listDocuments({ scope = "all", kind = "", start, end, q, page }) {
  const k = KIND_QUERY[kind] ?? {};
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.list({ scope, ...k, start, end, q, page });
  }
  return request("GET", "/documents", { query: { scope, category: k.category, format: k.format, start, end, q, page, size: 10 } });
}
// 검증 로그 상단 지표(L1). 조회 기간을 같이 보낸다.
export async function getLogSummary({ start, end }) {
  if (USE_MOCK) {
    await sleep(200);
    return mockLogs.summary({ start, end });
  }
  return request("GET", "/logs/summary", { query: { start, end } });
}

// 검증 로그 목록(L2): result(반복) · model · q · start · end · page · size
export async function listLogs({ result, model, q, start, end, page }) {
  if (USE_MOCK) {
    await sleep(300);
    return mockLogs.list({ result, model, q, start, end, page });
  }
  return request("GET", "/logs", { query: { result, model, q, start, end, page, size: 10 } });
}

// 로그 상세(L3)
export async function getLog(queryId) {
  if (USE_MOCK) {
    await sleep(300);
    return mockLogs.get(queryId);
  }
  return request("GET", `/logs/${encodeURIComponent(queryId)}`);
}

// 알림(A1 요약·A2 목록·A3 상세, be routes_alarms.py). filter: { types, level, facilityId, start, end }
// types 는 화면이 정한 "보여 줄 유형" 목록이다(lib/alarms.js shownTypes). 비워 보내면 be 는 모든 유형을 준다.
const alarmQuery = ({ types, level, facilityId, start, end } = {}) => ({
  type: types?.length ? types : undefined, level: level || undefined, facility_id: facilityId ? [facilityId] : undefined, start: start || undefined, end: end || undefined,
});

export async function getAlarmSummary(filter) {
  if (USE_MOCK) {
    await sleep(200);
    return mockAlarms.summary(alarmQuery(filter));
  }
  return request("GET", "/alarms/summary", { query: alarmQuery(filter) });
}

export async function listAlarms({ page = 1, ...filter }) {
  const query = { ...alarmQuery(filter), page, size: 10 };
  if (USE_MOCK) {
    await sleep(300);
    return mockAlarms.list(query);
  }
  return request("GET", "/alarms", { query });
}

export async function getAlarm(id) {
  if (USE_MOCK) {
    await sleep(300);
    return mockAlarms.get(id);
  }
  return request("GET", `/alarms/${encodeURIComponent(id)}`);
}

// 알림 1건 스크랩(D3). 응답 { document_ids }.
export async function scrapAlarm(detail) {
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.createAlarmScrap(detail);
  }
  return request("POST", "/documents/scraps", { body: { source: { type: "alarm", alarm_id: detail.alarm.id } } });
}
