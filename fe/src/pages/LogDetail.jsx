import { useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";

import { getLog } from "../api/queries.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { ERROR_TEXT, RESULT_LABEL, formatRaw } from "../lib/labels.js";

const sec = (ms) => (ms == null ? "–" : `${formatRaw(Math.round(ms / 100) / 10)}초`);

// 처리 단계 4개(02 3-3). 결과 칸은 그 단계에서 알 수 있는 것만.
const STEPS = [
  { key: "plan", name: "계획(plan)", desc: "범위 판정 · 도구 호출 계획" },
  { key: "tools", name: "도구 실행(tools)", desc: "데이터 조회 · 계산(코드)" },
  { key: "compose", name: "응답 생성(compose)", desc: "계산값 없이 문장만" },
  { key: "validate", name: "검증(validate)", desc: "스키마 · 근거 · 한계 코드" },
];

const CHECKS = [
  { key: "schema_ok", desc: "06 스키마 통과" },
  { key: "figures_traceable", desc: "요약의 모든 숫자가 figures에 있음" },
  { key: "caveats_applied", desc: "해당 한계 코드가 모두 포함됨" },
];

const tryName = (n) => (n === 1 ? "1차" : `${n}차 (재시도 ${n - 1})`);

// 조건 칸: 설비 · 기간 · 지표 순으로 args 를 한 줄로
function argsText(args = {}) {
  const { facility_ids: ids, start, end, metric, ...rest } = args;
  return [
    ids?.length ? ids.join(", ") : null,
    start || end ? `${start ?? ""} ~ ${end ?? ""}` : null,
    metric,
    ...Object.entries(rest).map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(",") : v}`),
  ].filter(Boolean).join(" · ");
}

function Section({ n, title, children }) {
  return (
    <section className="poc-card">
      <h2 className="poc-subheading" style={{ margin: 0 }}>{n}. {title}</h2>
      {children}
    </section>
  );
}

// LOGS detail: 질문 하나가 어떤 데이터와 처리·검증 단계를 거쳤는지. 차단·시스템 오류도 같은 화면.
export default function LogDetail() {
  const { queryId } = useParams();
  const navigate = useNavigate();
  const { state } = useLocation();
  const listSearch = state?.listSearch ?? "";
  const log = useLoad(() => getLog(queryId), queryId);
  const [showDraft, setShowDraft] = useState(false);
  const d = log.data;

  const failed = d?.result === "failed";
  const blocked = d?.result === "blocked";
  const v = d?.validation;
  const toolRows = d?.tool_calls ?? [];
  const attempts = d?.attempts ?? [];
  const stepResult = {
    plan: d?.timing_ms ? "통과" : "–",
    tools: toolRows.length ? `${formatRaw(toolRows.reduce((sum, t) => sum + (t.row_count ?? 0), 0))}행` : "–",
    compose: d?.timing_ms ? "통과" : "–",
    validate: d?.env?.retry_count ? `재시도 ${d.env.retry_count}회` : d?.timing_ms ? "통과" : "–",
  };

  return (
    <div className="page">
      <div className="poc-card poc-card--dense collapse-bar">
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={() => navigate(`/logs${listSearch ? `?${listSearch}` : ""}`)}>← 돌아가기</button>
        <span className="poc-body-sm"><strong>검증 로그</strong> <span className="poc-muted">목록으로 돌아가기</span></span>
      </div>

      {log.status === "loading" && <p className="poc-body-sm poc-muted" role="status">로그를 불러오는 중이에요</p>}
      {log.status === "error" && (
        <div className="poc-card" role="alert">
          <h2 className="poc-heading" style={{ margin: 0 }}>{log.error?.status === 404 ? "이 질문의 로그를 찾을 수 없어요" : "로그를 불러오지 못했어요"}</h2>
          {log.error?.status !== 404 && <div><button type="button" className="poc-btn poc-btn--secondary" onClick={log.reload}>다시 불러오기</button></div>}
        </div>
      )}

      {d && (
        <>
          <section className="poc-card">
            <div><span className={`poc-chip ${RESULT_LABEL[d.result]?.chip ?? ""}`}>{RESULT_LABEL[d.result]?.label ?? d.result}</span></div>
            <h1 className="poc-heading" style={{ margin: 0 }}>{d.question}</h1>
            <p className="poc-caption poc-muted" style={{ margin: 0 }}>
              실행 일시 {formatDateTime(d.at)}:{new Date(d.at).toISOString().slice(17, 19)} · query_id <span className="poc-mono">{d.query_id}</span>
              {failed && <> · 오류 코드 <span className="poc-mono">{d.error?.error_code ?? "–"}</span></>}
            </p>
          </section>

          <Section n={1} title="실행 환경">
            <div className="tiles tiles--3">
              <div className="tile"><span className="poc-caption poc-muted">모델 (model)</span><strong>{d.env?.model ?? "–"}</strong></div>
              <div className="tile"><span className="poc-caption poc-muted">프롬프트 버전 (prompt_version)</span><strong>{d.env?.prompt_version ?? "–"}</strong></div>
              <div className="tile"><span className="poc-caption poc-muted">응답 시간</span><strong>{sec(d.env?.latency_ms)} (재시도 {d.env?.retry_count ?? "–"}회)</strong></div>
            </div>
          </Section>

          <Section n={2} title="처리 단계">
            {d.timing_ms ? (
              <div className="poc-table-wrap">
                <table className="poc-table">
                  <thead><tr><th>순서</th><th>단계</th><th>결과</th><th className="poc-num">소요</th></tr></thead>
                  <tbody>
                    {STEPS.map((st, i) => (
                      <tr key={st.key}>
                        <td>{i + 1}</td>
                        <td>{st.name} <span className="poc-caption poc-muted">· {st.desc}</span></td>
                        <td>{stepResult[st.key]}</td>
                        <td className="poc-num poc-mono">{sec(d.timing_ms[st.key])}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>–</p>}
          </Section>

          <Section n={3} title="참고 데이터">
            {toolRows.length ? (
              <div className="poc-table-wrap">
                <table className="poc-table">
                  <thead><tr><th>도구</th><th>조건 (설비·기간·지표)</th><th className="poc-num">기대 레코드</th><th className="poc-num">근거 행 수</th></tr></thead>
                  <tbody>
                    {toolRows.map((t, i) => (
                      <tr key={i}>
                        <td className="poc-mono">{t.tool}</td>
                        <td className="poc-caption">{argsText(t.args)}</td>
                        <td className="poc-num">{t.expected ? `${formatRaw(t.expected.value)} ${t.expected.unit ?? ""}` : "–"}</td>
                        <td className="poc-num">{t.row_count ?? "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>–</p>}
          </Section>

          <Section n={4} title="검증 결과">
            <div className="poc-table-wrap">
              <table className="poc-table">
                <tbody>
                  {CHECKS.map((c) => (
                    <tr key={c.key}>
                      <td className="poc-mono">{c.key}</td>
                      <td>{c.desc}</td>
                      <td className="poc-mono">{v ? String(v[c.key]) : "–"}</td>
                    </tr>
                  ))}
                  <tr>
                    <td className="poc-mono">rule_errors</td>
                    <td>규칙 위반 목록</td>
                    <td>{v ? `${v.rule_errors?.length ?? 0}건` : "–"}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            {!failed && (
              <p className="poc-body-sm" style={{ margin: 0 }}>
                재시도 <span className="poc-mono">retry_count</span> {d.env?.retry_count ?? "–"} / 최대 2회 · 2회 재시도 후에도 실패하면 차단
                {v?.rule_errors?.length ? <> · 사유 {v.rule_errors.join(", ")}</> : null}
                {" "}· 최종 상태 <strong>{blocked ? "차단" : "통과"}</strong>
              </p>
            )}
            {attempts.length > 0 && (
              <>
                <h3 className="poc-label" style={{ margin: 0 }}>시도별 결과</h3>
                <div className="poc-table-wrap">
                  <table className="poc-table">
                    <thead><tr><th>시도</th><th>결과</th><th>걸린 검사 · rule_errors</th><th className="poc-num">소요</th></tr></thead>
                    <tbody>
                      {attempts.map((a) => (
                        <tr key={a.n}>
                          <td>{tryName(a.n)}</td>
                          <td>{a.result === "pass" ? "통과" : "실패"}</td>
                          <td className="poc-caption">{a.rule_errors?.length ? a.rule_errors.join(", ") : "—"}</td>
                          <td className="poc-num poc-mono">{sec(a.ms)}</td>
                        </tr>
                      ))}
                      {!blocked && attempts.length < 3 && (
                        <tr className="poc-muted">
                          <td>{tryName(attempts.length + 1)}</td>
                          <td>—</td>
                          <td className="poc-caption">통과해서 실행하지 않음</td>
                          <td className="poc-num">—</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </Section>

          <Section n={5} title="최종 응답">
            {d.answer && (
              <dl className="final">
                <dt>요약</dt><dd>{d.answer.answer_summary}</dd>
                <dt>수치</dt><dd>figures 항목 {d.answer.figures?.length ?? 0}개</dd>
                <dt>근거</dt><dd>evidence 항목 {d.answer.evidence?.length ?? 0}개</dd>
                <dt>한계</dt><dd className="poc-mono">{d.answer.data_caveats?.length ? d.answer.data_caveats.join(", ") : "없음"}</dd>
              </dl>
            )}
            {blocked && (
              <div className="final final--blocked">
                <p style={{ margin: 0 }}><strong>차단</strong> · 최종 응답 없음 · 사용자에게 내보내지 않음</p>
                <p style={{ margin: 0 }}>차단 사유 {d.blocked?.rule_errors?.length ? d.blocked.rule_errors.join(", ") : d.blocked?.reason ?? "–"}</p>
                <p className="poc-caption poc-muted" style={{ margin: 0 }}>사용자 화면 [QUESTIONS answer]에 "답변 차단 · 검증 실패" 카드로 표시 (막힌 이유 한 줄 + 검증로그 보기)</p>
                {d.blocked?.last_draft && (
                  <>
                    <button type="button" className="poc-btn poc-btn--ghost poc-btn--sm" style={{ justifySelf: "start" }} aria-expanded={showDraft}
                      onClick={() => setShowDraft((s) => !s)}>마지막 초안 {showDraft ? "접기" : "펼치기"}</button>
                    {showDraft && (
                      <pre className="poc-body-sm poc-note" style={{ whiteSpace: "pre-wrap", margin: 0 }}>
                        {typeof d.blocked.last_draft === "string" ? d.blocked.last_draft : JSON.stringify(d.blocked.last_draft, null, 2)}
                      </pre>
                    )}
                  </>
                )}
              </div>
            )}
            {failed && (
              <div className="final final--blocked">
                <p style={{ margin: 0 }}>답 없음 · 오류 코드 <span className="poc-mono">[{d.error?.error_code ?? "–"}]</span></p>
                <p className="poc-caption poc-muted" style={{ margin: 0 }}>{ERROR_TEXT[d.error?.error_code] ?? ERROR_TEXT.other_error}</p>
              </div>
            )}
          </Section>
        </>
      )}
    </div>
  );
}
