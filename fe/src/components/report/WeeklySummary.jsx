import { Info, TriangleAlert } from "lucide-react";

import BarCompare from "./BarCompare.jsx";
import Excluded from "./Excluded.jsx";
import { alertDate, md, shortType } from "./reportText.js";

const WEATHER_CODES = ["NO_IRRADIANCE_BEFORE_2024_03", "NO_WEATHER_2026"];

// 확인 필요 사항(확인 요청 알림). "기록 설비·일"은 계약 checks.records(주 합계)를 그대로 쓴다(시안 ②).
// 그 칸이 없는 옛 본문이면 그날 일별 행의 값을 보인다(화면에서 더하지 않는다).
function CheckNeeded({ body, onMore }) {
  const req = body.checks.alerts.items.filter((a) => a.level === "확인 요청");
  const byDate = Object.fromEntries((body.daily ?? []).map((r) => [r.date, r]));
  const shown = req.slice(0, 3);
  const rec = body.checks.records;
  return (
    <section className="rw-box">
      <h3 className="rw-title"><TriangleAlert size={20} aria-hidden="true" className="rw-warn" />확인 필요 사항</h3>
      {req.length === 0 && <p className="rw-muted">확인 요청 알림은 없습니다.</p>}
      {shown.map((a) => {
        const day = a.start === a.end ? byDate[a.start] : null;
        return (
          <div key={a.alert_id} className="rw-alert">
            <p className="rw-alert__head"><b>{a.facility_id}</b><span>{alertDate(a, byDate)}</span><em>{shortType(a)}</em></p>
            <dl className="rw-kv">
              {rec
                ? <><dt>기록 설비·일</dt><dd><b>{rec.recorded} / {rec.expected}</b> 설비·일</dd></>
                : day && <><dt>기록 설비 ({md(a.start)})</dt><dd><b>{day.facilities_recorded} / {day.facilities_expected}</b> 설비</dd></>}
              {!day && <><dt>기간 안 일수</dt><dd><b>{a.days_in_period}</b>일 (전체 {a.days_total}일)</dd></>}
              <dt>원인</dt><dd>미확인</dd>
            </dl>
          </div>
        );
      })}
      {req.length > shown.length && <button type="button" className="h-link" onClick={onMore}>외 {req.length - shown.length}건 · 확인사항에서 보기</button>}
      {req.length > 0 && <p className="rw-muted">제공 자료는 변경하지 않으며 {req.every((a) => a.type === "MISSING_ROW") ? "누락 " : ""}원인은 확인되지 않았습니다.</p>}
    </section>
  );
}

// 시안 ② 주간 · 요약·실적: 일별 발전량 비교 · 일별 상세 실적 · 확인 필요 사항 · 단위 불일치 구간 안내.
// 칸 안 값은 본문 JSON 의 display 를 그대로 쓴다(다시 계산하지 않음).
export default function WeeklySummary({ body, onMore }) {
  const daily = body.daily ?? [];
  const showDaily = body.sections.included.includes("daily");
  const prev = body.comparisons.find((c) => c.key === "prev_week");
  const unitFix = body.limits.caveats.some((c) => c.code === "UNIT_CORRECTED_2025H1");
  const weatherNotes = body.limits.caveats.filter((c) => WEATHER_CODES.includes(c.code));
  const partial = body.limits.partial_weather_days ?? [];
  const range = (s, e) => `${s.replaceAll("-", ".")} - ${e.slice(5).replace("-", ".")}`;

  return (
    <div className="rw-grid">
      <div className="rw-col">
        {showDaily ? (
          <>
            <section className="rw-box">
              <div className="rw-boxhead">
                <div><h3 className="rw-title">일별 발전량 비교</h3><p className="rw-unit">단위: MWh</p></div>
                <p className="rw-legend">
                  <span><i className="rw-dot rw-dot--cur" />금주 ({range(body.period.start, body.period.end)})</span>
                  {prev?.start && <span><i className="rw-dot rw-dot--prev" />전주 ({range(prev.start, prev.end)}){prev.available ? "" : " · 비교 불가"}</span>}
                </p>
              </div>
              <BarCompare ariaLabel="일별 발전량 비교 막대 그래프" rows={daily.map((r) => ({ label: `${md(r.date)} (${r.weekday})`, cur: r.generation, prev: r.prev_same_weekday }))} />
            </section>
            <section className="rw-box">
              <h3 className="rw-title">일별 상세 실적</h3>
              <div className="rw-tablewrap">
                <table className="rw-table">
                  <thead>
                    <tr><th>날짜</th><th>발전량 (MWh)</th><th>전주 발전량 (MWh)</th><th>기록 설비 (설비·일)</th><th>일사 (MJ/㎡)</th><th>강수 (mm)</th></tr>
                  </thead>
                  <tbody>
                    {daily.map((r) => (
                      <tr key={r.date} className={r.flags.includes("missing_row") || r.flags.includes("zero_record") ? "is-warn" : ""}>
                        <td>{r.date} ({r.weekday})</td>
                        <td className="n">{r.generation.display}</td>
                        <td className={`n${r.prev_same_weekday.value == null ? " rw-na" : ""}`}>{r.prev_same_weekday.display}</td>
                        <td className="n">{r.facilities_recorded} / {r.facilities_expected}</td>
                        <td className={`n${r.irradiance.status === "ok" ? "" : " rw-na"}`}>{r.irradiance.display}</td>
                        <td className={`n${r.precipitation.status === "ok" ? "" : " rw-na"}`}>{r.precipitation.display}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="rw-info"><Info size={16} aria-hidden="true" />기상 데이터는 보령 ASOS를 기준으로 하며, 현장값이 아닙니다.</p>
              {weatherNotes.map((c) => <p key={c.code} className="rw-muted">{c.text}</p>)}
              {partial.length > 0 && <p className="rw-muted">부분 관측일({partial.join(", ")})의 기상은 결측으로 표시했습니다.</p>}
            </section>
          </>
        ) : <Excluded name="일별실적" />}
      </div>

      <div className="rw-col">
        <CheckNeeded body={body} onMore={onMore} />
        {unitFix && (
          <section className="rw-box">
            <h3 className="rw-title"><Info size={20} aria-hidden="true" className="rw-accent" />2025년 상반기 단위 불일치 구간</h3>
            <p className="rw-text">2025년 상반기 발전량 단위 불일치 구간의 보정값을 사용합니다.<br />제공 01의 보정된 발전량을 그대로 사용하며 추가 보정하지 않습니다.</p>
          </section>
        )}
      </div>
    </div>
  );
}
