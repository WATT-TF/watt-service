import { GripVertical, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { BODY_MAX, PRESET_MAX, TITLE_MAX, TOKENS, cloneDefaults, presetErrors } from "../lib/presets.js";

// 자주 하는 질문 편집(이 브라우저에만 저장). 순서는 끌어서, 또는 Alt+↑/↓ 로 바꾼다.
// 기본 질문은 숨기기만 하고, 직접 추가한 질문은 지울 수 있다.
export default function PresetEditor({ initial, onSave, onClose }) {
  const [items, setItems] = useState(initial);
  const [selected, setSelected] = useState(initial[0]?.id ?? null);
  const [drag, setDrag] = useState(null);
  const body = useRef(null);
  const dialog = useRef(null);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    dialog.current?.querySelector("input, textarea, button")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const current = items.find((p) => p.id === selected) ?? null;
  const errorsOf = (p) => presetErrors(p);
  const invalid = items.some((p) => errorsOf(p).length > 0);
  const patch = (fields) => setItems((list) => list.map((p) => (p.id === selected ? { ...p, ...fields } : p)));

  function move(from, to) {
    if (to < 0 || to >= items.length || from === to) return;
    setItems((list) => { const next = [...list]; const [it] = next.splice(from, 1); next.splice(to, 0, it); return next; });
  }

  function insertToken(token) {
    const el = body.current;
    if (!current || !el) return;
    const s = el.selectionStart ?? current.body.length;
    const e = el.selectionEnd ?? s;
    const next = `${current.body.slice(0, s)}${token}${current.body.slice(e)}`.slice(0, BODY_MAX);
    patch({ body: next });
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(s + token.length, s + token.length); });
  }

  function add() {
    const p = { id: `u-${Date.now()}`, title: "새 질문", body: "[기간] [설비] ", visible: true };
    setItems((list) => [...list, p]);
    setSelected(p.id);
  }

  function restore() {
    const d = cloneDefaults();
    setItems(d);
    setSelected(d[0].id);
  }

  function remove() {
    const i = items.findIndex((p) => p.id === selected);
    const next = items.filter((p) => p.id !== selected);
    setItems(next);
    setSelected(next[Math.max(0, i - 1)]?.id ?? null);
  }

  const errors = current ? errorsOf(current) : [];
  return (
    <div className="h-modal" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="h-dialog" role="dialog" aria-modal="true" aria-labelledby="preset-edit-title" ref={dialog}>
        <div className="h-dialog__head">
          <div>
            <h2 id="preset-edit-title">자주 하는 질문 편집</h2>
            <p className="h-muted">이 브라우저에만 저장돼요. 다른 브라우저·기기와 맞춰지지 않아요.</p>
          </div>
          <button type="button" className="h-iconbtn" aria-label="닫기" onClick={onClose}><X size={16} /></button>
        </div>

        <div className="h-dialog__body">
          <div className="h-editlist">
            <ul>
              {items.map((p, i) => (
                <li key={p.id} draggable onDragStart={() => setDrag(i)} onDragOver={(e) => e.preventDefault()}
                  onDrop={() => { if (drag != null) move(drag, i); setDrag(null); }}
                  className={`h-editrow${p.id === selected ? " is-on" : ""}${errorsOf(p).length ? " is-bad" : ""}`}>
                  <GripVertical size={16} aria-hidden="true" className="h-grip" />
                  <input type="checkbox" checked={p.visible} aria-label={`${p.title} 보이기`}
                    onChange={() => setItems((list) => list.map((x) => (x.id === p.id ? { ...x, visible: !x.visible } : x)))} />
                  <button type="button" className="h-editrow__title" onClick={() => setSelected(p.id)}
                    onKeyDown={(e) => { if (e.altKey && e.key === "ArrowUp") { e.preventDefault(); move(i, i - 1); } if (e.altKey && e.key === "ArrowDown") { e.preventDefault(); move(i, i + 1); } }}>
                    {p.title || "(제목 없음)"}
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" className="h-btn h-btn--soft" disabled={items.length >= PRESET_MAX} onClick={add}><Plus size={16} aria-hidden="true" /> 질문 추가</button>
            <button type="button" className="h-btn h-btn--secondary" onClick={restore}>기본값 복원</button>
            <p className="h-muted">순서: 끌어 놓거나 제목에서 Alt+↑/↓. 최대 {PRESET_MAX}개.</p>
          </div>

          {current ? (
            <div className="h-editform">
              <label className="h-field">
                <span>선택한 질문 제목</span>
                <input className="h-input" value={current.title} maxLength={TITLE_MAX} onChange={(e) => patch({ title: e.target.value })} />
                <small>{current.title.length}/{TITLE_MAX}</small>
              </label>
              <label className="h-field">
                <span>질문 내용 (템플릿)</span>
                <textarea className="h-input h-textarea" ref={body} rows={4} value={current.body} maxLength={BODY_MAX} onChange={(e) => patch({ body: e.target.value })} />
                <small>{current.body.length}/{BODY_MAX}</small>
              </label>
              <div className="h-field">
                <span>사용 가능한 토큰</span>
                <div className="h-tokens">
                  {TOKENS.map((t) => <button key={t} type="button" className="h-chip h-chip--token" onClick={() => insertToken(t)}>{t}</button>)}
                </div>
                <small>[설비]·[기간]에는 조회 조건의 설비·기간이 들어가요. 공개 평가 문항 문구는 넣지 않아요.</small>
              </div>
              {errors.length > 0 && <ul className="h-errors" role="alert">{errors.map((m) => <li key={m}>{m}</li>)}</ul>}
              {current.id.startsWith("u-") && (
                <button type="button" className="h-btn h-btn--ghost h-btn--danger" onClick={remove}><Trash2 size={16} aria-hidden="true" /> 이 질문 지우기</button>
              )}
            </div>
          ) : <p className="h-muted">왼쪽에서 질문을 고르세요.</p>}
        </div>

        <div className="h-dialog__foot">
          {invalid && <span className="h-error-text">고칠 질문이 있어요(빨간 줄).</span>}
          <button type="button" className="h-btn h-btn--secondary" onClick={onClose}>취소</button>
          <button type="button" className="h-btn h-btn--primary" disabled={invalid || items.length === 0} onClick={() => onSave(items)}>저장</button>
        </div>
      </div>
    </div>
  );
}
