import { ArrowLeft, Code2, Info, MessagesSquare, Pencil } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { getLog } from "../api/queries.js";
import AskBox from "../components/AskBox.jsx";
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
export default function LogDetail({ onAsk }) {
  const { queryId } = useParams();
  const { state } = useLocation();
  const log = useLoad(() => getLog(queryId), queryId);
  const back = `/logs${state?.listSearch ? `?${state.listSearch}` : ""}`;
  const d = log.data;

  return (
    <div className="w-page w-page--narrow">
      <div><Link to={back} className="rv-back"><ArrowLeft size={14} aria-hidden="true" /> 검증로그 목록</Link></div>
      {log.status === "loading" && <p className="w-loading">로그를 불러오는 중이에요.</p>}
      {log.status === "error" && (
        <section className="w-card" role="alert">
          <h2>{log.error?.status === 404 ? "이 질문의 로그를 찾을 수 없어요" : "로그를 불러오지 못했어요"}</h2>
          {log.error?.status !== 404 && <div><button type="button" className="h-btn h-btn--plain" onClick={log.reload}>다시 불러오기</button></div>}
        </section>
      )}
      {d && <Body d={d} queryId={queryId} onAsk={onAsk} />}
    </div>
  );
}

// 실행 정보·검사 결과·도구 호출(출처)·최종 응답을 같은 모양의 탭과 표로 둔다. 인자 JSON·원본 JSON 같은 긴 원문은 펼쳐 본다.
const TABS = [["run", "처리 단계·실행 정보"], ["checks", "검사 결과"], ["tools", "도구 호출(출처)"], ["answer", "최종 응답"]];

// "질문 수정"은 메인으로 가지 않고 아래에 원래 질문을 채운 상자를 연다. 원래 질문의 참고 자료(삭제된 것 빼고) 또는
// 설비·기간 조건을 그대로 함께 보낸다(참고 자료가 있으면 scope 는 보내지 않음, be queries.py).
function Body({ d, queryId, onAsk }) {
  const [tab, setTab] = useState("run");
  const [editing, setEditing] = useState(false);
  const askInput = useRef(null);
  const refs = (d.references ?? []).filter((r) => r.status !== "deleted").map(({ type, id }) => ({ type, id }));
  const s = d.scope;
  const reaskOpts = refs.length ? { references: refs }
    : { scope: s ? { facilityIds: s.facility_ids ?? [], start: s.period?.start ?? null, end: s.period?.end ?? null } : null };
  const reaskNote = refs.length ? `원래 질문의 참고 자료를 그대로 함께 보냅니다${refs.length < d.references.length ? "(삭제된 자료는 뺌)" : ""}.`
    : s ? "원래 질문의 설비·기간 조건을 그대로 함께 보냅니다." : "원래 질문처럼 조건 없이 보냅니다.";
  const a = d.answer;
  const bannerText = d.result === "blocked" ? d.blocked?.reason || "검증을 통과하지 못해 답을 보여 주지 않았어요."
    : d.result === "failed" ? ERROR_TEXT[d.error?.error_code] ?? d.error?.message ?? "시스템 오류" : a?.answer_summary ?? "—";

  return (
    <>
      <header className="w-head">
        <h1>질문 처리 근거</h1>
        <p>사용자 질문 · <strong className="w-ink">{d.question}</strong></p>
      </header>

      <section className={`w-banner w-banner--${TONE[d.result] ?? "neutral"}`}>
        <ResultChip result={d.result} />
        {a?.status && <AnswerChip status={a.status} />}
        <strong>{bannerText}</strong>
      </section>

      <section className="w-card">
        <div className="al-tabs" role="tablist">
          {TABS.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "is-on" : ""} onClick={() => setTab(k)}>{label}</button>)}
        </div>
        <div role="tabpanel">
          {tab === "run" && <Run d={d} />}
          {tab === "checks" && <Checks v={d.validation ?? {}} tries={d.attempts ?? []} />}
          {tab === "tools" && <Tools tools={d.tool_calls ?? []} />}
          {tab === "answer" && <Final d={d} a={a} />}
        </div>
      </section>

      <div className="w-actions">
        <details className="w-more w-more--json"><summary><Code2 size={14} aria-hidden="true" /> 원본 JSON 보기</summary><pre className="w-json">{JSON.stringify(d, null, 2)}</pre></details>
        <Link className="h-btn h-btn--plain" to={`/questions/answer?q=${encodeURIComponent(queryId)}`}><MessagesSquare size={16} aria-hidden="true" /> 답 보기</Link>
        <button type="button" className="h-btn h-btn--plain" onClick={() => { setEditing(true); askInput.current?.focus(); }}><Pencil size={16} aria-hidden="true" /> 질문 수정</button>
      </div>
      {editing && (
        <AskBox label="질문 수정" initial={d.question} submitLabel="다시 묻기" placeholder="고친 질문을 입력하세요" inputRef={askInput} autoFocus
          note={reaskNote} onSubmit={(q) => onAsk(q, reaskOpts)} />
      )}
    </>
  );
}

