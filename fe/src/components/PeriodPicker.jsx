import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from "lucide-react";
import { useRef, useState } from "react";

import { lastCompleteMonth, monthGrid, periodLabel, recentDays } from "../lib/dataDates.js";
import { useDismiss } from "../lib/hooks.js";

const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
const NO_PERIOD = { start: null, end: null };
const monthOf = (day) => ({ y: Number(day.slice(0, 4)), m: Number(day.slice(5, 7)) });

// 조회 조건 · 기간. 빠른 선택은 공개 상한(자료 기준) 기준이다. 상한 뒤·데이터 하한 앞 날짜는 고를 수 없다.
// value 가 null 이면 미지정(메인). trigger({ open, toggle }) 를 주면 기본 버튼 대신 그것을 그린다.
export default function PeriodPicker({ value, min, max, onApply, trigger }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(value ?? NO_PERIOD);
  const [quick, setQuick] = useState(null);
  const [view, setView] = useState(() => monthOf(value?.end ?? max));
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));

  function toggleOpen() {
    if (!open) {
      setDraft(value ?? NO_PERIOD);
      setQuick(null);
      setView(monthOf(value?.end ?? max));
    }
    setOpen(!open);
  }

  function pickQuick(key) {
    setQuick(key);
    if (key === "custom") { setDraft({ start: draft.start, end: null }); return; }
    const next = key === "week" ? recentDays(max, 7, min) : lastCompleteMonth(max, min);
    setDraft(next);
    setView(monthOf(next.end));
  }

  function pickDay(day) {
    setQuick("custom");
    if (!draft.start || draft.end) setDraft({ start: day, end: null });
    else if (day < draft.start) setDraft({ start: day, end: draft.start });
    else setDraft({ start: draft.start, end: day });
  }

  const step = (n) => setView(({ y, m }) => { const t = y * 12 + (m - 1) + n; return { y: Math.floor(t / 12), m: (t % 12) + 1 }; });
  const valid = draft.start && draft.end && draft.start <= draft.end && draft.start >= min && draft.end <= max;
  const firstOfView = `${view.y}-${String(view.m).padStart(2, "0")}-01`;
  const canPrev = firstOfView > min;
  const canNext = firstOfView < max.slice(0, 8) + "01";

  return (
    <div className="h-pop" ref={box}>
      {trigger ? trigger({ open, toggle: toggleOpen }) : (
        <button type="button" className={`h-select h-select--date${open ? " is-open" : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={toggleOpen}>
          <CalendarDays size={16} aria-hidden="true" className="h-icon-accent" />
          <span>{periodLabel(value)}</span>
          {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
        </button>
      )}
      {open && (
        <div className="h-panel h-panel--date" role="dialog" aria-label="조회 기간">
          <p className="h-panel__title">조회 기간</p>
          <div className="h-range">
            <input type="date" className="h-input" aria-label="시작일" min={min} max={max} value={draft.start ?? ""}
              onChange={(e) => { setQuick("custom"); setDraft({ ...draft, start: e.target.value }); }} />
            <span aria-hidden="true">–</span>
            <input type="date" className="h-input" aria-label="종료일" min={min} max={max} value={draft.end ?? ""}
              onChange={(e) => { setQuick("custom"); setDraft({ ...draft, end: e.target.value }); }} />
          </div>
          <div className="h-quick" role="group" aria-label="빠른 선택">
            {[["week", "최근 7일"], ["month", "최근 완료월"], ["custom", "직접 선택"]].map(([k, t]) => (
              <button key={k} type="button" className={`h-chip${quick === k ? " is-on" : ""}`} aria-pressed={quick === k} onClick={() => pickQuick(k)}>{t}</button>
            ))}
          </div>
          <div className="h-cal">
            <div className="h-cal__head">
              <button type="button" className="h-iconbtn" aria-label="이전 달" disabled={!canPrev} onClick={() => step(-1)}><ChevronLeft size={16} /></button>
              <strong>{view.y}년 {view.m}월</strong>
              <button type="button" className="h-iconbtn" aria-label="다음 달" disabled={!canNext} onClick={() => step(1)}><ChevronRight size={16} /></button>
            </div>
            <div className="h-cal__grid" role="grid">
              {WEEK.map((w) => <span key={w} className="h-cal__dow" role="columnheader">{w}</span>)}
              {monthGrid(view.y, view.m).flat().map(({ day, inMonth }) => {
                const off = day < min || day > max;
                const edge = day === draft.start || day === draft.end;
                const inRange = draft.start && draft.end && day > draft.start && day < draft.end;
                return (
                  <button key={day} type="button" role="gridcell" disabled={off} aria-selected={edge}
                    className={`h-cal__day${inMonth ? "" : " is-out"}${edge ? " is-edge" : ""}${inRange ? " is-range" : ""}`}
                    onClick={() => pickDay(day)}>
                    {Number(day.slice(8))}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="h-panel__foot">
            <span className="h-muted">자료 기준 {max}까지</span>
            <span style={{ display: "flex", gap: 8 }}>
              <button type="button" className="h-btn h-btn--secondary" onClick={() => setOpen(false)}>취소</button>
              <button type="button" className="h-btn h-btn--primary" disabled={!valid} onClick={() => { onApply(draft); setOpen(false); }}>적용</button>
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
