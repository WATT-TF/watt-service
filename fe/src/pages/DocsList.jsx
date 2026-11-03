import { CalendarDays, ChevronRight, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { getDocument, listDocuments } from "../api/queries.js";
import DocPreview from "../components/DocPreview.jsx";
import { docKind } from "../components/docKind.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { formatPeriod } from "../lib/labels.js";
import { useIsMobile } from "../lib/mobile.js";
import DocsTabs from "../components/DocsTabs.jsx";
import FilterSheet from "../components/FilterSheet.jsx";
import WPager from "../components/WPager.jsx";

const SCOPES = [["all", "전체"], ["mine", "내 문서"], ["team", "우리 팀"]];
const KINDS = [["", "전체"], ["question", "질문 스크랩"], ["alarm", "알림 스크랩"], ["report", "운영보고서"]];

// 조회 조건은 주소(?scope=&kind=&start=&end=&q=&page=)에 둬서 문서를 열었다 돌아와도 남는다.
function readQuery(p) {
  return {
    scope: SCOPES.some(([k]) => k === p.get("scope")) ? p.get("scope") : "all",
    kind: KINDS.some(([k]) => k === p.get("kind")) ? p.get("kind") : "",
    start: p.get("start") ?? "",
    end: p.get("end") ?? "",
    q: p.get("q") ?? "",
    page: Math.max(1, Number(p.get("page")) || 1),
  };
}
const toParams = (q) => Object.fromEntries(Object.entries(q).filter(([k, v]) => v && !(k === "scope" && v === "all") && !(k === "page" && v === 1)).map(([k, v]) => [k, String(v)]));

// 보관함: 질문 스크랩·알림 스크랩·운영보고서. 생성 일시는 실제 서버 시각, 대상 기간은 자료 기간이다(서로 다름).
export default function DocsList() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = readQuery(params);
  const key = params.toString();
  const list = useLoad(() => listDocuments(query), `docs?${key}`);
  const [search, setSearch] = useState(query.q);
  const mobile = useIsMobile(); // 휴대폰 화면: 미리보기 없이 누르면 바로 연다
  const [selected, setSelected] = useState(null);
  const preview = useLoad(() => getDocument(selected), selected);
  const apply = (patch) => setParams(toParams({ ...query, page: 1, ...patch }));
  const items = useMemo(() => list.data?.items ?? [], [list.data]);

  useEffect(() => { setSelected(null); }, [key]); // 조건이 바뀌면 첫 문서를 다시 고른다
  useEffect(() => { if (!mobile && !selected && items[0]) setSelected(items[0].id); }, [mobile, items, selected]);
  const dateBad = query.start && query.end && query.start > query.end;

  return (
    <div className="w-page">
      <DocsTabs />
      <header className="w-head">
        <h1>보관함</h1>
        <p>질문 스크랩과 운영보고서를 함께 확인하세요.</p>
      </header>

      <section className="w-card">
        <FilterSheet count={[query.scope !== SCOPES[0][0], query.kind, query.start || query.end, query.q].filter(Boolean).length}
          resultText={list.data ? `${list.data.total}건 보기` : "결과 보기"}>
        <div className="w-toolbar" role="group" aria-label="문서 조회 조건">
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">범위</span>
            <div className="w-seg">{SCOPES.map(([k, t]) => <button key={k} type="button" className={`w-seg__btn${query.scope === k ? " is-on" : ""}`} aria-pressed={query.scope === k} onClick={() => apply({ scope: k })}>{t}</button>)}</div>
          </div>
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">종류</span>
            <div className="w-seg">{KINDS.map(([k, t]) => <button key={k || "all"} type="button" className={`w-seg__btn${query.kind === k ? " is-on" : ""}`} aria-pressed={query.kind === k} onClick={() => apply({ kind: k })}>{t}</button>)}</div>
          </div>
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">생성일</span>
            <label className="w-daterange">
              <CalendarDays size={16} aria-hidden="true" />
              <input type="date" aria-label="생성일 시작" value={query.start} onChange={(e) => apply({ start: e.target.value })} />
              ~
              <input type="date" aria-label="생성일 끝" value={query.end} onChange={(e) => apply({ end: e.target.value })} />
            </label>
          </div>
          <form className="w-toolbar__search" role="search" onSubmit={(e) => { e.preventDefault(); apply({ q: search.trim() }); }}>
            <label className="w-searchbox"><Search size={16} aria-hidden="true" /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="제목 검색" aria-label="제목 검색" /></label>
          </form>
          {dateBad && <span className="h-error-text" role="alert">시작일이 끝날보다 늦어요.</span>}
        </div>
        </FilterSheet>
        <div className="w-card__title">
          <h2>문서 목록 <small>총 {list.data?.total ?? "—"}건</small></h2>
        </div>
        <div className="w-table" role="table" aria-label="보관함 문서 목록">
          <div className="w-row w-row--head docs-w-cols" role="row">
            <span role="columnheader">종류</span><span role="columnheader">제목</span><span role="columnheader" title="문서가 다루는 자료 기간">대상 기간(자료)</span><span role="columnheader" title="문서를 만든 실제 시각">생성 일시 ↓</span><span />
          </div>
          {list.status === "loading" && !list.data && <p className="w-loading">불러오는 중이에요.</p>}
          {list.status === "error" && <p className="w-loading" role="alert">목록을 불러오지 못했어요. <button type="button" className="h-link" onClick={list.reload}>다시 불러오기</button></p>}
          {list.data && items.length === 0 && <p className="w-empty">{list.data.total_all === 0 ? "보관된 문서가 아직 없어요." : "조건에 맞는 문서가 없어요."}</p>}
          {items.map((doc) => {
            const k = docKind(doc);
            const period = doc.answer_scope?.period;
            return (
              <button key={doc.id} type="button" role="row" className={`w-row w-row--link docs-w-cols${doc.id === selected ? " is-sel" : ""}`}
                aria-selected={doc.id === selected} onClick={() => (mobile ? navigate(`/docs/${encodeURIComponent(doc.id)}`, { state: { listSearch: key } }) : setSelected(doc.id))} onDoubleClick={() => navigate(`/docs/${encodeURIComponent(doc.id)}`)}>
                <span role="cell" className="w-kind"><k.Icon size={16} aria-hidden="true" />{k.label}</span>
                <span role="cell" className="w-cut"><strong>{doc.title}</strong></span>
                <span role="cell" className="w-num">{period ? formatPeriod(period.start, period.end) : "—"}</span>
                <span role="cell" className="w-num w-stamp">{formatDateTime(doc.created_at)}</span>
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            );
          })}
        </div>
        <div className="w-tablefoot">
          <span className="h-muted">대상 기간은 목록 응답에 아직 없어 "—"로 둡니다(문서를 고르면 아래에 보여요).</span>
          {list.data && items.length > 0 && <WPager page={query.page} total={list.data.total} onPage={(page) => setParams(toParams({ ...query, page }))} />}
        </div>
      </section>

      {selected && !mobile && (
        <DocPreview doc={preview} onOpen={() => navigate(`/docs/${encodeURIComponent(selected)}`, { state: { listSearch: key } })}
          onAsk={(reference) => navigate("/", { state: { reference } })} />
      )}
    </div>
  );
}