function Run({ d }) {
  const env = d.env ?? {};
  return (
    <div className="w-grid2">
      <div className="w-box">
        <p className="w-sub">처리 단계 <span className="h-muted">· 단계별 걸린 시간</span></p>
        <div className="w-steps">
          {STEPS.map(([k, name]) => {
            const ms = d.timing_ms?.[k];
            return <div key={k} className={ms != null ? "is-done" : ""}><i>{ms != null ? "✓" : "—"}</i><b>{name}</b><small>{sec(ms)}</small></div>;
          })}
        </div>
        {!d.timing_ms && <p className="w-info"><Info size={16} aria-hidden="true" /> 단계 기록이 없어요. 실제 기록이 있을 때만 표시합니다.</p>}
      </div>
      <div className="w-box">
        <p className="w-sub">실행 정보</p>
        <dl className="w-kv">
          <dt>실행 일시</dt><dd>{formatDateTime(d.at)}</dd>
          <dt>사용자</dt><dd>{d.user ? `${d.user.name ?? d.user.login_id}${d.user.team ? ` · ${d.user.team}` : ""}` : "—"}{d.auth_method ? ` (${d.auth_method})` : ""}</dd>
          <dt>모델</dt><dd>{env.model ?? "—"}{env.ext_llm_model ? ` · 확장 ${env.ext_llm_model}` : ""}</dd>
          <dt>프롬프트 버전</dt><dd>{env.prompt_version ?? "—"}</dd>
          <dt>응답시간 · 재시도</dt><dd>{sec(env.latency_ms)} · {env.retry_count ?? "—"}회</dd>
          <dt>질문 조건</dt><dd>{d.scope ? `${d.scope.facility_ids?.join(", ") || "전체 설비"}${d.scope.period ? ` · ${formatPeriod(d.scope.period.start, d.scope.period.end)}` : ""}` : "없음"}</dd>
          <dt>참고 자료</dt><dd>{d.references?.length ? d.references.map((r) => `${r.title ?? r.id}${r.status === "deleted" ? "(삭제됨)" : ""}`).join(", ") : "없음"}</dd>
          <dt>query_id</dt><dd><code className="w-code">{d.query_id}</code></dd>
        </dl>
      </div>
    </div>
  );
}

