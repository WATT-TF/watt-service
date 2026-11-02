import { FileText, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { listReports } from "../api/queries.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { comparePeriods, rangeLabel, reportKind } from "../lib/reportPeriods.js";
import WPager from "./WPager.jsx";

const TABS = [["", "전체"], ["weekly", "주간"], ["monthly", "월간"]];
const KIND_DESC = { weekly: "주간 운영 현황 및 주요 이슈 요약", monthly: "월간 발전 실적 및 운영 종합 분석" };

// "~2026-08-31 · 일반". undefined = 목록·상세 둘 다 못 읽음, null·빈 값 = 저장 당시 기록 없음.
function basisText(b) {
  if (b === undefined) return "—";
  if (!b?.public_until) return "미기록";
  return `~${b.public_until} · ${b.mode === "replay" ? "리플레이" : "일반"}`;
}

// 운영보고서 ① 보고서 목록(채택 시안 1_보고서생성_목록_v2): No. · 종류 · 대상기간 · 자료기준 · 작성구분 · 보기.
// 조건은 부모가 주소(?kind=&q=&page=)에 둔다.
export default function ReportList({ query, onQuery, reloadKey, highlight }) {
  const list = useLoad(() => listReports(query), `${query.kind}|${query.q}|${query.page}|${reloadKey}`);
  const [search, setSearch] = useState(query.q);
  const items = list.data?.items ?? [];

  return (
    <section className="w-card r-list" aria-labelledby="r-list-title">
      <h2 id="r-list-title" className="r-cardtitle">보고서 목록 · {list.data ? `${list.data.total}건` : "—"}</h2>
      <div className="r-listbar">
        <div className="r-seg r-seg--sm" role="group" aria-label="보고서 종류">
          {TABS.map(([key, label]) => (
            <button key={key || "all"} type="button" className={query.kind === key ? "is-on" : ""} aria-pressed={query.kind === key}
              onClick={() => onQuery({ kind: key, page: 1 })}>{label}</button>
          ))}
        </div>
        <form className="r-search" role="search" onSubmit={(e) => { e.preventDefault(); onQuery({ q: search.trim(), page: 1 }); }}>
          <label className="w-searchbox"><Search size={18} aria-hidden="true" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="보고서명, 대상기간으로 검색하세요." aria-label="보고서명·대상기간 검색" maxLength={100} />
          </label>
          <button type="submit" className="h-btn h-btn--primary">검색</button>
        </form>
      </div>

      <div className="r-table" role="table" aria-label="운영보고서 목록">
        <div className="r-tr r-tr--head" role="row">
          <span role="columnheader">No.</span><span role="columnheader">종류</span><span role="columnheader">대상기간</span>
          <span role="columnheader">자료기준</span><span role="columnheader">작성구분</span><span role="columnheader">보기</span>
        </div>
        {list.status === "loading" && !list.data && <p className="w-loading">불러오는 중이에요.</p>}
        {list.status === "error" && <p className="w-loading" role="alert">목록을 불러오지 못했어요. <button type="button" className="h-link" onClick={list.reload}>다시 불러오기</button></p>}
        {list.data && items.length === 0 && <p className="w-empty">{query.kind || query.q ? "조건에 맞는 보고서가 없어요." : "아직 만든 보고서가 없어요."}</p>}
        {items.map((d, i) => {
          const period = d.answer_scope?.period;
          const prev = period && d.report_kind === "weekly" ? comparePeriods("weekly", period.start)[0] : null;
          return (
            <div key={d.id} role="row" className={`r-tr${d.id === highlight ? " is-sel" : ""}`} title={`${d.title} · 생성 ${formatDateTime(d.created_at)}`}>
              <span role="cell">{(query.page - 1) * 10 + i + 1}</span>
              <span role="cell" className="r-kind">
                <span className="r-kind__icon"><FileText size={20} aria-hidden="true" /></span>
                <span className="r-kind__text"><strong>{reportKind(d.report_kind).name}</strong><small>{KIND_DESC[d.report_kind] ?? ""}</small></span>
              </span>
              <span role="cell" className="r-range">
                {period ? rangeLabel(period) : d.answer_scope === undefined ? "—" : "미기록"}
                {prev && <small>(전주 {rangeLabel(prev)})</small>}
              </span>
              <span role="cell">{basisText(d.data_basis)}</span>
              <span role="cell"><span className="r-tag">{d.is_auto ? "자동" : "수동"}</span></span>
              <span role="cell"><Link className="h-btn h-btn--primary r-open" to={`/reports/${encodeURIComponent(d.id)}`}><FileText size={16} aria-hidden="true" />열기</Link></span>
            </div>
          );
        })}
      </div>
      {list.data && list.data.total > 10 && (
        <div className="w-tablefoot"><span /><WPager page={query.page} total={list.data.total} onPage={(page) => onQuery({ page })} /></div>
      )}
    </section>
  );
}
