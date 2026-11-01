import { Search } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { listDocuments } from "../api/queries.js";
import { EmptyState, Pager, PeriodPicker } from "../components/ListParts.jsx";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { docKindLabel } from "../lib/labels.js";

const FORMATS = [
  { key: "scrap", label: "스크랩" },
  { key: "report", label: "보고서" },
];

// 조회 조건은 주소(?format=&start=&end=&q=&page=)에 둬서 문서를 열었다 돌아와도 그대로 남는다.
function readQuery(params) {
  return {
    format: (params.get("format") ?? "").split(",").filter((f) => FORMATS.some((x) => x.key === f)),
    start: params.get("start") ?? "",
    end: params.get("end") ?? "",
    q: params.get("q") ?? "",
    page: Math.max(1, Number(params.get("page")) || 1),
  };
}

function toParams({ format, start, end, q, page }) {
  const out = {};
  if (format.length) out.format = format.join(",");
  if (start) out.start = start;
  if (end) out.end = end;
  if (q) out.q = q;
  if (page > 1) out.page = String(page);
  return out;
}

// DOCUS list: 질문 스크랩과 월간 보고서를 한곳에서 본다. 공용 보관함이고 삭제는 없다.
export default function DocsList() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const applied = readQuery(params);
  const [draft, setDraft] = useState({ format: applied.format, start: applied.start, end: applied.end });
  const [search, setSearch] = useState(applied.q);
  const key = params.toString();
  const list = useLoad(() => listDocuments(applied), key);

  const apply = (patch) => setParams(toParams({ ...applied, ...patch }));
  const toggle = (f) => setDraft((d) => ({ ...d, format: d.format.includes(f) ? d.format.filter((x) => x !== f) : [...d.format, f] }));
  const periodError = draft.start && draft.end && draft.start > draft.end ? "시작일이 종료일보다 늦어요." : null;

  function reset() {
    const empty = { format: [], start: "", end: "" };
    setDraft(empty);
    apply({ ...empty, page: 1 });
  }

  const data = list.data;
  return (
    <div className="page">
      <section className="poc-card">
        <h1 className="poc-heading" style={{ margin: 0 }}>보관함</h1>

        <div className="filter-row">
          <span className="poc-label filter-row__name">보관형식</span>
          <span className="seg" role="group" aria-label="보관형식">
            <button type="button" className={`seg__btn${draft.format.length === 0 ? " is-active" : ""}`} aria-pressed={draft.format.length === 0}
              onClick={() => setDraft((d) => ({ ...d, format: [] }))}>전체</button>
            {FORMATS.map((f) => (
              <button key={f.key} type="button" className={`seg__btn${draft.format.includes(f.key) ? " is-active" : ""}`} aria-pressed={draft.format.includes(f.key)}
                onClick={() => toggle(f.key)}>{f.label}</button>
            ))}
          </span>
        </div>

        <PeriodPicker start={draft.start} end={draft.end} onChange={(p) => setDraft((d) => ({ ...d, ...p }))} />
        {periodError && <span className="poc-error" role="alert">{periodError}</span>}

        <div className="filter-actions">
          <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={reset}>초기화</button>
          <button type="button" className="poc-btn poc-btn--primary poc-btn--sm" disabled={Boolean(periodError)}
            onClick={() => apply({ ...draft, page: 1 })}>조회 적용</button>
        </div>
      </section>

      <section className="poc-card">
        <div className="list" role="table" aria-label="보관함 문서 목록">
          <div className="list__row list__row--head docs-cols" role="row">
            <span role="columnheader">구분</span><span role="columnheader">제목</span><span role="columnheader">생성 일자</span>
          </div>
          {list.status === "loading" && !data && <p className="poc-body-sm poc-muted list-note" role="status">불러오는 중이에요</p>}
          {list.status === "error" && (
            <p className="poc-body-sm list-note" role="alert">
              목록을 불러오지 못했어요. <button type="button" className="poc-btn poc-btn--ghost poc-btn--sm" onClick={list.reload}>다시 불러오기</button>
            </p>
          )}
          {data && data.items.length === 0 && <EmptyState />}
          {data?.items.map((doc) => (
            <button key={doc.id} type="button" role="row" className="list__row list__row--link docs-cols" onClick={() => navigate(`/docs/${encodeURIComponent(doc.id)}`, { state: { listSearch: key } })}>
              <span role="cell"><span className={`kind-chip kind-chip--${doc.format}`}>{docKindLabel(doc)}</span></span>
              <span role="cell" className="list__title">{doc.title}</span>
              <span role="cell" className="poc-mono poc-caption">{formatDateTime(doc.created_at)}</span>
            </button>
          ))}
        </div>
        {data && data.items.length > 0 && (
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <Pager page={applied.page} total={data.total} onPage={(page) => apply({ page })} />
          </div>
        )}

        <form className="list-search" role="search" onSubmit={(e) => { e.preventDefault(); apply({ q: search.trim(), page: 1 }); }}>
          <label className="list-search__box">
            <Search size={16} aria-hidden="true" />
            <input className="list-search__input" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="문서 제목 검색" aria-label="문서 제목 검색" />
          </label>
          <button type="submit" className="poc-btn poc-btn--secondary poc-btn--sm">검색</button>
        </form>
      </section>
    </div>
  );
}