function Checks({ v, tries }) {
  return (
    <>
      <p className="h-muted">미실행·미조회 항목을 통과로 표시하지 않습니다. 검사 통과는 이 검사 기준의 통과이며 답의 모든 사실을 보증하지 않습니다.</p>
      <div className="w-table">
        <div className="w-row w-row--head" style={{ gridTemplateColumns: "160px 1fr 100px" }}><span>검사 항목</span><span>설명</span><span>결과</span></div>
        {CHECKS.map(([k, name, desc]) => (
          <div key={k} className="w-row" style={{ gridTemplateColumns: "160px 1fr 100px" }}>
            <strong>{name}</strong><span className="h-muted">{desc}</span>
            <span>{v[k] === true ? <span className="w-chip w-chip--ok">통과</span> : v[k] === false ? <span className="w-chip w-chip--blocked">실패</span> : <span className="w-chip">기록 없음</span>}</span>
          </div>
        ))}
      </div>
      {tries.length > 0 && (
        <div className="w-table">
          <div className="w-row w-row--head" style={{ gridTemplateColumns: "100px 100px 1fr 90px" }}><span>시도</span><span>결과</span><span>걸린 규칙</span><span className="w-r">시간</span></div>
          {tries.map((t) => (
            <div key={t.n} className="w-row" style={{ gridTemplateColumns: "100px 100px 1fr 90px" }}>
              <span>{t.n}차</span><span>{t.result === "pass" ? "통과" : "실패"}</span>
              <span className="w-cut h-muted">{t.rule_errors?.length ? t.rule_errors.join(", ") : "—"}</span><span className="w-num w-r">{sec(t.ms)}</span>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

// 근거 행 수·시간 열은 값이 하나라도 있을 때만 보인다(지금 추적 기록에는 없어 늘 숨는다. 값이 들어오면 FE 수정 없이 나타난다)
function Tools({ tools }) {
  if (!tools.length) return <p className="h-muted">도구 호출 기록이 아직 없어요(ai 로그 연결 뒤 표시).</p>;
  const showRows = tools.some((t) => t.row_count != null);
  const showMs = tools.some((t) => t.ms != null);
  const cols = ["190px", "1fr", showRows && "110px", showMs && "80px"].filter(Boolean).join(" ");
  return (
    <>
      <p className="h-muted">숫자는 도구(코드)가 제공 데이터에서 계산합니다. 인자는 펼쳐 봅니다.{!showRows && " 근거로 읽은 행 수는 [답 보기]의 근거 목록에서 볼 수 있어요."}</p>
      <div className="w-table">
        <div className="w-row w-row--head" style={{ gridTemplateColumns: cols }}>
          <span>도구</span><span>인자</span>{showRows && <span className="w-r">근거 행 수</span>}{showMs && <span className="w-r">시간</span>}
        </div>
        {tools.map((t, i) => (
          <div key={i} className="w-row w-row--top" style={{ gridTemplateColumns: cols }}>
            <code className="w-code">{t.tool}</code>
            <details className="w-more"><summary>인자 보기</summary><span>{JSON.stringify(t.args ?? {}, null, 1)}</span></details>
            {showRows && <span className="w-num w-r">{dashNum(t.row_count)}</span>}{showMs && <span className="w-num w-r">{toolTime(t.ms)}</span>}
          </div>
        ))}
      </div>
    </>
  );
}

// 도구 호출 하나는 보통 1ms 안팎이라 초로 반올림하면 늘 "0초"다. 1초 미만은 ms 로 쓴다
const toolTime = (ms) => (ms == null ? "—" : ms >= 1000 ? sec(ms) : ms < 1 ? "1ms 미만" : `${formatRaw(Math.round(ms))}ms`);

function Final({ d, a }) {
  if (!a) return <p className="h-muted">답이 없어요({RESULT_CHIP[d.result]?.label ?? d.result}).</p>;
  return (
    <>
      <div className="w-grid2">
        <div className="w-box"><p className="w-sub">요약</p><p style={{ margin: 0 }}>{a.answer_summary}</p></div>
        <div className="w-box">
          <p className="w-sub">근거와 한계</p>
          <span className="h-muted">근거 {a.evidence?.length ?? 0}건 · 수치 {a.figures?.length ?? 0}개</span>
          <ul className="w-caveats">{(a.data_caveats ?? []).map((c) => <li key={c}><strong>{CAVEAT_LABEL[c]?.label ?? c}</strong><span className="h-muted">{CAVEAT_LABEL[c]?.text}</span></li>)}</ul>
          {!(a.data_caveats ?? []).length && <span className="h-muted">해당하는 데이터 한계 없음</span>}
          {(a.data_caveats ?? []).length > 0 && <details className="w-more"><summary>한계 코드 보기</summary><code>{a.data_caveats.join(", ")}</code></details>}
        </div>
      </div>
      {d.documents?.length > 0 && <p className="h-muted">이 질문으로 만든 문서: {d.documents.map((doc) => <Link key={doc.id} to={`/docs/${encodeURIComponent(doc.id)}`} className="h-link">{doc.title ?? doc.id}</Link>)}</p>}
    </>
  );
}

const dashNum = (v) => (v == null ? "—" : formatRaw(v));
