import { FileSearch } from "lucide-react";
import { Link } from "react-router-dom";

import AnswerView from "./AnswerView.jsx";
import { useElapsed } from "../lib/hooks.js";
import { ERROR_TEXT, isVerified } from "../lib/labels.js";

function Pending({ startedAt }) {
  const sec = useElapsed(startedAt);
  return <p className="h-muted" style={{ margin: 0 }}><strong style={{ color: "var(--w-primary)" }}>{sec}초 경과</strong> · 답과 검증이 끝나면 이 자리에 보여요. 120초가 넘으면 시간 초과로 바뀌어요.</p>;
}

// 질문 1건의 카드. card.status: pending | done | blocked | failed
// 검증을 통과하지 못한 답은 그리지 않고 차단 카드로 보인다(07 원칙 ③).
export default function QuestionCard({ card, onScrap, onReask, onAlternative }) {
  const { status, question } = card;
  if (status === "done" && isVerified(card.answer)) return <AnswerView card={card} onScrap={onScrap} onReask={onReask} onAlternative={onAlternative} />;

  const took = card.elapsedMs != null ? `응답 ${(card.elapsedMs / 1000).toFixed(1)}초` : null;
  const tone = status === "pending" ? "neutral" : status === "failed" ? "failed" : "blocked";
  const title = status === "pending" ? "답변 만드는 중" : status === "failed" ? "시스템 오류 · 답을 만들지 못했어요" : "검증 차단 · 답을 보여 드리지 않아요";
  return (
    <article className="w-card" style={status === "pending" ? { borderStyle: "dashed" } : undefined}>
      <div className="w-card__title"><h2>{question}</h2><span className={`w-chip w-chip--${tone === "neutral" ? "retry" : tone}`}>{title}</span></div>
      {status === "pending" && <Pending startedAt={card.startedAt} />}
      {status !== "pending" && (
        <p className={`w-banner w-banner--${tone}`} style={{ margin: 0 }}>
          {status === "failed"
            ? <>시스템 문제로 답을 만들지 못했어요. 잠시 뒤 다시 질문해 주세요. <span className="h-muted">({ERROR_TEXT[card.errorCode] ?? ERROR_TEXT.other_error})</span></>
            : <>근거로 확인되지 않은 수치는 내보내지 않아요.{card.reason && <span className="h-muted"> 막힌 이유 · {card.reason}</span>}</>}
        </p>
      )}
      {status !== "pending" && (
        <div className="w-actions">
          {took && <span className="h-muted">{took}{status === "blocked" ? ` · 재시도 ${card.retryCount ?? 2}회` : ""}</span>}
          <button type="button" className="h-btn h-btn--outline" onClick={() => onReask(card)}>다시 묻기</button>
          {card.queryId && <Link className="h-btn h-btn--plain" to={`/logs/${encodeURIComponent(card.queryId)}`}><FileSearch size={16} aria-hidden="true" /> 검증로그 보기</Link>}
        </div>
      )}
    </article>
  );
}
