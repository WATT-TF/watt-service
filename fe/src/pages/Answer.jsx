import { Info, Search, Send, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";

import FacilityPicker from "../components/FacilityPicker.jsx";
import PeriodPicker from "../components/PeriodPicker.jsx";
import QuestionCard from "../components/QuestionCard.jsx";
import { DATA_MAX, DATA_MIN } from "../lib/facilities.js";
import { useScopeSync } from "../lib/hooks.js";

// 질문과 근거: 조건(설비·기간)과 질문 입력 + 답변 카드(위로 갈수록 최신). 화면 메모리에만 있어 새로고침하면 비워진다.
// 질문 답은 채점 경로 코드가 제공 데이터 전체를 읽는다(리플레이 상한을 지키지 않음) → 기준을 늘 보인다.
export default function Answer({ cards, scope, onScope, onAsk, onScrap }) {
  const basis = useOutletContext();
  const { facilities } = useScopeSync(basis, scope, onScope);
  const [text, setText] = useState("");
  const input = useRef(null);
  const question = text.trim();
  const canAsk = Boolean(question) && scope.facilityIds.length > 0 && scope.start && scope.end;
  const dataUntil = cards.find((c) => c.dataScope?.data_until)?.dataScope.data_until ?? DATA_MAX;

  function reask(card) {
    setText(card.question);
    if (card.scope) onScope(card.scope);
    window.scrollTo({ top: 0, behavior: "smooth" });
    input.current?.focus();
  }

  return (
    <div className="w-page w-page--narrow">
      <header className="w-head">
        <h1>질문과 근거</h1>
        <p>보령·신보령 태양광의 발전량·기상·SMP 데이터를 근거로 답합니다.</p>
      </header>

      <section className="w-card">
        <div className="w-filters">
          <div className="w-fgroup"><span>설비 범위</span>
            <FacilityPicker list={facilities} selected={scope.facilityIds} onApply={(ids) => onScope({ ...scope, facilityIds: ids })} />
          </div>
          <div className="w-fgroup"><span>기간</span>
            <PeriodPicker key={basis.publicUntil} value={{ start: scope.start, end: scope.end }} min={DATA_MIN} max={basis.publicUntil} onApply={(p) => onScope({ ...scope, ...p })} />
          </div>
        </div>
        <form className="h-ask" onSubmit={(e) => { e.preventDefault(); if (canAsk) { onAsk(question); setText(""); } }}>
          <Search size={22} aria-hidden="true" className="h-ask__icon" />
          <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder="궁금한 내용을 입력하세요" aria-label="질문 입력" maxLength={4096} />
          {text && <button type="button" className="h-iconbtn" aria-label="입력 지우기" onClick={() => setText("")}><X size={18} /></button>}
          <button type="submit" className="h-btn h-btn--primary h-ask__btn" disabled={!canAsk}><Send size={18} aria-hidden="true" /> 질문하기</button>
        </form>
        <p className="w-info" style={{ margin: 0 }}><Info size={18} aria-hidden="true" /> 질문 답 기준: 전체 제공 데이터 · ~{dataUntil}{basis.mode === "replay" ? " (리플레이 기준일과 다름)" : ""}</p>
      </section>

      {cards.length === 0 && (
        <section className="w-card"><p className="w-empty">아직 질문이 없어요. <Link to="/" className="h-link">홈</Link>에서 자주 하는 질문으로 시작해 보세요.</p></section>
      )}
      {cards.map((card) => <QuestionCard key={card.id} card={card} onScrap={onScrap} onReask={reask} onAlternative={(alt) => onAsk(alt)} />)}
    </div>
  );
}
