import { MessageSquare } from "lucide-react";
import { useRef, useState } from "react";

// 화면 안 질문 상자: 입력창 + 묻기. 메인을 거치지 않고 onSubmit(질문)으로 바로 보낸다(App ask → 질문과 근거 화면).
// 알림(예시 문장)·보관함 문서(빈칸)·검증로그(원래 질문)에서 쓴다. 보낼 조건(references·scope)은 부르는 쪽이 정한다.
export default function AskBox({ initial = "", placeholder, note, submitLabel = "묻기", label, onSubmit, inputRef, autoFocus = false }) {
  const own = useRef(null);
  const ref = inputRef ?? own;
  const [text, setText] = useState(initial);

  function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (!question) { ref.current?.focus(); return; }
    onSubmit(question);
  }

  return (
    <form className="al-ask" onSubmit={submit} aria-label={label}>
      <MessageSquare size={16} aria-hidden="true" />
      <span>
        <input ref={ref} className="h-input" value={text} onChange={(e) => setText(e.target.value)} maxLength={4096} autoFocus={autoFocus}
          placeholder={placeholder} aria-label="질문 입력" />
        {note && <small>{note}</small>}
      </span>
      <button type="submit" className="h-btn h-btn--primary">{submitLabel}</button>
    </form>
  );
}
