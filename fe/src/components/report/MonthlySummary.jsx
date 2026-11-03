import { Database, Info } from "lucide-react";
import { useState } from "react";

import { md } from "./reportText.js";
import Trend from "./Trend.jsx";
import { TrendBars, TrendLine } from "./TrendCharts.jsx";

const ym = (d) => `${d.slice(0, 4)}년 ${d.slice(5, 7)}월`;
const findCmp = (kpis, key, to, basis) => kpis.find((k) => k.key === key)?.compare.find((c) => c.to === to && c.basis === basis);

// 주요 지표 비교 한 칸: 증감은 ▲▼ + 부호, 증가 빨강·감소 파랑(Trend). 비교할 수 없으면 사유를 보인다.
function CompareTile({ title, note, cmp, sub }) {
  const ch = cmp?.change;
  return (
    <div className="rm-tile">
      <span className="rm-tile__title">{title}{note && <small>{note}</small>}</span>
      {ch?.value == null
        ? <><strong className="rw-na">비교 불가</strong><em>{ch?.reason ?? "비교 자료 없음"}</em></>
        : <><strong><Trend change={ch}>{ch.display}{ch.display_unit}</Trend></strong>{sub && <em>{sub}</em>}</>}
    </div>
  );
}

// 시안 ④ 월간 · 요약·추이: 13개월 발전량·추정 정산액 추이, 주요 지표 비교, 추정 정산액 변화, 산출 관계, 안내·출처.
// 값은 본문 JSON 의 display 를 그대로 쓴다(다시 계산하지 않음).
export default function MonthlySummary({ body }) {
  const C = Object.fromEntries(body.comparisons.map((c) => [c.key, c]));
  const common = (key) => (C[key]?.common_facility_ids ? ` · 공통 설비 ${C[key].common_facility_ids.length}기 기준` : "");
  const pmDay = findCmp(body.kpis, "generation", "prev_month", "daily_mean");
  const changed = body.trend_13m.filter((m) => m.composition_changed).map((m) => ym(`${m.month}-01`));
  const sc = body.settlement_change;
  const rel = sc.ratios;
  const missing = body.checks.missing_rows.items;
  const files = body.sources.files.filter((f) => /^0[13]_/.test(f.file));
  const month = ym(body.period.start);
  const [hover, setHover] = useState(null); // 두 추이 그래프가 같은 달을 함께 표시한다

  return (
    <>
      <div className="rw-grid rm-grid">
        <div className="rw-col">
          <section className="rw-box">
            <div className="rw-boxhead"><h3 className="rw-title">최근 13개월 발전량 추이</h3><span className="rw-unit">단위 : MWh</span></div>
            <TrendBars months={body.trend_13m} ariaLabel="최근 13개월 발전량 막대 그래프" hover={hover} onHover={setHover} />
            {changed.length > 0 && <p className="rw-muted">◆ {changed.join(", ")}부터 설비 구성이 바뀌었습니다(대상 설비 수 변경).</p>}
          </section>
          <section className="rw-box">
            <div className="rw-boxhead"><h3 className="rw-title">최근 13개월 추정 정산액 추이</h3><span className="rw-unit">단위 : 만 원</span></div>
            <TrendLine months={body.trend_13m} ariaLabel="최근 13개월 추정 정산액 선 그래프" hover={hover} onHover={setHover} />
            {body.trend_13m.some((m) => !m.available) && <p className="rw-muted">자료가 없는 달은 0으로 잇지 않습니다.</p>}
          </section>
        </div>

        <section className="rw-box">
          <h3 className="rw-title">주요 지표 비교 <small>({month})</small></h3>
          <div className="rm-tiles">
            <CompareTile title="전월 총량 대비" cmp={findCmp(body.kpis, "generation", "prev_month", "total")}
              sub={pmDay?.change?.value != null ? `일평균 ${pmDay.change.display}${pmDay.change.display_unit}${common("prev_month")}` : null} />
            <CompareTile title="전년 동월 대비" cmp={findCmp(body.kpis, "generation", "prev_year_month", "total")}
              sub={C.prev_year_month ? `(${ym(C.prev_year_month.start)} 기준${common("prev_year_month")})` : null} />
            <CompareTile title="누계 일평균 대비" note="날짜별 설비 합계의 평균" cmp={findCmp(body.kpis, "ytd_generation", "prev_year_ytd", "daily_mean")}
              sub={C.ytd ? `(${ym(C.ytd.start)} ~ ${body.period.start.slice(5, 7)}월${common("prev_year_ytd")})` : null} />
            <div className="rm-tile rm-tile--note">
              <span className="rm-tile__title"><Info size={16} aria-hidden="true" className="rw-accent" />기준 및 참고사항</span>
              <ul>
                <li>당월 {body.period.days}일·전월 {C.prev_month?.days ?? "—"}일(달력 일수)</li>
                {C.ytd?.available && <li>누계일 {C.ytd.days}일 (전년 {C.prev_year_ytd?.days ?? "—"}일)</li>}
                {missing.slice(0, 2).map((x) => <li key={`${x.facility_id}${x.date}`}>{md(x.date)} {x.facility_id} 발전량 행 누락</li>)}
                {missing.length > 2 && <li>행 누락 외 {missing.length - 2}건</li>}
                {missing.length === 0 && <li>행 누락 없음</li>}
              </ul>
            </div>
          </div>
        </section>
      </div>

      <div className="rw-grid rm-grid rm-grid--gap">
        <section className="rw-box">
          <h3 className="rw-title">추정 정산액 변화 <small>({month})</small></h3>
          <div className="rw-tablewrap">
            <table className="rw-table rm-table">
              <thead><tr><th>구분</th>{sc.rows.map((r) => <th key={r.key}>{r.label}</th>)}</tr></thead>
              <tbody>
                <tr><td>추정 정산액 (만 원)</td>{sc.rows.map((r) => <td key={r.key} className={`n${r.settlement.value == null ? " rw-na" : ""}${r.key === "current" ? " rm-strong" : ""}`}>{r.settlement.display}</td>)}</tr>
                <tr><td>추정 정산단가 (원/kWh)</td>{sc.rows.map((r) => <td key={r.key} className={`n${r.unit_price.value == null ? " rw-na" : ""}`}>{r.unit_price.display}</td>)}</tr>
                <tr><td>SMP 주간평균의 월평균 (원/kWh)<small>날짜별 단순평균</small></td>{sc.rows.map((r) => <td key={r.key} className={`n${r.smp_daytime_mean.value == null ? " rw-na" : ""}`}>{r.smp_daytime_mean.display}</td>)}</tr>
              </tbody>
            </table>
          </div>
          {sc.facility_basis === "common" && <p className="rw-muted">설비 구성이 달라 공통 설비 {sc.facility_ids.length}기({sc.facility_ids.join("·")}) 기준으로 비교했습니다.</p>}
          <p className="rw-muted">※ {sc.footnote}</p>
        </section>
        <section className="rw-box">
          <h3 className="rw-title">추정 정산액 비교 관계 <small>(지표 간 산출 관계)</small></h3>
          {rel.settlement.value == null ? <p className="rw-muted">{sc.relation_text}</p> : (
            <div className="rm-relation">
              <div><strong>{rel.settlement.display}</strong><span>추정 정산액 비<br />(당월/전월)</span></div>
              <b>≈</b>
              <div><strong className="rw-accent">{rel.generation.display}</strong><span>발전량 비<br />(당월/전월)</span></div>
              <b>×</b>
              <div><strong className="rw-accent">{rel.unit_price.display}</strong><span>추정 정산단가 비<br />(당월/전월)</span></div>
            </div>
          )}
          <p className="rw-info"><Info size={16} aria-hidden="true" />세 지표의 산술 관계이며, 원인별 기여율이 아닙니다.</p>
        </section>
      </div>

      <div className="rw-grid rm-grid rm-grid--gap">
        <section className="rw-box rm-notice">
          <span className="rw-mini__icon"><Info size={16} aria-hidden="true" /></span>
          <div>
            <b>주요 안내사항</b>
            <ul>
              <li>본 보고서는 자료 기준(~{body.basis.data_until})까지의 제공 데이터를 기준으로 생성되었습니다.</li>
              <li>기상 조건 등 외부 요인과 추정 정산액 변화의 인과관계는 분석하지 않습니다. 지표 비교용 자료입니다.</li>
            </ul>
          </div>
        </section>
        <section className="rw-box rm-notice">
          <span className="rw-mini__icon"><Database size={16} aria-hidden="true" /></span>
          <div>
            <b>데이터 출처</b>
            <ul>
              {files.map((f) => <li key={f.file}>{f.file} — {f.use}</li>)}
              <li className="rw-muted">{body.sources.attribution}</li>
            </ul>
          </div>
        </section>
      </div>
    </>
  );
}
