import { ChevronLeft, ChevronRight } from "lucide-react";

// 쪽 이동(최대 5개 번호). 보관함·검증로그 공용.
export default function WPager({ page, total, size = 10, onPage }) {
  const last = Math.max(1, Math.ceil(total / size));
  const first = Math.min(Math.max(1, page - 2), Math.max(1, last - 4));
  const nums = Array.from({ length: Math.min(5, last) }, (_, i) => first + i);
  return (
    <nav className="w-pager" aria-label="쪽">
      <button type="button" aria-label="이전 쪽" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={16} /></button>
      {nums.map((n) => <button key={n} type="button" className={n === page ? "is-on" : ""} aria-current={n === page ? "page" : undefined} onClick={() => onPage(n)}>{n}</button>)}
      <button type="button" aria-label="다음 쪽" disabled={page >= last} onClick={() => onPage(page + 1)}><ChevronRight size={16} /></button>
    </nav>
  );
}
