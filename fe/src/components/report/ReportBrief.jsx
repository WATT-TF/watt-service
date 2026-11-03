import { ClipboardCheck, ClipboardCopy } from "lucide-react";
import { useRef, useState } from "react";

// 보고용 문구 패널: 글(reportText.briefText)을 보여 주고 한 번에 복사한다. 인쇄·PDF에는 넣지 않는다.
// navigator.clipboard 는 https·localhost 에서만 있어, http 시연 주소에서는 글을 선택해 execCommand 로 복사하고
// 그것도 막히면 직접 복사하도록 안내한다.
export default function ReportBrief({ text }) {
  const ref = useRef(null);
  const [state, setState] = useState(null); // null | "ok" | "manual"

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("ok");
      return;
    } catch {
      // 아래 대체 경로
    }
    ref.current?.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    setState(ok ? "ok" : "manual");
  }

  return (
    <section className="w-card rv-brief" aria-label="보고용 문구">
      <div className="rw-boxhead">
        <div>
          <h2 className="rw-title">보고용 문구</h2>
          <p className="rw-unit">요약 3문장과 자료 기준·출처·유의사항을 함께 복사합니다. 유의사항은 뺄 수 없습니다.</p>
        </div>
        <button type="button" className="h-btn h-btn--primary" onClick={copy}>
          {state === "ok" ? <ClipboardCheck size={16} aria-hidden="true" /> : <ClipboardCopy size={16} aria-hidden="true" />}
          {state === "ok" ? "복사했어요" : "복사"}
        </button>
      </div>
      <textarea ref={ref} className="rv-brief__text" readOnly value={text} rows={text.split("\n").length} aria-label="보고용 문구 내용" />
      {state === "manual" && <p className="r-status r-status--warn" role="alert">이 주소에서는 자동 복사가 막혀 있어요. 글을 선택해 직접 복사해 주세요.</p>}
    </section>
  );
}
