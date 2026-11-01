// 화면이 쓰는 API 호출 층. 목업/실제 전환은 VITE_USE_MOCK (기본 목업, "false"면 실제 API).
// 에러 형태(HTTP 5xx + detail.error_code / HTTP 200 + state)는 여기서 같은 상태로 바꾼다.
import { ApiError, ask, notifyUnauthorized, request } from "./client.js";
import { mockAnswer, mockAuth, mockDocs, mockLogs, mockStatus, sleep } from "./mock.js";

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== "false";

// 데이터 상태(ST1). 결과 { mode: normal|replay, publicUntil }. ST1 이 아직 없으면 /api/health 로 대신한다(03 2-10).
export const STATUS_POLL_MS = 60_000;
const STATUS_TIMEOUT_MS = 10_000;
const FALLBACK_STATUS = { mode: "normal", publicUntil: "2026-08-31" };

export async function fetchStatus() {
  if (USE_MOCK) {
    await sleep(100);
    return mockStatus();
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), STATUS_TIMEOUT_MS);
  try {
    const res = await request("GET", "/status", { signal: controller.signal });
    return { mode: res.data_basis?.mode ?? "normal", publicUntil: res.data_basis?.public_until ?? FALLBACK_STATUS.publicUntil };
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
  return result;
}

// 결과: { state: "done" | "blocked" | "failed", queryId, elapsedMs, answer?, alternatives?, errorCode?, reason? }
// queryId 는 검증로그 보기(/logs/:queryId)에 쓴다. 서버가 다른 값을 주면 그 값을 따른다(handoff B-13).
// elapsedMs 는 서버 elapsed_ms 가 있으면 그 값, 없으면 화면에서 잰 시간(handoff B-14).
export async function runQuery(args) {
  const startedAt = Date.now();
  const result = await runQueryInner(args);
  return { queryId: args.queryId, elapsedMs: Date.now() - startedAt, ...result };
}

async function runQueryInner({ question, queryId, scope }) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CLIENT_TIMEOUT_MS);
  try {
    if (USE_MOCK) return await mockRun({ question, queryId, scope }, controller.signal);
    const res = await ask(question, queryId, scope, controller.signal);
    const id = res.query_id ?? res.answer?.query_id;
    const withId = (r) => ({
      ...r,
      ...(id ? { queryId: id } : {}),
      ...(res.elapsed_ms != null ? { elapsedMs: res.elapsed_ms } : {}),
      ...(res.alternatives?.length ? { alternatives: res.alternatives } : {}),
    });
    if (res.state === "blocked") return withId({ state: "blocked", reason: res.blocked?.reason, retryCount: res.blocked?.retry_count });
    if (res.state === "failed") return withId({ state: "failed", errorCode: res.error?.error_code ?? "other_error" });
    const answer = res.answer ?? res;
    if (!verified(answer)) return withId({ state: "blocked", reason: (answer?.validation?.rule_errors ?? []).join(", ") });
    return withId({ state: "done", answer });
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

// 월간 보고서 만들기(D4): 만들어지는 즉시 보관함에 저장된다. 응답 { document_ids }.
export async function createMonthlyReport(month) {
  if (USE_MOCK) {
    await sleep(1200);
    return mockDocs.createReport(month);
  }
  return request("POST", "/documents/reports", { body: { report_kind: "monthly", month } });
}

// 문서 1건(D2): 보고서·스크랩 본문과 꼬리 줄.
export async function getDocument(id) {
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.get(id);
  }
  return request("GET", `/documents/${encodeURIComponent(id)}`);
}

// PDF 출력(D7a). 서버 렌더가 없거나 실패하면 브라우저 인쇄로 대신한다(03 2-4).
export async function downloadPdf(id, title) {
  if (!USE_MOCK) {
    try {
      const res = await fetch(`/api/documents/${encodeURIComponent(id)}/export?format=pdf`);
      if (res.ok) {
        const url = URL.createObjectURL(await res.blob());
        const a = Object.assign(document.createElement("a"), { href: url, download: `${title || id}.pdf` });
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        return;
      }
    } catch { /* 아래 인쇄로 */ }
  }
  window.print();
}

// 보관함 목록(D1). V0 는 보관형식·생성 일시·제목 검색·페이지만 쓴다.
// 보관함은 공용(팀 구분 없음)이라 scope=all 을 보내 전체 문서를 받는다(handoff B-6).
export async function listDocuments({ format, start, end, q, page }) {
  if (USE_MOCK) {
    await sleep(300);
    return mockDocs.list({ format, start, end, q, page });
  }
  return request("GET", "/documents", { query: { format, start, end, q, page, size: 10, scope: "all" } });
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
