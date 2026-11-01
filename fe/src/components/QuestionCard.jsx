import { useState } from "react";
import { useNavigate } from "react-router-dom";

import AnswerCard from "./AnswerCard.jsx";
import { useElapsed } from "../lib/hooks.js";
import { ERROR_TEXT, formatPeriod } from "../lib/labels.js";

function Pending({ startedAt }) {
  const sec = useElapsed(startedAt);
  return (
    <>
      <div className="poc-card__head">
        <span className="poc-caption" style={{ color: "var(--poc-accent)", fontWeight: 700 }}>{sec}초 경과</span>
        <span className="poc-chip poc-chip--partial">답변 만드는 중</span>
      </div>
      <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>
        처리 중 · 120초 안에 끝나지 않으면 시스템 오류(시간 초과) 카드로 바뀌어요. 답변과 검증이 끝나면 이 자리에 바로 표시돼요.
      </p>
    </>
  );
}

// 질문 1건의 카드. card.status: pending | done | blocked | failed
// 답변 불가 카드의 [대안으로 질문하기]는 대안 문장을 입력란에 넣고 바로 질문한다(onAsk).
export default function QuestionCard({ card, onScrap, onAsk }) {
  const navigate = useNavigate();
  const [showJson, setShowJson] = useState(false);
  const { status, question } = card;
  const period = card.scope ? `참고한 기간 ${formatPeriod(card.scope.start, card.scope.end)}` : null;
  const took = `응답 ${card.elapsedMs != null ? `${(card.elapsedMs / 1000).toFixed(1)}초` : "–"}`;

  if (status === "done") {
    return (
      <div style={{ display: "grid", gap: "var(--poc-space-3)" }}>
        <AnswerCard answer={card.answer} period={period} alternatives={card.alternatives} onAlternative={onAsk}
          onShowJson={() => setShowJson((v) => !v)} onScrap={() => onScrap(card)} scrapState={card.scrap ?? "idle"} />
        {showJson && <pre className="poc-body-sm poc-note" style={{ whiteSpace: "pre-wrap", overflowX: "auto", margin: 0 }}>{JSON.stringify(card.answer, null, 2)}</pre>}
      </div>
    );
  }

  return (
    <article className="poc-card" style={status === "pending" ? { borderStyle: "dashed" } : undefined}>
      <div style={{ display: "grid", gap: "var(--poc-space-1)" }}>
        <h3 className="poc-heading" style={{ margin: 0 }}>{question}</h3>
        {status === "blocked" && <span className="poc-caption poc-muted">{took} · 재시도 {card.retryCount ?? 2}회</span>}
        {status === "failed" && <span className="poc-caption poc-muted">{took}</span>}
      </div>
      {status === "pending" && <Pending startedAt={card.startedAt} />}
      {status === "blocked" && (
        <>
          <span className="poc-chip poc-chip--failed">답변 차단 · 검증 실패</span>
          <p className="poc-note poc-body" style={{ margin: 0 }}>
            검증을 통과하지 못해 답변을 보여 드리지 않아요. 근거로 확인되지 않은 수치는 내보내지 않습니다. 다시 질문하려면 위 입력란에 같은 질문을 넣어 주세요.
            {card.reason && <><br /><span className="poc-muted">막힌 이유 · {card.reason}</span></>}
          </p>
        </>
      )}
      {status === "failed" && (
        <>
          <span className="poc-chip poc-chip--failed">시스템 오류 · 응답 실패</span>
          <p className="poc-note poc-body" style={{ margin: 0 }}>
            시스템 문제로 답변을 만들지 못했어요. 잠시 후 위 입력란에 같은 질문을 넣어 다시 질문해 주세요.
            <br /><span className="poc-muted">오류 구분 · {ERROR_TEXT[card.errorCode] ?? ERROR_TEXT.other_error}</span>
          </p>
        </>
      )}
      {(status === "blocked" || status === "failed") && (
        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" disabled={!card.queryId}
            onClick={() => navigate(`/logs/${encodeURIComponent(card.queryId)}`)}>검증로그 보기</button>
        </div>
      )}
    </article>
  );
}
