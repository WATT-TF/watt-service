import { BarChart3, FileText } from "lucide-react";
import { useState } from "react";

import { figureFacilities, figurePeriods, highlightParts, resultView, sourceLabel, splitAnswer } from "../lib/answerParts.js";
import { CAVEAT_LABEL, formatFigure, formatPeriod, formatRaw } from "../lib/labels.js";

// 질문과 근거 화면의 답 조각. 수치는 06 응답 값을 소수점 3자리로만 표시하고 원본은 title 로 보인다(다시 계산하지 않음).
const isEstimate = (f, caveats) => f.unit === "원" && caveats.includes("ESTIMATED_SETTLEMENT");
const FigureValue = ({ f }) => <span title={`${formatRaw(f.value)} ${f.unit ?? ""}`}>{formatFigure(f.value)}<small>{f.unit}</small></span>;
const facilityText = (ids) => (ids.length <= 3 ? ids.join(", ") : `${ids.slice(0, 3).join(", ")} 외 ${ids.length - 3}기`);

// 답 문장: 결과 문장은 크게, 산식·조건·한계 절은 아래 "라벨 | 내용" 줄로(splitAnswer). figures 값과 글자가 같은 숫자만 강조
// 설비 ID(BR-PV04)가 "-" 에서 줄이 갈리지 않게 묶는다
const keepIds = (t) => t.split(/([A-Z]{2}-PV\d{2})/).map((x, i) => (i % 2 ? <span key={i} className="qa-id">{x}</span> : x));

export function AnswerText({ text, figures }) {
  const { main, items } = splitAnswer(text);
  const hl = (t) => highlightParts(t, figures).map((p, i) => (p.hit ? <b key={i}>{p.text}</b> : <span key={i}>{keepIds(p.text)}</span>));
  return (
    <div className="qa-answer__body">
      {main && <p className="qa-answer__text">{hl(main)}</p>}
      {items.length > 0 && (
        <dl className="qa-answer__basis">
          {items.map((it, i) => <div key={i}><dt>{it.label ?? ""}</dt><dd>{hl(it.body)}</dd></div>)}
        </dl>
      )}
    </div>
  );
}

function PanelHead({ icon, title, sub, estimate = false }) {
  const Icon = icon;
  return (
    <div className="qa-panel__head">
      <span className="qa-iconbox" aria-hidden="true"><Icon size={22} /></span>
      <div><h3>{title}{estimate && <i className="w-tag">추정</i>}</h3><p>{sub}</p></div>
    </div>
  );
}

// 근거와 한계: 근거 자료 한 줄씩(파일·행 수, 필터 문법은 펼쳐 보기) → 수치 기간(기간이 다르면 줄을 나눔) → 설비 → 데이터 한계
export function EvidencePanel({ answer }) {
  const { evidence = [], figures = [], data_caveats: caveats = [] } = answer;
  const periods = figurePeriods(figures);
  const ids = figureFacilities(figures);
  return (
    <section className="qa-panel">
      <PanelHead icon={FileText} title="근거와 한계" sub="답변에 사용된 데이터와 산정 기준입니다." />
      <dl className="qa-kv">
        {evidence.map((e, i) => (
          <div key={`e${i}`}>
            <dt>자료 {evidence.length > 1 ? i + 1 : ""}</dt>
            <dd>
              {sourceLabel(e.source_file)} · {formatRaw(e.row_count)}행
              <details className="w-more"><summary>조건 보기</summary><span>{e.source_file}</span><span>필터 {e.filter}</span><span>열 {e.columns?.join(", ")}</span></details>
            </dd>
          </div>
        ))}
        {evidence.length === 0 && <div><dt>자료</dt><dd className="h-muted">근거 없음</dd></div>}
        {periods.map((p) => (
          <div key={`p${p.start}${p.end}`}>
            <dt>기간</dt>
            <dd>{formatPeriod(p.start, p.end)} <small title={p.names.join(", ")}>{p.names.length > 3 ? `${p.names.slice(0, 2).join(" · ")} 외 ${p.names.length - 2}개` : p.names.join(" · ")}</small></dd>
          </div>
        ))}
        {ids.length > 0 && <div><dt>설비</dt><dd title={ids.join(", ")}>{facilityText(ids)} <small>{ids.length}기</small></dd></div>}
        <div>
          <dt>데이터 한계</dt>
          <dd>
            {caveats.length ? (
              <ul className="qa-caveats">{caveats.map((c) => <li key={c}><strong>{CAVEAT_LABEL[c]?.label ?? c}</strong> <span>{CAVEAT_LABEL[c]?.text}</span></li>)}</ul>
            ) : <span className="h-muted">해당하는 데이터 한계 없음</span>}
            {caveats.length > 0 && <details className="w-more"><summary>한계 코드 보기</summary><code>{caveats.join(", ")}</code></details>}
          </dd>
        </div>
      </dl>
    </section>
  );
}

