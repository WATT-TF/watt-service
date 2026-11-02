import { ArrowLeft, Code2, FileText, FolderOpen, Info, ListChecks, Pencil, Wrench } from "lucide-react";
import { Fragment, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { getLog } from "../api/queries.js";
import { AnswerChip, ResultChip } from "../components/WChips.jsx";
import { RESULT_CHIP } from "../lib/chips.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { CAVEAT_LABEL, ERROR_TEXT, formatPeriod, formatRaw } from "../lib/labels.js";

const sec = (ms) => (ms == null ? "—" : `${formatRaw(Math.round(ms / 100) / 10)}초`);
const STEPS = [["plan", "계획"], ["tools", "도구"], ["compose", "응답"], ["validate", "검증"]];
const CHECKS = [
  ["schema_ok", "스키마 검사", "06 답변 스키마를 지키는지"],
  ["figures_traceable", "근거 연결", "요약의 숫자가 모두 figures·근거와 이어지는지"],
  ["caveats_applied", "한계 표기", "해당하는 데이터 한계 코드를 모두 넣었는지"],
];
const TONE = { pass: "ok", retry_pass: "ok", refused: "neutral", blocked: "blocked", failed: "failed" };

// 검증 상세: 질문 하나가 어떤 단계·도구·검증을 거쳤는지. 기록이 없는 칸은 통과로 채우지 않고 "—"로 둔다.
export default function LogDetail() {
  const { queryId } = useParams();
  const navigate = useNavigate();
  const { state } = useLocation();
  const log = useLoad(() => getLog(queryId), queryId);
  const [json, setJson] = useState(false);
  const back = `/logs${state?.listSearch ? `?${state.listSearch}` : ""}`;
  const d = log.data;

  return (
    <div className="w-page w-page--narrow">
      <div><Link to={back} className="h-btn h-btn--plain"><ArrowLeft size={18} aria-hidden="true" /> 검증로그 목록으로</Link></div>
      {log.status === "loading" && <p className="w-loading">로그를 불러오는 중이에요.</p>}
      {log.status === "error" && (
        <section className="w-card" role="alert">
          <h2>{log.error?.status === 404 ? "이 질문의 로그를 찾을 수 없어요" : "로그를 불러오지 못했어요"}</h2>
          {log.error?.status !== 404 && <div><button type="button" className="h-btn h-btn--plain" onClick={log.reload}>다시 불러오기</button></div>}
        </section>
      )}
      {d && <Body d={d} json={json} setJson={setJson} onEdit={() => navigate("/", { state: { question: d.question } })} />}
    </div>
  );
}

function Body({ d, json, setJson, onEdit }) {
  const a = d.answer;
  const v = d.validation ?? {};
  const env = d.env ?? {};
  const tools = d.tool_calls ?? [];
  const tries = d.attempts ?? [];
  const bannerText = d.result === "blocked" ? d.blocked?.reason || "검증을 통과하지 못해 답을 보여 주지 않았어요."
    : d.result === "failed" ? ERROR_TEXT[d.error?.error_code] ?? d.error?.message ?? "시스템 오류" : a?.answer_summary ?? "—";

  return (
    <>
      <header className="w-head" style={{ justifyItems: "center", textAlign: "center" }}><h1>질문 처리 근거</h1></header>
      <section className="w-card" style={{ gridTemplateColumns: "auto 1fr", alignItems: "center" }}>
        <span className="w-badge">사용자 질문</span><strong style={{ fontSize: 18 }}>{d.question}</strong>
      </section>

      <section className={`w-banner w-banner--${TONE[d.result] ?? "neutral"}`}>
        <ResultChip result={d.result} />
        {a?.status && <AnswerChip status={a.status} />}
        <strong>{bannerText}</strong>
      </section>

      <div className="w-split w-card">
        <div style={{ display: "grid", gap: 14, alignContent: "start" }}>
          <p className="w-sub"><Info size={18} aria-hidden="true" /> 처리 단계 <span className="h-muted">· 단계별 걸린 시간</span></p>
          <div className="w-steps">
            {STEPS.map(([k, name]) => {
              const ms = d.timing_ms?.[k];
              return <div key={k} className={ms != null ? "is-done" : ""}><i>{ms != null ? "✓" : "—"}</i><b>{name}</b><small>{sec(ms)}</small></div>;
            })}
          </div>
          {!d.timing_ms && <p className="w-info"><Info size={18} aria-hidden="true" /> 단계 기록이 없어요. 실제 기록이 있을 때만 표시합니다.</p>}
          {tries.length > 0 && (
            <dl className="w-kv">{tries.map((t) => <Fragment key={t.n}><dt>{t.n}차 시도</dt><dd>{t.result === "pass" ? "통과" : "실패"}{t.rule_errors?.length ? ` · ${t.rule_errors.join(", ")}` : ""}{t.ms != null ? ` · ${sec(t.ms)}` : ""}</dd></Fragment>)}</dl>
          )}
        </div>
        <div style={{ display: "grid", gap: 14, alignContent: "start" }}>
          <p className="w-sub"><FileText size={18} aria-hidden="true" /> 실행 정보</p>
          <dl className="w-kv">
            <dt>실행 일시</dt><dd>{formatDateTime(d.at)}</dd>
            <dt>사용자</dt><dd>{d.user ? `${d.user.name ?? d.user.login_id}${d.user.team ? ` · ${d.user.team}` : ""}` : "—"}{d.auth_method ? ` (${d.auth_method})` : ""}</dd>
            <dt>모델</dt><dd>{env.model ?? "—"}{env.ext_llm_model ? ` · 확장 ${env.ext_llm_model}` : ""}</dd>
            <dt>프롬프트 버전</dt><dd>{env.prompt_version ?? "—"}</dd>
            <dt>응답시간 · 재시도</dt><dd>{sec(env.latency_ms)} · {env.retry_count ?? "—"}회</dd>
            <dt>query_id</dt><dd><code>{d.query_id}</code></dd>
          </dl>
          <p className="w-sub"><FolderOpen size={18} aria-hidden="true" /> 질문 조건·참고 자료</p>
          <dl className="w-kv">
            <dt>조건</dt><dd>{d.scope ? `${d.scope.facility_ids?.join(", ") || "—"} · ${formatPeriod(d.scope.period?.start, d.scope.period?.end)}` : "없음"}</dd>
            <dt>참고 자료</dt><dd>{d.references?.length ? d.references.map((r) => `${r.title ?? r.id}${r.status === "deleted" ? "(삭제됨)" : ""}`).join(", ") : "없음"}</dd>
          </dl>
        </div>
      </div>

      <section className="w-card">
        <div className="w-card__title"><h2><ListChecks size={20} aria-hidden="true" /> 검증 항목별 결과</h2><span className="h-muted">미실행·미조회 항목을 통과로 표시하지 않습니다.</span></div>
        <div className="w-table">
          <div className="w-row w-row--head" style={{ gridTemplateColumns: "180px 1fr 120px" }}><span>검사 항목</span><span>설명</span><span>결과</span></div>
          {CHECKS.map(([k, name, desc]) => (
            <div key={k} className="w-row" style={{ gridTemplateColumns: "180px 1fr 120px" }}>
              <strong>{name}</strong><span className="h-muted">{desc}</span>
              <span>{v[k] === true ? <span className="w-chip w-chip--ok">통과</span> : v[k] === false ? <span className="w-chip w-chip--blocked">실패</span> : "—"}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="w-card">
        <div className="w-card__title"><h2><Wrench size={20} aria-hidden="true" /> 도구 호출</h2><span className="h-muted">숫자는 도구(코드)가 계산합니다.</span></div>
        {tools.length ? (
          <div className="w-table">
            <div className="w-row w-row--head" style={{ gridTemplateColumns: "200px 1fr 120px 100px" }}><span>도구</span><span>인자</span><span>근거 행 수</span><span>시간</span></div>
            {tools.map((t, i) => (
              <div key={i} className="w-row" style={{ gridTemplateColumns: "200px 1fr 120px 100px" }}>
                <code>{t.tool}</code><span className="w-cut h-muted">{JSON.stringify(t.args ?? {})}</span><span className="w-num">{dashNum(t.row_count)}</span><span className="w-num">{sec(t.ms)}</span>
              </div>
            ))}
          </div>
        ) : <p className="h-muted">도구 호출 기록이 아직 없어요(ai 로그 연결 뒤 표시).</p>}
      </section>

      <section className="w-card">
        <div className="w-card__title"><h2><FileText size={20} aria-hidden="true" /> 최종 응답</h2>{a?.status && <AnswerChip status={a.status} />}</div>
        {a ? (
          <div className="w-grid2">
            <div className="w-box"><p className="w-sub">요약</p><p style={{ margin: 0 }}>{a.answer_summary}</p></div>
            <div className="w-box">
              <p className="w-sub">근거와 한계</p>
              <span className="h-muted">근거 {a.evidence?.length ?? 0}건 · 수치 {a.figures?.length ?? 0}개</span>
              <ul className="w-caveats">{(a.data_caveats ?? []).map((c) => <li key={c}><strong>{CAVEAT_LABEL[c]?.label ?? c}</strong><code>{c}</code></li>)}</ul>
              {!(a.data_caveats ?? []).length && <span className="h-muted">해당하는 데이터 한계 없음</span>}
            </div>
          </div>
        ) : <p className="h-muted">답이 없어요({RESULT_CHIP[d.result]?.label ?? d.result}).</p>}
        {d.documents?.length > 0 && <p className="h-muted">이 질문으로 만든 문서: {d.documents.map((doc) => <Link key={doc.id} to={`/docs/${encodeURIComponent(doc.id)}`} className="h-link">{doc.title ?? doc.id}</Link>)}</p>}
        <div className="w-actions">
          <button type="button" className="h-btn h-btn--plain" onClick={onEdit}><Pencil size={18} aria-hidden="true" /> 질문 수정</button>
          <button type="button" className="h-btn h-btn--primary" aria-expanded={json} onClick={() => setJson(!json)}><Code2 size={18} aria-hidden="true" /> 원본 JSON {json ? "닫기" : "보기"}</button>
        </div>
        {json && <pre className="w-json">{JSON.stringify(d, null, 2)}</pre>}
      </section>
    </>
  );
}

const dashNum = (v) => (v == null ? "—" : formatRaw(v));
