// SCRAP 템플릿: 질문 1건의 답변 카드를 저장 시점 그대로 보여 준다(본문 = 06 답 원본).
// 순서(ScrapT NOTE B): 질문·기간·응답 시간·상태 → 요약 → 수치 → 근거 → 데이터 한계 → 해석 → 차트 → 꼬리 줄
import { AnswerBody, StatusChip } from "./AnswerCard.jsx";
import { formatPeriod, metaText } from "../lib/labels.js";

export default function ScrapBody({ doc }) {
  const answer = doc.body;
  const period = doc.answer_scope?.period;
  const { footer = {} } = doc;
  return (
    <article className="poc-card">
      <div className="poc-card__head">
        <div style={{ display: "grid", gap: "var(--poc-space-1)" }}>
          <h3 className="poc-heading" style={{ margin: 0 }}>{answer.question}</h3>
          <span className="poc-caption poc-muted">
            {period ? formatPeriod(period.start, period.end) : "–"} · {metaText(answer.meta)}
          </span>
        </div>
        <StatusChip status={answer.status} />
      </div>

      <AnswerBody answer={answer} />

      <footer className="doc-foot">
        <span>데이터 출처 00~04 제공 데이터 · 제공 종료 {doc.data_scope?.data_until ?? "–"}</span>
        <span>
          스크랩 번호 {footer.report_no ?? "–"} · 검증 서명 {footer.signature ?? "–"} · 모델 {footer.model ?? "–"} · 프롬프트 {footer.prompt_version ?? "–"} · query_id {footer.query_ids?.[0] ?? "–"}
        </span>
      </footer>
    </article>
  );
}
