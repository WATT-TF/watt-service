import { useOutletContext } from "react-router-dom";

import QuestionForm from "../components/QuestionForm.jsx";
import { useScopeSync } from "../lib/hooks.js";

// QUESTIONS d_search: 설비·기간을 골라 질문한다. 운영보고서는 운영보고서 메뉴(/reports)에서 만든다.
// 설비·기간은 홈과 같이 자료 기준에 맞춘다(설비는 /api/facilities, 기간 상한은 공개 상한).
export default function DSearch({ scope, onScope, onBack, onAsk }) {
  const basis = useOutletContext();
  const { facilities } = useScopeSync(basis, scope, onScope);
  return (
    <div className="page">
      <div><button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onBack}>← 돌아가기</button></div>

      <QuestionForm scope={scope} onScope={onScope} onSubmit={onAsk} list={facilities} max={basis.publicUntil} />
    </div>
  );
}
