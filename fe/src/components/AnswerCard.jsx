// 06 스키마 JSON 한 건을 답변 카드로 그린다. 스크랩 본문(SCRAP 템플릿)도 같은 AnswerBody 를 쓴다.
// 순서(Answer NOTE E): 상태 → 요약 → 수치 → 근거 → 데이터 한계 → 해석(추정) → 차트

import { Ban, CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";

import ChartView from "./ChartView.jsx";
import { CAVEAT_LABEL, STATUS_LABEL, formatRaw, isVerified, metaText } from "../lib/labels.js";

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

// 요약 → 수치 → 근거 → 데이터 한계 → 해석 → 차트. 값은 06 응답 그대로(수치 반올림 없음).
export function AnswerBody({ answer }) {
  const { status, answer_summary, figures = [], evidence = [], data_caveats = [], interpretation, chart } = answer;
  return (
    <>
      <p className="poc-callout poc-body" style={{ margin: 0 }}>{answer_summary}</p>

      {status === "refused" && figures.length === 0 && (
        <section className="answer-sec">
          <h4 className="poc-subheading">수치</h4>
          <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>없음 · 범위 밖 질문이라 수치를 만들지 않음</p>
        </section>
      )}

      {figures.length > 0 && (
        <section className="answer-sec">
          <h4 className="poc-subheading">수치</h4>
          <div className="poc-table-wrap">
            <table className="poc-table">
              <thead>
                <tr><th>이름</th><th className="poc-num">값</th><th>단위</th><th>산식</th><th className="poc-num">근거</th></tr>
              </thead>
              <tbody>
                {figures.map((f, i) => (
                  <tr key={i}>
                    <td>
                      {f.name}{" "}
                      {f.unit === "원" && data_caveats.includes("ESTIMATED_SETTLEMENT") && <span className="poc-tag-estimate">추정</span>}
                      {(f.facility_id || f.period_start) && (
                        <span className="poc-caption poc-muted" style={{ display: "block" }}>
                          {[f.facility_id, f.period_start === f.period_end ? f.period_start : `${f.period_start} ~ ${f.period_end}`].filter(Boolean).join(" · ")}
                        </span>
                      )}
                    </td>
                    <td className="poc-num poc-mono">{formatRaw(f.value)}</td>
                    <td>{f.unit}</td>
                    <td className="poc-mono poc-caption">{f.formula}</td>
                    <td className="poc-num">[{f.source_ref}]</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {evidence.length > 0 && (
        <section className="answer-sec">
          <h4 className="poc-subheading">근거</h4>
          <ul className="poc-evidence">
            {evidence.map((e, i) => (
              <li key={i}>
                <span className="poc-label">[{i}] {e.source_file}</span>
                <span className="poc-muted">필터 {e.filter}</span>
                <span className="poc-caption">열 {e.columns.join(", ")} · 행 {e.row_count}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {data_caveats.length > 0 && (
        <section className="answer-sec">
          <h4 className="poc-subheading">데이터 한계</h4>
          <ul className="poc-caveat-list">
            {data_caveats.map((code) => (
              <li key={code}>
                <CaveatBadge code={code} />
                <span><span className="poc-mono poc-caption poc-muted">{code}</span> {CAVEAT_LABEL[code]?.text ?? ""}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {interpretation && (
        <section className="answer-sec">
          <h4 className="poc-subheading">해석</h4>
          <p className="poc-note poc-body-sm" style={{ margin: 0 }}>
            <span className="poc-tag-estimate">추정</span> {interpretation}
          </p>
        </section>
      )}

      {chart && <ChartView chart={chart} />}
    </>
  );
}

export default function AnswerCard({ answer, period, alternatives = [], onAlternative, onShowJson, onScrap, scrapState = "idle" }) {
  // 검증을 통과하지 못한 응답은 답변 화면에 그리지 않습니다(차단 카드로 표시).
  if (!isVerified(answer)) return null;
  const { question, status, meta = {} } = answer;

  return (
    <article className="poc-card">
      <div className="poc-card__head">
        <div style={{ display: "grid", gap: "var(--poc-space-1)" }}>
          <h3 className="poc-heading" style={{ margin: 0 }}>{question}</h3>
          <span className="poc-caption poc-muted">{[period, metaText(meta)].filter(Boolean).join(" · ")}</span>
        </div>
        <StatusChip status={status} />
      </div>

      <AnswerBody answer={answer} />

      {status === "refused" && onAlternative && alternatives.map((alt) => (
        <div key={alt} className="alt-ask">
          <span className="poc-body-sm">대안 · {alt}</span>
          <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={() => onAlternative(alt)}>대안으로 질문하기</button>
        </div>
      ))}

      <div className="poc-card__head">
        <div className="poc-meta">
          <span>{meta.model}</span>
          <span>검증 통과</span>
        </div>
        <div style={{ display: "flex", gap: "var(--poc-space-2)" }}>
          {onShowJson && <button type="button" className="poc-btn poc-btn--ghost poc-btn--sm" onClick={onShowJson}>JSON 원문 보기</button>}
          {onScrap && (
            <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onScrap} disabled={scrapState !== "idle"}>
              {scrapState === "saving" ? "저장 중…" : scrapState === "saved" ? "스크랩됨" : "스크랩"}
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