// 결과 상세: 응답 수치에 맞춰 바꾼다. 같은 단위 수치가 여럿이면 같은 축 막대, 하나면 값과 단위. 산식은 응답의 formula 그대로
export function ResultPanel({ answer }) {
  const [all, setAll] = useState(false);
  const { figures = [], data_caveats: caveats = [] } = answer;
  const { bars, headlines } = resultView(figures);
  const top = Math.max(...bars.map((f) => f.value), 0);
  const formulas = [...new Set([...headlines, ...bars].map((f) => f.formula).filter(Boolean))].slice(0, 2);
  const periods = figurePeriods([...headlines, ...bars]);
  const sub = periods.length === 1 ? `${formatPeriod(periods[0].start, periods[0].end)} 기준 · 응답 수치 ${figures.length}개` : `응답 수치 ${figures.length}개`;

  return (
    <section className="qa-panel">
      <PanelHead icon={BarChart3} title="결과 상세" sub={sub} estimate={figures.some((f) => isEstimate(f, caveats))} />
      {figures.length === 0 && <p className="h-muted">수치가 없는 답이에요{answer.status === "refused" ? "(범위 밖 질문이라 수치를 만들지 않았어요)" : ""}.</p>}
      {headlines.length > 0 && (
        <div className="qa-headlines">
          {headlines.map((f) => (
            <div key={`${f.name}-${f.facility_id ?? ""}`} className="qa-headline">
              <span>{f.name}{isEstimate(f, caveats) && <i className="w-tag">추정</i>}</span>
              <strong><FigureValue f={f} /></strong>
            </div>
          ))}
        </div>
      )}
      {bars.length > 0 && (
        <ul className="qa-bars">
          {bars.map((f) => (
            <li key={`${f.name}-${f.facility_id ?? ""}`}>
              <span className="qa-bars__name">{f.name}</span>
              <span className="qa-bars__track"><i className={f.value === top ? "is-top" : ""} style={{ width: `${top ? (f.value / top) * 100 : 0}%` }} /></span>
              <strong><FigureValue f={f} /></strong>
            </li>
          ))}
        </ul>
      )}
      {formulas.length > 0 && (
        <div className="qa-formula">
          <span>산식 (응답 기록)</span>
          {formulas.map((t) => <code key={t}>{t}</code>)}
        </div>
      )}
      {figures.length > 1 && <button type="button" className="h-link" onClick={() => setAll(!all)}>{all ? "수치 접기" : `수치 전체 보기(${figures.length}개)`}</button>}
      {all && (
        <div className="w-table">
          <div className="w-row w-row--head" style={{ gridTemplateColumns: "1.2fr 1fr 64px 1fr" }}><span>이름</span><span className="w-r">값</span><span>단위</span><span>기간·설비</span></div>
          {figures.map((f, i) => (
            <div key={i} className="w-row" style={{ gridTemplateColumns: "1.2fr 1fr 64px 1fr" }}>
              <span className="w-cut">{f.name}</span><span className="w-num w-r" title={formatRaw(f.value)}>{formatFigure(f.value)}</span><span>{f.unit}</span>
              <span className="w-cut h-muted">{[formatPeriod(f.period_start, f.period_end), f.facility_id === "ALL" ? "여러 설비 합" : f.facility_id].filter(Boolean).join(" · ")}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
