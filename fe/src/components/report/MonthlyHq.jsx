import { ChartColumn, ChevronRight, Database, FileText, Info, TriangleAlert, UserRound } from "lucide-react";

import HBars from "./HBars.jsx";
import { md, shortType } from "./reportText.js";

const arrow = (n) => (n?.value > 0 ? "▲ " : n?.value < 0 ? "▼ " : "");

function Card({ icon, label, value, note }) {
  const Glyph = icon;
  return (
    <div className="rm-card">
      <span className="r-circle"><Glyph size={18} aria-hidden="true" /></span>
      <div><span>{label}</span><strong>{value?.display ?? "—"} <small>{value?.value == null ? "" : value.display_unit}</small></strong>{note && <em>{note}</em>}</div>
    </div>
  );
}

// 시안 ⑤ 월간 · 본부별 실적: 당월·전월·연누계, 본부별 표·막대, 비교 기준, 확인사항, 결재 요청(인쇄용), 자료 출처.
// 값은 본문 JSON 의 display 를 그대로 쓴다(다시 계산하지 않음). 확인사항 줄은 부록·근거 탭으로 보낸다.
export default function MonthlyHq({ body, onAppendix }) {
  const gen = body.kpis.find((k) => k.key === "generation");
  const ytd = body.kpis.find((k) => k.key === "ytd_generation");
  const pm = gen.compare.find((c) => c.to === "prev_month" && c.basis === "total");
  const C = Object.fromEntries(body.comparisons.map((c) => [c.key, c]));
  const hq = body.hq_table;
  const c = body.checks;
  const lv = c.alerts.by_level;
  const reqSub = [c.missing_rows.facility_days && `행 누락 ${c.missing_rows.facility_days}설비·일`, c.zero_records.facility_days && `0 기록 ${c.zero_records.facility_days}설비·일`].filter(Boolean).join(" · ");
  const infoSub = [...new Set(c.alerts.items.filter((a) => a.level === "정보").map(shortType))].join(" · ");
  const n = body.facilities.count;
  const commonN = C.prev_month?.common_facility_ids?.length;

  return (
    <>
      <div className="rm-cards">
        <Card icon={ChartColumn} label="당월" value={gen.value} />
        <Card icon={ChartColumn} label="전월" value={pm?.value} note={pm?.facility_basis === "common" ? `공통 설비 ${commonN}기 기준` : null} />
        <Card icon={Database} label="연누계" value={ytd.value} />
      </div>

      <div className="rw-grid rm-grid--hq">
        <section className="rw-box">
          <h3 className="rw-title">본부별 발전 실적</h3>
          <div className="rw-tablewrap">
            <table className="rw-table rm-hqtable">
              <thead><tr><th>본부</th><th>당월 MWh</th><th>전월 MWh</th><th>전월 대비</th><th>연누계 MWh</th></tr></thead>
              <tbody>
                {hq.map((r) => (
                  <tr key={r.hq}>
                    <td><b>{r.hq}</b></td>
                    <td className="n">{r.generation.display}</td>
                    <td className={`n${r.prev_generation.value == null ? " rw-na" : ""}`}>{r.prev_generation.display}</td>
                    <td className={`n${r.change.value == null ? " rw-na" : ""}`}><b>{arrow(r.change)}{r.change.display}{r.change.value == null ? "" : r.change.display_unit}</b></td>
                    <td className={`n${r.ytd_generation.value == null ? " rw-na" : ""}`}>{r.ytd_generation.display}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {hq.filter((r) => r.compare_facility_ids).map((r) => <p key={r.hq} className="rw-muted">{r.hq} 전월 대비는 {r.compare_facility_ids.join("·")} 기준입니다.</p>)}
          <p className="rw-muted">표시값 반올림으로 합계와 다를 수 있습니다.</p>
        </section>
        <section className="rw-box">
          <div className="rw-boxhead">
            <h3 className="rw-title">본부별 월간 발전량 비교</h3>
            <p className="rw-legend"><span><i className="rw-dot rw-dot--cur" />당월</span><span><i className="rw-dot rw-dot--soft" />전월</span></p>
          </div>
          <HBars unit="MWh" ariaLabel="본부별 당월·전월 발전량 가로 막대 그래프" rows={hq.map((r) => ({ label: r.hq, cur: r.generation, prev: r.prev_generation }))} />
        </section>
      </div>

      <div className="rw-grid rm-grid--hq rm-grid--gap">
        <section className="rw-box">
          <h3 className="rw-title">비교 기준 및 참고 사항</h3>
          <div className="rm-basis">
            <Info size={18} aria-hidden="true" className="rw-accent" />
            <ul>
              <li>{commonN ? `전월 비교는 공통 설비 ${commonN}기 관측 합계 기준입니다.` : `비교는 동일 ${n}기 관측 합계 기준입니다.`}</li>
              <li>당월 {body.period.days}일·전월 {C.prev_month?.days ?? "—"}일(달력 일수)입니다.</li>
              {c.missing_rows.items.slice(0, 2).map((x) => <li key={`${x.facility_id}${x.date}`}>{x.date.slice(0, 4)}년 {md(x.date).replace(".", "월 ")}일 {x.facility_id} 발전량 행 누락이 있습니다.</li>)}
              {c.missing_rows.items.length > 2 && <li>행 누락 외 {c.missing_rows.items.length - 2}건이 있습니다.</li>}
              <li>누락 데이터에 대한 보간은 수행하지 않았습니다.</li>
            </ul>
          </div>
        </section>
        <section className="rw-box">
          <h3 className="rw-title">확인사항</h3>
          <div className="rm-checks">
            <button type="button" onClick={onAppendix}>
              <TriangleAlert size={18} aria-hidden="true" className="rw-warn" /><b>확인 요청</b>
              <span><strong>{lv["확인 요청"]}건</strong><small>{reqSub || "없음"}</small></span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
            <button type="button" onClick={onAppendix}>
              <Info size={18} aria-hidden="true" className="rw-accent" /><b>정보 알림</b>
              <span><strong>{lv["정보"]}건</strong><small>{infoSub || "없음"}</small></span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </div>
          <p className="rw-muted">{c.note}</p>
        </section>
      </div>

      <div className="rw-grid rm-grid--foot rm-grid--gap">
        <section className="rw-box rm-review">
          <span className="rw-mini__icon"><FileText size={16} aria-hidden="true" /></span>
          <b>결재 요청</b>
          <div className="rm-review__blank" aria-label="인쇄용 검토란(입력 불가)">인쇄용 검토란</div>
          <p className="rw-muted"><UserRound size={16} aria-hidden="true" className="rw-accent" /> 담당자 검토 전<br />{body.review_box.title.replace(/^.*?\(/, "(")}</p>
        </section>
        <section className="rw-box rm-notice">
          <span className="rw-mini__icon"><Database size={16} aria-hidden="true" /></span>
          <div>
            <b>자료 출처 및 산출 근거</b>
            <ul>
              <li>원천: 제공 데이터 01(한국중부발전 공개 데이터 기반)</li>
              <li>계산: 일별 발전량 합계(제공 데이터 계산 관례)</li>
              <li className="rw-muted">{body.sources.attribution}</li>
            </ul>
          </div>
        </section>
      </div>
    </>
  );
}
