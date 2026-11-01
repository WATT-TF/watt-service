import { useState } from "react";

import { DATA_MAX, DATA_MIN, FACILITIES, PRESETS, fillPreset, periodError } from "../lib/facilities.js";

// "AI로 질문": 설비 선택 · 자주 확인하는 내용 · 조회 기간 · 질문 입력 (d_search, answer 공용)
export default function QuestionForm({ scope, onScope, onSubmit, busy = false }) {
  const [text, setText] = useState("");
  const [preset, setPreset] = useState("");
  const allOn = scope.facilityIds.length === FACILITIES.length;
  const error = periodError(scope);
  const canAsk = text.trim() && !error && scope.facilityIds.length > 0 && !busy;

  function toggle(id) {
    const ids = scope.facilityIds.includes(id) ? scope.facilityIds.filter((x) => x !== id) : [...scope.facilityIds, id];
    onScope({ ...scope, facilityIds: FACILITIES.map((f) => f.id).filter((x) => ids.includes(x)) });
  }

  function pickPreset(value) {
    setPreset(value);
    if (value) setText(fillPreset(value, scope)); // 직접 입력을 다시 고르면 질문은 그대로 둔다
  }

  function submit(event) {
    event.preventDefault();
    if (!canAsk) return;
    onSubmit(text.trim());
    setText(""); // 질문은 카드에 남으므로 입력란은 비운다(차단 카드 안내: "위 입력란에 같은 질문을 넣어")
    setPreset("");
  }

  return (
    <form className="poc-card" onSubmit={submit}>
      <h2 className="poc-heading" style={{ margin: 0 }}>AI로 질문</h2>

      <fieldset className="q-fieldset">
        <legend className="poc-label">대상 설비 선택 (다중 선택 가능) · 총 {scope.facilityIds.length}개 선택됨</legend>
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm q-all"
          onClick={() => onScope({ ...scope, facilityIds: allOn ? [] : FACILITIES.map((f) => f.id) })}>
          {allOn ? "전체 해제" : "전체 선택"}
        </button>
        <div className="fac-grid">
          {FACILITIES.map((f) => (
            <label key={f.id} className="fac-item">
              <span className="fac-item__id">
                <input type="checkbox" checked={scope.facilityIds.includes(f.id)} onChange={() => toggle(f.id)} />
                <strong>{f.id}</strong>
              </span>
              <span className="poc-caption poc-muted">{f.name}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="q-row">
        <label className="poc-field">
          <span className="poc-label">자주 확인하는 내용</span>
          <select className="poc-input" value={preset} onChange={(e) => pickPreset(e.target.value)}>
            <option value="">직접 입력 (자유 질문)</option>
            {PRESETS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <div className="poc-field">
          <span className="poc-caption poc-muted">조회 가능 기간 {DATA_MIN} ~ {DATA_MAX}</span>
          <div className="q-period">
            <input className="poc-input" type="date" aria-label="시작일" min={DATA_MIN} max={DATA_MAX} value={scope.start}
              onChange={(e) => onScope({ ...scope, start: e.target.value })} aria-invalid={Boolean(error)} />
            <span aria-hidden="true">~</span>
            <input className="poc-input" type="date" aria-label="종료일" min={DATA_MIN} max={DATA_MAX} value={scope.end}
              onChange={(e) => onScope({ ...scope, end: e.target.value })} aria-invalid={Boolean(error)} />
          </div>
          {error && <span className="poc-error" role="alert">{error}</span>}
        </div>
      </div>

      <label className="poc-field">
        <span className="poc-label">질문</span>
        <textarea className="poc-textarea" rows={3} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="발전량, 기상관측, 결측 여부 또는 정산 관련 질문을 자연어로 입력해 보세요 (예: 2025 상반기 발전량 합계는?)" />
      </label>

      <div className="poc-card__head">
        <button type="button" className="poc-btn poc-btn--secondary" onClick={() => { setText(""); setPreset(""); }}>Clear</button>
        <button type="submit" className="poc-btn poc-btn--primary" disabled={!canAsk}>질문하기</button>
      </div>
    </form>
  );
}
