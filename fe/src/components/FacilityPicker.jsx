import { ChevronDown, ChevronUp, Search } from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { FACILITY_NAMES } from "../lib/facilities.js";
import { useDismiss } from "../lib/hooks.js";

// 조회 조건 · 설비 선택. 목록은 /api/facilities(리플레이면 시계 기준으로 잘린 목록), 이름은 FE 정의.
// 목록을 못 받으면 FE 고정 목록을 실자료처럼 보이지 않고 오류와 다시 시도만 보인다.
export default function FacilityPicker({ list, selected, onApply }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState(selected);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));

  const ids = useMemo(() => (list.data ?? []).map((f) => f.id), [list.data]);
  const shown = ids.filter((id) => `${id} ${FACILITY_NAMES[id] ?? ""}`.toLowerCase().includes(query.trim().toLowerCase()));
  const allOn = ids.length > 0 && draft.length === ids.length;

  const label = list.status === "error" ? "설비 목록 오류"
    : selected.length === 0 ? "설비 선택"
    : selected.length === ids.length ? "전체 설비"
    : selected.length === 1 ? selected[0] : `${selected.length}개 설비`;

  function toggleOpen() {
    if (!open) { setDraft(selected); setQuery(""); }
    setOpen(!open);
  }

  const toggle = (id) => setDraft((d) => (d.includes(id) ? d.filter((x) => x !== id) : ids.filter((x) => d.includes(x) || x === id)));

  return (
    <div className="h-pop" ref={box}>
      <button type="button" className={`h-select${open ? " is-open" : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={toggleOpen}>
        <span>{label}</span>
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      {open && (
        <div className="h-panel h-panel--fac" role="dialog" aria-label="설비 선택">
          {list.status === "loading" && <p className="h-muted">설비 목록을 불러오는 중이에요.</p>}
          {list.status === "error" && (
            <div className="h-state">
              <p>설비 목록을 불러오지 못했어요.</p>
              <button type="button" className="h-btn h-btn--ghost" onClick={list.reload}>다시 시도</button>
            </div>
          )}
          {list.status === "done" && (
            <>
              <label className="h-search">
                <Search size={16} aria-hidden="true" />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="설비 검색" aria-label="설비 검색" />
              </label>
              <label className="h-check h-check--all">
                <input type="checkbox" checked={allOn}
                  ref={(el) => { if (el) el.indeterminate = draft.length > 0 && !allOn; }}
                  onChange={() => setDraft(allOn ? [] : ids)} />
                <span>전체선택 ({ids.length})</span>
              </label>
              <ul className="h-checklist">
                {shown.map((id) => (
                  <li key={id}>
                    <label className="h-check" title={FACILITY_NAMES[id] ?? id}>
                      <input type="checkbox" checked={draft.includes(id)} onChange={() => toggle(id)} />
                      <span>{id}</span>
                    </label>
                  </li>
                ))}
                {shown.length === 0 && <li className="h-muted">맞는 설비가 없어요.</li>}
              </ul>
              <div className="h-panel__foot">
                <span className="h-count">{draft.length}개 선택</span>
                <button type="button" className="h-btn h-btn--primary" disabled={draft.length === 0}
                  onClick={() => { onApply(draft); setOpen(false); }}>적용</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
