import { MONTH_MAX, MONTH_MIN } from "../lib/facilities.js";
import QuestionForm from "../components/QuestionForm.jsx";

// QUESTIONS d_search: 설비·기간을 골라 질문하거나, 월간 보고서를 만든다.
export default function DSearch({ scope, onScope, month, onMonth, onBack, onAsk, onMakeReport }) {
  const monthOk = month >= MONTH_MIN && month <= MONTH_MAX;
  return (
    <div className="page">
      <div><button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onBack}>← 돌아가기</button></div>

      <QuestionForm scope={scope} onScope={onScope} onSubmit={onAsk} />

      <section className="poc-card">
        <h2 className="poc-heading" style={{ margin: 0 }}>월간 보고서</h2>
        <div className="q-row" style={{ alignItems: "end" }}>
          <label className="poc-field">
            <span className="poc-label">대상 월</span>
            <input className="poc-input" type="month" min={MONTH_MIN} max={MONTH_MAX} value={month}
              onChange={(e) => onMonth(e.target.value)} aria-invalid={!monthOk} />
            <span className="poc-caption poc-muted">선택 가능 {MONTH_MIN} ~ {MONTH_MAX}</span>
          </label>
          <div style={{ justifySelf: "end" }}>
            <button type="button" className="poc-btn poc-btn--primary" disabled={!monthOk} onClick={() => onMakeReport(month)}>월간 보고서 만들기</button>
          </div>
        </div>
        <p className="poc-caption poc-muted" style={{ margin: 0 }}>
          질문·설비·기간과 상관없이 고른 달의 보고서를 만들어 보관함에 자동 저장하고, 바로 보여 드려요. 같은 달을 다시 만들면 새 문서로 하나 더 저장돼요.
        </p>
      </section>
    </div>
  );
}
