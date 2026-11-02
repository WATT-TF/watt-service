import { useMemo, useState } from "react";

import { DATA_MIN, FACILITY_NAMES, PRESETS, fillPreset, periodError } from "../lib/facilities.js";

// "AI로 질문": 설비 선택 · 자주 확인하는 내용 · 조회 기간 · 질문 입력 (d_search)
// 설비 목록은 /api/facilities(list = useLoad 결과, 리플레이면 시계 기준으로 잘림), 이름은 FE 정의.
// 목록을 못 받으면 FE 고정 목록을 실자료처럼 보이지 않고 오류와 다시 시도만 보인다. max = 공개 상한.
export default function QuestionForm({ scope, onScope, onSubmit, list, max, busy = false }) {
  const [text, setText] = useState("");
  const [preset, setPreset] = useState("");
  const ids = useMemo(() => (list.data ?? []).map((f) => f.id), [list.data]);
  const allOn = ids.length > 0 && scope.facilityIds.length === ids.length;
  const error = periodError(scope, max);
  const canAsk = text.trim() && !error && scope.facilityIds.length > 0 && !busy;

  function toggle(id) {
    const next = scope.facilityIds.includes(id) ? scope.facilityIds.filter((x) => x !== id) : [...scope.facilityIds, id];
    onScope({ ...scope, facilityIds: ids.filter((x) => next.includes(x)) });
  }

  function pickPreset(value) {
    setPreset(value);
    if (value) setText(fillPreset(value, scope, ids)); // 직접 입력을 다시 고르면 질문은 그대로 둔다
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
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm q-all" disabled={ids.length === 0}
          onClick={() => onScope({ ...scope, facilityIds: allOn ? [] : ids })}>
          {allOn ? "전체 해제" : "전체 선택"}
        </button>
        {list.status === "loading" && <p className="poc-caption poc-muted">설비 목록을 불러오는 중이에요.</p>}
        {list.status === "error" && (
          <p className="poc-error" role="alert">
            설비 목록을 불러오지 못했어요.{" "}
            <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={list.reload}>다시 시도</button>
          </p>
        )}
        <div className="fac-grid">
          {ids.map((id) => (
            <label key={id} className="fac-item">
              <span className="fac-item__id">
                <input type="checkbox" checked={scope.facilityIds.includes(id)} onChange={() => toggle(id)} />
                <strong>{id}</strong>
              </span>
              <span className="poc-caption poc-muted">{FACILITY_NAMES[id] ?? ""}</span>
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
          <span className="poc-caption poc-muted">조회 가능 기간 {DATA_MIN} ~ {max}</span>
          <div className="q-period">
            <input className="poc-input" type="date" aria-label="시작일" min={DATA_MIN} max={max} value={scope.start}
              onChange={(e) => onScope({ ...scope, start: e.target.value })} aria-invalid={Boolean(error)} />
            <span aria-hidden="true">~</span>
            <input className="poc-input" type="date" aria-label="종료일" min={DATA_MIN} max={max} value={scope.end}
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
