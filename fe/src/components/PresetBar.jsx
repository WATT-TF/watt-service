import { ChevronDown, ChevronRight, ChevronUp, Pencil } from "lucide-react";
import { useRef, useState } from "react";

import { useDismiss } from "../lib/hooks.js";
import { fillTemplate } from "../lib/presets.js";

const CHIPS = 3;

// 자주 하는 질문: 앞 3개는 칩, 나머지는 "더 보기". 누르면 입력창만 채운다(바로 묻지 않음).
export default function PresetBar({ presets, scope, allIds, onPick, onEdit }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));
  const visible = presets.filter((p) => p.visible);
  const pick = (p) => { onPick(fillTemplate(p.body, scope, allIds)); setOpen(false); };

  return (
    <div className="h-presets">
      <span className="h-label">자주 하는 질문</span>
      {visible.slice(0, CHIPS).map((p) => (
        <button key={p.id} type="button" className="h-chip" title={fillTemplate(p.body, scope, allIds)} onClick={() => pick(p)}>{p.title}</button>
      ))}
      {visible.length > 0 && (
        <div className="h-pop" ref={box}>
          <button type="button" className={`h-more${open ? " is-open" : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(!open)}>
            더 보기 {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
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
                      <ChevronRight size={18} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
              <p className="h-muted h-panel__note">선택하면 입력창에 채워집니다. 조회 조건의 설비·기간이 [설비]·[기간] 자리에 들어가요.</p>
            </div>
          )}
        </div>
      )}
      {visible.length === 0 && <span className="h-muted">표시할 질문이 없어요.</span>}
      <span className="h-divider" aria-hidden="true" />
      <button type="button" className="h-link" onClick={onEdit}><Pencil size={16} aria-hidden="true" /> 편집</button>
    </div>
  );
}
