import { Bookmark, Code2, FileSearch, FileText, Info, MessageSquareText } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import ChartView from "./ChartView.jsx";
import { AnswerChip } from "./WChips.jsx";
import { CAVEAT_LABEL, formatFigure, formatPeriod, formatRaw, metaText } from "../lib/labels.js";

const KPI_MAX = 3;

// 답변 카드(질문과 근거). 순서: 결론 한 문장 → 핵심 수치 → 그래프 → 근거·데이터 한계 → 해석(추정).
// 수치는 06 응답 값(재계산 없음)을 소수점 3자리로만 표시하고 원본은 title 로 보인다.
// status·data_caveats·근거(파일·행 수)는 늘 보이고, 필터 문법·열·한계 코드 같은 기술 내용은 "보기"를 펼쳐 본다.
export default function AnswerView({ card, onReask, onScrap, onAlternative }) {
  const [json, setJson] = useState(false);
  const [allFigs, setAllFigs] = useState(false);
  const a = card.answer;
  const { figures = [], evidence = [], data_caveats: caveats = [] } = a;
  const est = (f) => f.unit === "원" && caveats.includes("ESTIMATED_SETTLEMENT");
  const scope = card.answerScope;
  const scopeText = scope ? [scope.facility_ids?.length ? scope.facility_ids.join(", ") : null, scope.period ? formatPeriod(scope.period.start, scope.period.end) : null].filter(Boolean).join(" · ") : null;

  return (
    <article className="w-card">
      <div className="w-card__title">
        <h2>{a.question}</h2>
        <AnswerChip status={a.status} />
      </div>
      <p className="w-callout">{a.answer_summary}</p>

      {figures.length > 0 && (
        <div className="w-kpis">
          {figures.slice(0, KPI_MAX).map((f, i) => (
            <div className="w-kpi" key={i}>
              <span>{f.name} {est(f) && <i className="w-tag">추정</i>}</span>
              <strong title={`${formatRaw(f.value)} ${f.unit ?? ""}`}>{formatFigure(f.value)}<small>{f.unit}</small></strong>
              {(f.facility_id || f.period_start) && <em>{[f.facility_id === "ALL" ? "여러 설비 합" : f.facility_id, formatPeriod(f.period_start, f.period_end)].filter(Boolean).join(" · ")}</em>}
            </div>
          ))}
        </div>
      )}
      {figures.length > KPI_MAX && <button type="button" className="h-link" onClick={() => setAllFigs(!allFigs)}>{allFigs ? "수치 접기" : `수치 전체 보기(${figures.length}개)`}</button>}
      {allFigs && (
        <div className="w-table">
          <div className="w-row w-row--head" style={{ gridTemplateColumns: "1.2fr 1fr 70px 1.6fr 60px" }}><span>이름</span><span className="w-r">값</span><span>단위</span><span>산식</span><span>근거</span></div>
          {figures.map((f, i) => (
            <div key={i} className="w-row" style={{ gridTemplateColumns: "1.2fr 1fr 70px 1.6fr 60px" }}>
              <span className="w-cut">{f.name}</span><span className="w-num w-r" title={formatRaw(f.value)}>{formatFigure(f.value)}</span><span>{f.unit}</span><span className="w-cut h-muted">{f.formula}</span><span>[{f.source_ref}]</span>
            </div>
          ))}
        </div>
      )}
      {a.status === "refused" && figures.length === 0 && <p className="h-muted">범위 밖 질문이라 수치를 만들지 않았어요.</p>}

      {a.chart && <ChartView chart={a.chart} />}

      <div className="w-grid2">
        <div className="w-box">
          <p className="w-sub"><FileText size={16} aria-hidden="true" /> 근거</p>
          {evidence.length ? (
            <ul className="w-evlist">
              {evidence.map((e, i) => (
                <li key={i}>
                  <strong>[{i}] {e.source_file}</strong>
                  <span className="h-muted">{formatRaw(e.row_count)}행 사용</span>
                  <details className="w-more"><summary>필터·열 보기</summary><span>필터 {e.filter}</span><span>열 {e.columns?.join(", ")}</span></details>
                </li>
              ))}
            </ul>
          ) : <span className="h-muted">근거 없음</span>}
        </div>
        <div className="w-box">
          <p className="w-sub"><Info size={16} aria-hidden="true" /> 데이터 한계</p>
          {caveats.length ? (
            <ul className="w-caveats">{caveats.map((c) => <li key={c}><strong>{CAVEAT_LABEL[c]?.label ?? c}</strong><span className="h-muted">{CAVEAT_LABEL[c]?.text}</span></li>)}</ul>
          ) : <span className="h-muted">해당하는 데이터 한계 없음</span>}
          {caveats.length > 0 && <details className="w-more"><summary>한계 코드 보기</summary><code>{caveats.join(", ")}</code></details>}
        </div>
      </div>
      {a.interpretation && <p className="w-info"><i className="w-tag">추정</i> {a.interpretation}</p>}

      {a.status === "refused" && onAlternative && (card.alternatives ?? []).map((alt) => (
        <p key={alt} className="w-info">대안 · {alt} <button type="button" className="h-link" onClick={() => onAlternative(alt)}>대안으로 질문하기</button></p>
      ))}

      <div className="w-actions">
        <span className="h-muted">{[scopeText && `답변 범위 ${scopeText}`, metaText(a.meta)].filter(Boolean).join(" · ")}</span>
        <button type="button" className="h-btn h-btn--plain" onClick={() => onReask(card)}><MessageSquareText size={16} aria-hidden="true" /> 다시 묻기</button>
        <button type="button" className="h-btn h-btn--plain" onClick={() => onScrap(card)} disabled={(card.scrap ?? "idle") !== "idle"}>
          <Bookmark size={16} aria-hidden="true" /> {card.scrap === "saving" ? "저장 중…" : card.scrap === "saved" ? "스크랩됨" : "스크랩"}
        </button>
        {card.queryId && <Link className="h-btn h-btn--plain" to={`/logs/${encodeURIComponent(card.queryId)}`}><FileSearch size={16} aria-hidden="true" /> 검증 상세</Link>}
        <button type="button" className="h-btn h-btn--plain" aria-expanded={json} onClick={() => setJson(!json)}><Code2 size={16} aria-hidden="true" /> JSON {json ? "닫기" : "보기"}</button>
      </div>
      {json && <pre className="w-json">{JSON.stringify(a, null, 2)}</pre>}
    </article>
  );
}
