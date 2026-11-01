import QuestionCard from "../components/QuestionCard.jsx";
import QuestionForm from "../components/QuestionForm.jsx";

// QUESTIONS answer: 질문과 답변을 카드로 쌓는다(위로 갈수록 최신).
export default function Answer({ cards, scope, onScope, onBack, onAsk, onScrap }) {
  return (
    <div className="page">
      <div><button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onBack}>← 돌아가기</button></div>
      <QuestionForm scope={scope} onScope={onScope} onSubmit={onAsk} />
      <div style={{ display: "grid", gap: "var(--poc-space-4)" }}>
        {cards.map((card) => <QuestionCard key={card.id} card={card} onScrap={onScrap} onAsk={onAsk} />)}
      </div>
    </div>
  );
}
