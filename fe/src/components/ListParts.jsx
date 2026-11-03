// 보관함·검증로그 목록이 같이 쓰는 조각: 빈 상태(COM_05) · 페이지 이동 · 빠른 기간 선택

import { QUICK_RANGES, matchQuick, quickRange } from "../lib/dates.js";

// COM_05: 표 본문 자리에 문구만. 처음부터 비었을 때와 조건 결과가 없을 때 모두 같은 문구.
export function EmptyState() {
  return <div className="list-empty">문서가 없어요</div>;
}

// 페이지 번호는 최대 5개. « 가장 최신 · ‹ 한 페이지 최신 쪽 · › 한 페이지 과거 쪽 · » 가장 과거
export function Pager({ page, total, size = 10, onPage }) {
  const last = Math.max(1, Math.ceil(total / size));
  const first = Math.min(Math.max(1, page - 2), Math.max(1, last - 4));
  const nums = Array.from({ length: Math.min(5, last) }, (_, i) => first + i);
  const btn = (label, to, aria, disabled) => (
    <button key={aria} type="button" className="pager__btn" aria-label={aria} disabled={disabled} onClick={() => onPage(to)}>{label}</button>
  );
  return (
    <nav aria-label="페이지" className="pager">
      {btn("«", 1, "가장 최신 페이지", page === 1)}
      {btn("‹", page - 1, "이전 페이지", page === 1)}
      {nums.map((n) => (
        <button key={n} type="button" className={`pager__btn${n === page ? " is-active" : ""}`} aria-current={n === page ? "page" : undefined} onClick={() => onPage(n)}>{n}</button>
      ))}
      {btn("›", page + 1, "다음 페이지", page === last)}
      {btn("»", last, "가장 과거 페이지", page === last)}
    </nav>
  );
}

// (전일 기준) [전일] [최근 1주] [최근 1달] [최근 분기] + 시작일 ~ 종료일. 고른 버튼은 진하게.
export function PeriodPicker({ start, end, onChange }) {
  const active = start && end ? matchQuick(start, end) : null;
  return (
    <div className="filter-row">
      <span className="poc-label filter-row__name">조회 기간</span>
      <span className="poc-caption poc-muted">(전일 기준)</span>
      <span className="seg" role="group" aria-label="빠른 기간 선택">
        {QUICK_RANGES.map((r) => (
          <button key={r.key} type="button" className={`seg__btn${active === r.key ? " is-active" : ""}`} aria-pressed={active === r.key}
            onClick={() => onChange(quickRange(r.key))}>{r.label}</button>
        ))}
      </span>
      <span className="q-period">
        <input className="poc-input filter-date" type="date" aria-label="조회 시작일" value={start} max={end || undefined}
          onChange={(e) => onChange({ start: e.target.value, end })} />
        <span aria-hidden="true">~</span>
        <input className="poc-input filter-date" type="date" aria-label="조회 종료일" value={end} min={start || undefined}
          onChange={(e) => onChange({ start, end: e.target.value })} />
      </span>
    </div>
  );
}
