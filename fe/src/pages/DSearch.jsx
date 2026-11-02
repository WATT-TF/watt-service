import QuestionForm from "../components/QuestionForm.jsx";

// QUESTIONS d_search: 설비·기간을 골라 질문한다. 운영보고서는 운영보고서 메뉴(/reports)에서 만든다.
export default function DSearch({ scope, onScope, onBack, onAsk }) {
  return (
    <div className="page">
      <div><button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onBack}>← 돌아가기</button></div>

      <QuestionForm scope={scope} onScope={onScope} onSubmit={onAsk} />
    </div>
  );
}
