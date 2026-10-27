// 보령 태양광 PoC 화면 UI 키트 — 답변 카드 예시 (v1.0)
// 06 스키마 JSON 한 건을 받아 상세 답변 카드로 그립니다.
// 필요: npm i lucide-react  ·  tokens.css, poc-ui.css 를 먼저 불러옵니다.

import { Ban, CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import { CAVEAT_LABEL, STATUS_LABEL, formatPeriod, formatValue, isVerified } from "../lib/labels.js";

const STATUS_ICON = { answered: CircleCheck, partial: CircleAlert, refused: Ban };

export function StatusChip({ status }) {
  const s = STATUS_LABEL[status];
  if (!s) return null;
  const Icon = STATUS_ICON[status];
  return (
    <span className={`poc-chip ${s.chip}`}>
      <Icon aria-hidden="true" />
      {s.label}
    </span>
  );
}

export function CaveatBadge({ code }) {
  const c = CAVEAT_LABEL[code];
  return (
    <span className="poc-caveat" title={code}>
      <TriangleAlert aria-hidden="true" />
      {c ? c.label : code}
    </span>
  );
}

export default function AnswerCard({ answer, onShowJson, onRerun }) {
  // 검증을 통과하지 못한 응답은 답변 화면에 그리지 않습니다(이력 화면에서 '검증 실패'로 표시).
  if (!isVerified(answer)) return null;

  const { question, status, answer_summary, figures = [], evidence = [], data_caveats = [], interpretation, meta = {} } = answer;

  return (
    <article className="poc-card">
      <div className="poc-card__head">
        <h3 className="poc-heading">{question}</h3>
        <StatusChip status={status} />
      </div>

      <p className="poc-callout poc-body" style={{ margin: 0 }}>{answer_summary}</p>

      {figures.length > 0 && (
        <div className="poc-table-wrap">
          <table className="poc-table">
            <thead>
              <tr><th>항목</th><th className="poc-num">값</th><th>설비</th><th>기간</th></tr>
            </thead>
            <tbody>
              {figures.map((f, i) => (
                <tr key={i}>
                  <td>
                    {f.name}{" "}
                    {f.unit === "원" && data_caveats.includes("ESTIMATED_SETTLEMENT") && <span className="poc-tag-estimate">추정</span>}
                  </td>
                  <td className="poc-num" title={`${f.value} · ${f.formula}`}>{formatValue(f.value, f.unit)}</td>
                  <td>{f.facility_id ?? ""}</td>
                  <td className="poc-nowrap">{formatPeriod(f.period_start, f.period_end)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data_caveats.length > 0 && (
        <section style={{ display: "grid", gap: "var(--poc-space-3)" }}>
          <h4 className="poc-subheading">데이터 한계</h4>
          <ul className="poc-caveat-list">
            {data_caveats.map((code) => (
              <li key={code}>
                <CaveatBadge code={code} />
                <span>{CAVEAT_LABEL[code]?.text ?? ""}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {evidence.length > 0 && (
        <section style={{ display: "grid", gap: "var(--poc-space-3)" }}>
          <h4 className="poc-subheading">근거</h4>
          <ul className="poc-evidence">
            {evidence.map((e, i) => (
              <li key={i}>
                <span className="poc-label">{e.source_file}</span>
                <span className="poc-muted">{e.filter}</span>
                <span className="poc-caption">열: {e.columns.join(", ")} · {e.row_count}행</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {interpretation && (
        <p className="poc-note poc-body-sm" style={{ margin: 0 }}>
          <span className="poc-tag-estimate">추정</span> {interpretation}
        </p>
      )}

      <div className="poc-card__head">
        <div className="poc-meta">
          <span>{meta.model}</span>
          {meta.latency_ms != null && <span>응답 {(meta.latency_ms / 1000).toFixed(1)}초</span>}
          <span>검증 통과</span>
        </div>
        <div style={{ display: "flex", gap: "var(--poc-space-2)" }}>
          <button type="button" className="poc-btn poc-btn--ghost poc-btn--sm" onClick={onShowJson}>JSON 보기</button>
          <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onRerun}>다시 실행하기</button>
        </div>
      </div>
    </article>
  );
}
