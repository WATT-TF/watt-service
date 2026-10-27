import { useState } from "react";

import { ApiError, ask } from "./api/client.js";
import AnswerCard from "./components/AnswerCard.jsx";

// 골격 화면: 질의 입력 → /api/ask → 답변 카드. 이력·리포트 화면은 design-ref/ 시안을 보고 이어서 만든다.
export default function App() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [showJson, setShowJson] = useState(false);

  async function submit(text) {
    if (!text.trim()) return;
    setLoading(true);
    setError(null);
    try {
      setAnswer(await ask(text.trim()));
    } catch (e) {
      setAnswer(null);
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <main style={{ maxWidth: 960, margin: "0 auto", padding: "var(--poc-space-6)" }}>
      <h1 className="poc-title">보령 태양광 근거형 질의응답 PoC</h1>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit(question);
        }}
        style={{ display: "flex", gap: "var(--poc-space-2)", margin: "var(--poc-space-4) 0" }}
      >
        <input
          className="poc-input"
          style={{ flex: 1 }}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="예: 지난달 설비별 발전량 합계를 알려줘"
          aria-label="질의"
        />
        <button type="submit" className="poc-btn poc-btn--primary" disabled={loading}>
          {loading ? "답변 생성 중…" : "질의하기"}
        </button>
      </form>

      {error && <p className="poc-callout poc-body">{error}</p>}
      {answer && (
        <AnswerCard answer={answer} onShowJson={() => setShowJson((v) => !v)} onRerun={() => submit(answer.question)} />
      )}
      {answer && showJson && <pre className="poc-body-sm" style={{ whiteSpace: "pre-wrap", overflowX: "auto" }}>{JSON.stringify(answer, null, 2)}</pre>}
    </main>
  );
}
