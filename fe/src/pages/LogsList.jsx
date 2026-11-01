import { Search } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { getLogSummary, listLogs } from "../api/queries.js";
import { EmptyState, Pager, PeriodPicker } from "../components/ListParts.jsx";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { RESULT_LABEL, formatRaw } from "../lib/labels.js";

const RESULTS = Object.keys(RESULT_LABEL);

// 조회 조건은 주소(?result=&model=&q=&start=&end=&page=)에 둔다. 고르는 즉시 다시 조회한다.
function readQuery(params) {
  return {
    result: (params.get("result") ?? "").split(",").filter((r) => RESULTS.includes(r)),
    model: params.get("model") ?? "",
    q: params.get("q") ?? "",
    start: params.get("start") ?? "",
    end: params.get("end") ?? "",
    page: Math.max(1, Number(params.get("page")) || 1),
  };
}

function toParams(query) {
  const out = {};
  Object.entries(query).forEach(([k, v]) => {
    if (Array.isArray(v) ? v.length : v && !(k === "page" && v === 1)) out[k] = Array.isArray(v) ? v.join(",") : String(v);
  });
  return out;
}

function Tile({ title, value, unit, sub }) {
  return (
    <div className="tile">
      <span className="poc-caption poc-muted">{title}</span>
      <span><strong className="tile__value">{value}</strong> <span className="poc-body-sm">{unit}</span></span>
      <span className="poc-caption poc-muted">{sub}</span>
    </div>
  );
}

// LOGS list: 처리된 질문의 실행 기록. 실패·재시도·차단도 그대로 남는다(NOTE A).
export default function LogsList() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = readQuery(params);
  const [search, setSearch] = useState(query.q);
  const key = params.toString();
  const list = useLoad(() => listLogs(query), key);
  const summary = useLoad(() => getLogSummary(query), `${query.start}~${query.end}`);
  const apply = (patch) => setParams(toParams({ ...query, page: 1, ...patch }));

  const s = summary.data;
  const data = list.data;
  const allOn = query.result.length === 0;
  const toggle = (r) => apply({ result: query.result.includes(r) ? query.result.filter((x) => x !== r) : [...query.result, r] });

  return (
    <div className="page page--wide">
      <section className="poc-card">
        <div className="poc-card__head">
          <h1 className="poc-heading" style={{ margin: 0 }}>검증 로그 · 질의 히스토리</h1>
          {s && <span className="poc-body-sm poc-muted">질의 {s.total}건 · 검증 통과율 {formatRaw(s.pass_rate_pct)}%</span>}
        </div>
        <div className="tiles">
          <Tile title="1차 통과 (재시도 없음)" value={s?.first_pass.count ?? "–"} unit={`건 · ${s ? formatRaw(s.first_pass.pct) : "–"}%`} sub="스키마·근거 검증 기준" />
          <Tile title="재시도 후 통과" value={s?.retry_pass.count ?? "–"} unit="건" sub={`평균 재시도 ${s ? formatRaw(s.retry_pass.avg_retry) : "–"}회`} />
          <Tile title="차단·거절·시스템 오류" value={s ? s.blocked + s.refused + s.failed : "–"} unit="건"
            sub={`차단 ${s?.blocked ?? "–"} · 거절 ${s?.refused ?? "–"} · 오류 ${s?.failed ?? "–"}`} />
          <Tile title="평균 응답 시간" value={s ? formatRaw(s.latency_s.avg) : "–"} unit="초" sub={`최대 ${s ? formatRaw(s.latency_s.max) : "–"}초`} />
        </div>
      </section>

      <section className="poc-card">
        <div className="filter-row">
          <span className="poc-label filter-row__name">검증 결과</span>
          <span className="seg" role="group" aria-label="검증 결과">
            <button type="button" className={`seg__btn${allOn ? " is-active" : ""}`} aria-pressed={allOn} onClick={() => apply({ result: [] })}>전체</button>
            {RESULTS.map((r) => (
              <button key={r} type="button" className={`seg__btn${query.result.includes(r) ? " is-active" : ""}`} aria-pressed={query.result.includes(r)}
                onClick={() => toggle(r)}>{RESULT_LABEL[r].label}</button>
            ))}
          </span>
          <label className="filter-row" style={{ gap: "var(--poc-space-2)" }}>
            <span className="poc-label">모델</span>
            <select className="poc-input filter-date" value={query.model} onChange={(e) => apply({ model: e.target.value })}>
              <option value="">전체</option>
              {(data?.facets?.models ?? []).map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </label>
        </div>
        <PeriodPicker start={query.start} end={query.end} onChange={(p) => apply(p)} />
        <form className="filter-row" role="search" onSubmit={(e) => { e.preventDefault(); apply({ q: search.trim() }); }}>
          <span className="poc-label filter-row__name">검색</span>
          <label className="list-search__box">
            <Search size={16} aria-hidden="true" />
            <input className="list-search__input" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="질문 내용으로 검색" aria-label="질문 내용으로 검색" />
          </label>
          <button type="submit" className="poc-btn poc-btn--secondary poc-btn--sm">검색</button>
        </form>
      </section>

      <section className="poc-card">
        <div className="list" role="table" aria-label="검증 로그 목록">
          <div className="list__row list__row--head logs-cols" role="row">
            <span role="columnheader">일시</span><span role="columnheader">질문</span><span role="columnheader">모델</span>
            <span role="columnheader">검증 결과</span><span role="columnheader" className="poc-num">응답</span>
          </div>
          {list.status === "loading" && !data && <p className="poc-body-sm poc-muted list-note" role="status">불러오는 중이에요</p>}
          {list.status === "error" && (
            <p className="poc-body-sm list-note" role="alert">
              목록을 불러오지 못했어요. <button type="button" className="poc-btn poc-btn--ghost poc-btn--sm" onClick={list.reload}>다시 불러오기</button>
            </p>
          )}
          {data && data.items.length === 0 && <EmptyState />}
          {data?.items.map((row) => (
            <button key={row.query_id} type="button" role="row" className="list__row list__row--link logs-cols"
              onClick={() => navigate(`/logs/${encodeURIComponent(row.query_id)}`, { state: { listSearch: key } })}>
              <span role="cell" className="poc-mono poc-caption">{formatDateTime(row.at)}</span>
              <span role="cell" className="list__title">{row.question}</span>
              <span role="cell" className="poc-caption list__title">{row.model}</span>
              <span role="cell"><span className={`poc-chip ${RESULT_LABEL[row.result]?.chip ?? ""}`}>{RESULT_LABEL[row.result]?.label ?? row.result}</span></span>
              <span role="cell" className="poc-num poc-mono poc-caption">{row.latency_s != null ? `${formatRaw(row.latency_s)}초` : "–"}</span>
            </button>
          ))}
        </div>
        {data && data.items.length > 0 && (
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <Pager page={query.page} total={data.total} onPage={(page) => apply({ page })} />
          </div>
        )}
      </section>
    </div>
  );
}
