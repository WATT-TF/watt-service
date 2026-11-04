import { Ban, CalendarDays, CircleCheck, CircleHelp, Info, RefreshCw, Search, ShieldAlert, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { IS_MOCK, getLogSummary, listLogs } from "../api/queries.js";
import FilterSheet from "../components/FilterSheet.jsx";
import WPager from "../components/WPager.jsx";
import { AnswerChip, ResultChip } from "../components/WChips.jsx";
import { PASS_NOTE, RESULT_CHIP } from "../lib/chips.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { formatRaw } from "../lib/labels.js";
import { useIsMobile } from "../lib/mobile.js";

const RESULTS = Object.keys(RESULT_CHIP);
const dash = (v, unit = "") => (v == null ? "—" : `${formatRaw(v)}${unit}`);

function readQuery(p) {
  return {
    result: (p.get("result") ?? "").split(",").filter((r) => RESULTS.includes(r)),
    model: p.get("model") ?? "",
    q: p.get("q") ?? "",
    start: p.get("start") ?? "",
    end: p.get("end") ?? "",
    page: Math.max(1, Number(p.get("page")) || 1),
  };
}
const toParams = (q) => Object.fromEntries(Object.entries(q)
  .filter(([k, v]) => (Array.isArray(v) ? v.length : v) && !(k === "page" && v === 1))
  .map(([k, v]) => [k, Array.isArray(v) ? v.join(",") : String(v)]));

// 상태 구분 도움말(예전 하단 설명 상자). 눌러서 펼치고, 표 공간을 차지하지 않는다.
const HELP = [
  [CircleCheck, "ok", "검사 통과", "답이 만들어지고 스키마·근거·한계 검사를 모두 통과했습니다. 답의 모든 사실을 보증하지는 않습니다."],
  [RefreshCw, "retry", "재시도 후 통과", "검사에 한 번 이상 걸린 뒤 다시 만들어 통과했습니다."],
  [Ban, "", "범위 밖 거절", "제공 데이터 밖이라 수치를 만들지 않았습니다. 정상 동작입니다."],
  [ShieldAlert, "blocked", "검증 차단", "근거 부족·스키마 불일치 등으로 답을 보여 주지 않았습니다."],
  [TriangleAlert, "failed", "시스템 오류", "시간 초과·연결 실패 등으로 답을 만들지 못했습니다."],
];

// inline: 휴대폰 필터 시트 안에서는 접지 않고 목록으로 바로 보인다
function StatusHelp({ inline = false }) {
  const list = (
    <dl>{HELP.map((h) => {
      const [Icon, cls, label, text] = h;
      return <div key={label}><dt><span className={`w-chip${cls ? ` w-chip--${cls}` : ""}`}><Icon aria-hidden="true" />{label}</span></dt><dd>{text}</dd></div>;
    })}</dl>
  );
  if (inline) return <div className="m-help" role="note">{list}</div>;
  return (
    <details className="w-help">
      <summary aria-label="상태 구분 도움말"><CircleHelp size={16} aria-hidden="true" /></summary>
      <div className="w-help__panel" role="note">
        <strong>상태를 이렇게 구분합니다</strong>
        {list}
      </div>
    </details>
  );
}

// 검증로그 · 질문 이력. 범위 밖 거절은 정상 동작이라 차단·오류와 따로 센다.
// 답변·답 상태는 목록 응답의 answer_summary·status 그대로다. 답이 없는 오류·차단 행은 "—".
export default function LogsList() {
  const navigate = useNavigate();
  const mobile = useIsMobile();
  const [params, setParams] = useSearchParams();
  const query = readQuery(params);
  const key = params.toString();
  const [search, setSearch] = useState(query.q);
  const list = useLoad(() => listLogs(query), `logs?${key}`);
  const summary = useLoad(() => getLogSummary(query), `sum?${query.start}~${query.end}`);
  const apply = (patch) => setParams(toParams({ ...query, page: 1, ...patch }));
  const s = summary.data;
  const items = list.data?.items ?? [];
  const toggle = (r) => apply({ result: query.result.includes(r) ? query.result.filter((x) => x !== r) : [...query.result, r] });
  // 검증 결과 버튼. 휴대폰 화면은 필터 버튼 옆 한 줄(옆으로 넘김)에 둔다
  const resultSeg = (
    <div className="w-seg al-typeseg">
      <button type="button" className={`w-seg__btn${query.result.length === 0 ? " is-on" : ""}`} aria-pressed={query.result.length === 0} onClick={() => apply({ result: [] })}>전체</button>
      {RESULTS.map((r) => <button key={r} type="button" className={`w-seg__btn${query.result.includes(r) ? " is-on" : ""}`} aria-pressed={query.result.includes(r)} onClick={() => toggle(r)}>{RESULT_CHIP[r].label}</button>)}
    </div>
  );

  return (
    <div className="w-page">
      <header className="w-head">
        <div className="w-head__row"><h1>검증로그 · 질문 이력</h1>{IS_MOCK && <span className="w-badge w-badge--warn">목업 값</span>}</div>
        <p>발전량·기상·SMP 데이터를 근거로 한 질문 이력과 검증 결과를 확인할 수 있습니다.</p>
      </header>

      {mobile ? (
        <section className="m-alsum" aria-label="검증 결과 요약">
          <dl className="m-alsum__nums">
            <div><dt>1차 검사 통과</dt><dd>{dash(s?.first_pass?.count)}<small>건</small></dd></div>
            <div><dt>재시도 후 통과</dt><dd>{dash(s?.retry_pass?.count)}<small>건</small></dd></div>
            <div className="is-warn"><dt>차단·오류</dt><dd>{s ? formatRaw(s.blocked + s.failed) : "—"}<small>건</small></dd></div>
          </dl>
          <p className="m-alsum__top">범위 밖 거절 <b>{dash(s?.refused)}</b>건 · 평균 응답 <b>{dash(s?.latency_s?.avg)}</b>초</p>
          {s && <p className="m-alsum__note">1차 통과 {formatRaw(s.first_pass.pct)}% · 평균 재시도 {formatRaw(s.retry_pass.avg_retry)}회 · 차단 {s.blocked} · 오류 {s.failed} · 최대 {formatRaw(s.latency_s.max)}초. 범위 밖 거절은 정상 동작(데이터 밖 질문)입니다.</p>}
        </section>
      ) : (
      <section className="w-card w-stats-card" aria-label="검증 결과 요약">
        <dl className="w-stats">
          <div><dt>1차 검사 통과</dt><dd>{dash(s?.first_pass?.count)}<small>건</small></dd>{s && <em>{formatRaw(s.first_pass.pct)}% · 재시도 없이 통과</em>}</div>
          <div><dt>재시도 후 통과</dt><dd>{dash(s?.retry_pass?.count)}<small>건</small></dd>{s && <em>평균 재시도 {formatRaw(s.retry_pass.avg_retry)}회</em>}</div>
          <div><dt>범위 밖 거절</dt><dd>{dash(s?.refused)}<small>건</small></dd><em>정상 동작(데이터 밖 질문)</em></div>
          <div><dt>차단·시스템 오류</dt><dd>{s ? formatRaw(s.blocked + s.failed) : "—"}<small>건</small></dd>{s && <em>차단 {s.blocked} · 오류 {s.failed}</em>}</div>
          <div><dt>평균 응답시간</dt><dd>{dash(s?.latency_s?.avg)}<small>초</small></dd>{s && <em>최대 {formatRaw(s.latency_s.max)}초</em>}</div>
        </dl>
      </section>
      )}
      {summary.status === "error" && <p className="w-info"><Info size={16} aria-hidden="true" /> 집계를 불러오지 못했어요. 값을 채우지 않고 —로 둡니다.</p>}

      <section className="w-card">
        <FilterSheet count={[query.result.length, query.model, query.start || query.end, query.q].filter(Boolean).length}
          resultText={list.data ? `${list.data.total}건 보기` : "결과 보기"} quick={resultSeg}>
        <div className="w-toolbar" role="group" aria-label="검증로그 조회 조건">
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">{mobile ? "상태 구분" : "검증 결과"}</span>
            {!mobile && resultSeg}
            <StatusHelp inline={mobile} />
          </div>
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">모델</span>
            <select className="w-select" aria-label="모델" value={query.model} onChange={(e) => apply({ model: e.target.value })}>
              <option value="">전체</option>
              {(list.data?.facets?.models ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </div>
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">실행일</span>
            <label className="w-daterange"><CalendarDays size={16} aria-hidden="true" />
              <input type="date" aria-label="실행일 시작" value={query.start} onChange={(e) => apply({ start: e.target.value })} />~
              <input type="date" aria-label="실행일 끝" value={query.end} onChange={(e) => apply({ end: e.target.value })} />
            </label>
          </div>
          <form className="w-toolbar__search" role="search" onSubmit={(e) => { e.preventDefault(); apply({ q: search.trim() }); }}>
            <label className="w-searchbox"><Search size={16} aria-hidden="true" /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="질문 검색" aria-label="질문 검색" /></label>
          </form>
        </div>
        </FilterSheet>

        <div className="w-table" role="table" aria-label="검증로그 목록">
          <div className="w-row w-row--head logs-w-cols" role="row">
            <span role="columnheader">실행 일시</span><span role="columnheader">질문</span><span role="columnheader">답변</span>
            <span role="columnheader">답 상태</span><span role="columnheader">검증 결과</span><span role="columnheader">응답시간</span>
          </div>
          {list.status === "loading" && !list.data && <p className="w-loading">불러오는 중이에요.</p>}
          {list.status === "error" && <p className="w-loading" role="alert">목록을 불러오지 못했어요. <button type="button" className="h-link" onClick={list.reload}>다시 불러오기</button></p>}
          {list.data && items.length === 0 && <p className="w-empty">{list.data.total_all === 0 ? "아직 질문 이력이 없어요." : "조건에 맞는 이력이 없어요."}</p>}
          {items.map((row) => (
            <button key={row.query_id} type="button" role="row" className="w-row w-row--link logs-w-cols"
              onClick={() => navigate(`/logs/${encodeURIComponent(row.query_id)}`, { state: { listSearch: key } })}>
              <span role="cell" className="w-num">{formatDateTime(row.at)}</span>
              <span role="cell" className="w-cut">{row.question}</span>
              <span role="cell" className="w-cut h-muted">{row.answer_summary ?? "—"}</span>
              <span role="cell" className={row.status ? undefined : "is-empty"}>{row.status ? <AnswerChip status={row.status} /> : "—"}</span>
              <span role="cell"><ResultChip result={row.result} /></span>
              <span role="cell" className="w-num">{dash(row.latency_s, "초")}</span>
            </button>
          ))}
        </div>
        {list.data && items.length > 0 && <div className="w-tablefoot"><span className="h-muted">총 {list.data.total}건</span><WPager page={query.page} total={list.data.total} onPage={(page) => setParams(toParams({ ...query, page }))} /></div>}
      </section>

      <p className="w-foot"><span>검사 통과: {PASS_NOTE}</span></p>
    </div>
  );
}
