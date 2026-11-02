import { ChevronRight, Pencil } from "lucide-react";
import { useRef, useState } from "react";

import { useDismiss } from "../lib/hooks.js";
import { fillTemplate } from "../lib/presets.js";

const CHIPS = 3;

// 자주 하는 질문(MAIN v4): 앞 3개는 칩, 나머지는 "더보기". 누르면 입력창만 채운다(바로 묻지 않음).
// 추정값을 묻는 질문(본문에 "추정")에는 점선 `추정` 태그를 붙인다. 이어서 편집 · 상세 검색.
export default function PresetBar({ presets, scope, allIds, onPick, onEdit, onDetail }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));
  const visible = presets.filter((p) => p.visible);
  const pick = (p) => { onPick(fillTemplate(p.body, scope, allIds)); setOpen(false); };
  const estimate = (p) => p.body.includes("추정");

  return (
    <section className="v4-faq" aria-label="자주 하는 질문">
      <span className="v4-faq__title">자주 하는 질문</span>
      {visible.slice(0, CHIPS).map((p) => (
        <button key={p.id} type="button" className="v4-faq-chip" title={fillTemplate(p.body, scope, allIds)} onClick={() => pick(p)}>
          {p.title}{estimate(p) && <span className="v4-tag-estimate">추정</span>}
        </button>
      ))}
      {visible.length > 0 && (
        <div className="h-pop" ref={box}>
          <button type="button" className={`v4-faq-chip${open ? " is-open" : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(!open)}>
            더보기<span className="v4-caret" aria-hidden="true">{open ? "▴" : "▾"}</span>
          </button>
          {open && (
            <div className="h-panel h-panel--presets" role="dialog" aria-label="자주 하는 질문">
              <div className="h-panel__head">
                <strong>자주 하는 질문</strong>
                <button type="button" className="h-link" onClick={() => { setOpen(false); onEdit(); }}><Pencil size={16} aria-hidden="true" /> 편집</button>
              </div>
              <ul className="h-presetlist">
                {visible.map((p) => (
                  <li key={p.id}>
                    <button type="button" title={fillTemplate(p.body, scope, allIds)} onClick={() => pick(p)}>
                      <strong>{p.title}</strong>
                      <span>{p.body}</span>
                      <ChevronRight size={16} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
              <p className="h-muted h-panel__note">선택하면 입력창에 채워집니다. 조회 조건의 설비·기간이 [설비]·[기간] 자리에 들어가요(지정 안 함이면 전체 설비·최근 완료월).</p>
            </div>
          )}
        </div>
      )}
      {visible.length === 0 && <span className="v4-ink-3">표시할 질문이 없어요.</span>}
      <span className="v4-vdiv-sm" aria-hidden="true" />
      <button type="button" className="v4-link-primary" onClick={onEdit}>편집</button>
      <span className="v4-ink-line" aria-hidden="true">·</span>
      <button type="button" className="v4-ink-3" onClick={onDetail}>상세 검색 →</button>
    </section>
  );
}
