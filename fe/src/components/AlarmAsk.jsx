import { MessageSquare } from "lucide-react";
import { useRef, useState } from "react";

import { askText } from "../lib/alarms.js";

// 알림으로 질문하기 상자: 알림 종류별 예시 문장을 채운 입력창 + 묻기. 고쳐서 물을 수 있다.
// 메인을 거치지 않고 바로 질문(references type alarm, scope 없음)으로 보내 질문과 근거 화면으로 간다.
export default function AlarmAsk({ alarmId, type, note, onAsk, inputRef }) {
  const own = useRef(null);
  const ref = inputRef ?? own;
  const [text, setText] = useState(() => askText(type));

  function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (!question) { ref.current?.focus(); return; }
    onAsk(question, { references: [{ type: "alarm", id: alarmId }] });
  }

  return (
    <form className="al-ask" onSubmit={submit} aria-label="이 알림으로 질문하기">
      <MessageSquare size={16} aria-hidden="true" />
      <span>
        <input ref={ref} className="h-input" value={text} onChange={(e) => setText(e.target.value)} maxLength={4096}
          placeholder="이 알림에 대해 궁금한 내용을 입력하세요" aria-label="질문 입력" />
        {note && <small>{note}</small>}
      </span>
      <button type="submit" className="h-btn h-btn--primary">묻기</button>
    </form>
  );
}
