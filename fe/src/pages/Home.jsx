import { X } from "lucide-react";
import { useState } from "react";

// MAIN home: 질문을 입력하면 답변 화면으로 이동한다.
export default function Home({ onAsk }) {
  const [question, setQuestion] = useState("");
  const text = question.trim();

  function submit(event) {
    event.preventDefault();
    if (text) onAsk?.(text);
  }

  return (
    <section style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "var(--poc-space-6)", padding: "var(--poc-space-8) var(--poc-space-6)" }}>
      <div style={{ textAlign: "center", display: "grid", gap: "var(--poc-space-3)" }}>
        <h1 className="poc-title" style={{ margin: 0 }}>보령 태양광 근거형 질의응답 PoC</h1>
        <p className="poc-body poc-muted" style={{ margin: 0 }}>
          보령·신보령 태양광의 발전량·기상·SMP 데이터를 근거와 함께 답하는 질의응답 서비스
        </p>
      </div>

      <form onSubmit={submit} style={{ width: "100%", maxWidth: 720, display: "flex", alignItems: "center", gap: "var(--poc-space-2)" }}>
        <div style={{ position: "relative", flex: 1 }}>
          <input
            className="poc-input"
            style={{ borderRadius: 999, paddingInline: "var(--poc-space-6)", paddingRight: 48 }}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="예: 신보령 2호기 2026년 8월 발전량과 이용률은?"
            aria-label="질문 입력"
          />
          {question && (
            <button type="button" aria-label="입력 내용 지우기" onClick={() => setQuestion("")}
              style={{ position: "absolute", right: 8, top: "50%", transform: "translateY(-50%)", width: 32, height: 32, border: 0, borderRadius: "50%", background: "var(--poc-surface-sunken)", color: "var(--poc-ink-muted)", display: "flex", alignItems: "center", justifyContent: "center", cursor: "pointer" }}>
              <X size={16} aria-hidden="true" />
            </button>
          )}
        </div>
        <button type="submit" className="poc-btn poc-btn--primary" disabled={!text}>질문하기</button>
      </form>
    </section>
  );
}
