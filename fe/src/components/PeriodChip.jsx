import PeriodPicker from "./PeriodPicker.jsx";
import { periodDashLabel } from "../lib/dataDates.js";

// 조회 조건 · 기간 칩(MAIN v4 cond-chip). 미지정이면 "지정 안 함", 지정하면 파란 칩과 ×. 홈과 이어서 질문하기가 같이 쓴다.
// label: 칩 앞 글자(기본 "기간"), dayLabel: 하루만 고른 경우의 앞 글자(예: "대상일")
export default function PeriodChip({ value, min, max, onChange, label = "기간", dayLabel = label }) {
  const head = value && value.start === value.end ? dayLabel : label;
  return (
    <PeriodPicker key={max} value={value} min={min} max={max} onApply={onChange}
      trigger={({ open, toggle }) => (
        <div className={`v4-cond-chip${value ? " is-active" : ""}`}>
          <button type="button" className="v4-cond-chip__value" aria-haspopup="dialog" aria-expanded={open} onClick={toggle}>
            <span className="v4-cond-chip__label">{head}</span>
            {value ? periodDashLabel(value) : "지정 안 함"}
            <span className="v4-caret" aria-hidden="true">{open ? "▲" : "▼"}</span>
          </button>
          {value && <button type="button" className="v4-cond-chip__clear" aria-label={`${head} 해제`} onClick={() => onChange(null)}>×</button>}
        </div>
      )} />
  );
}
