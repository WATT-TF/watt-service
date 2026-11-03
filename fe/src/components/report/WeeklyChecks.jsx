import { ChevronLeft, ChevronRight, CircleCheck, CircleMinus, FileSearch, FileText, Info, Send, TriangleAlert, Wrench } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { CapacityChip, CapacityNote } from "./CapacityChange.jsx";
import Excluded from "./Excluded.jsx";
import { alertDate, factText, md } from "./reportText.js";

// 확인사항 상세(시안 ③ 오른쪽): 확인 요청 알림을 한 건씩 넘겨 본다. 질문은 알림 참고(Q1 references type alarm)로 보낸다.
function AlertDetail({ items, byDate }) {
  const navigate = useNavigate();
  const [i, setI] = useState(0);
  const a = items[Math.min(i, items.length - 1)];
  const title = a ? `${a.facility_id} · ${alertDate(a, byDate)} ${a.type_label}` : "";
  return (
    <section className="rw-box">
      <div className="rw-boxhead">
        <h3 className="rw-title">확인사항 상세</h3>
        {items.length > 0 && (
          <span className="rw-pager">
            <button type="button" className="h-iconbtn" aria-label="이전 확인사항" disabled={i <= 0} onClick={() => setI(i - 1)}><ChevronLeft size={16} /></button>
            {Math.min(i, items.length - 1) + 1} / {items.length}
            <button type="button" className="h-iconbtn" aria-label="다음 확인사항" disabled={i >= items.length - 1} onClick={() => setI(i + 1)}><ChevronRight size={16} /></button>
          </span>
        )}
      </div>
      {!a && <p className="rw-muted">확인 요청 알림이 없습니다.</p>}
      {a && (
        <div className="rw-detail">
          <div className="rw-detail__head">
            <TriangleAlert size={18} aria-hidden="true" className="rw-warn" />
            <b>{a.facility_id} · {md(a.start)}{a.start === a.end ? "" : ` ~ ${md(a.end)}`} {a.type_label}</b>
            <span className="rw-chip rw-chip--warn">{a.level}</span>
          </div>
          <dl className="rw-kv rw-kv--box">
            <dt>사실 확인</dt><dd>{factText(a)}</dd>
            {a.start !== a.end && <><dt>기간 안 일수</dt><dd>{a.days_in_period}일 (전체 {a.days_total}일)</dd></>}
            <dt>보간 적용 여부</dt><dd>보간 없음</dd>
            <dt>원인</dt><dd>미확인</dd>
          </dl>
          <div className="rw-actions">
            <button type="button" className="h-btn h-btn--outline" disabled title="알림 화면(P3-F02)이 생기면 연결돼요"><FileSearch size={16} aria-hidden="true" />알림 상세</button>
            <button type="button" className="h-btn h-btn--primary" onClick={() => navigate("/", { state: { reference: { type: "alarm", id: a.alert_id, title } } })}>
              <Send size={16} aria-hidden="true" />이 알림으로 질문하기
            </button>
          </div>
          <p className="rw-info"><Info size={16} aria-hidden="true" />질문에 대한 답변은 전체 제공 데이터 기준으로 확인됩니다.</p>
        </div>
      )}
    </section>
  );
}

function Tile({ icon, tone, label, value, unit }) {
  const Glyph = icon;
  return (
    <div className="rw-tile">
      <Glyph size={16} aria-hidden="true" className={tone} />
      <span>{label}</span>
      <strong>{value} <small>{unit}</small></strong>
    </div>
  );
}

// 시안 ③ 주간 · 확인사항: 4칸 요약 · 설비별 실적 · 확인사항 상세 · 효율 저하일 · 고장·정비 기록 · 발전량 낮은 일자 · SMP.
// 칸 안 값은 본문 JSON 그대로(다시 계산하지 않음). 막대 길이만 그 주 일별 발전량 최댓값에 맞춘다.
export default function WeeklyChecks({ body }) {
  const c = body.checks;
  const lv = c.alerts.by_level;
  const byDate = Object.fromEntries((body.daily ?? []).map((r) => [r.date, r]));
  const req = c.alerts.items.filter((x) => x.level === "확인 요청");
  const maxDay = Math.max(0, ...(body.daily ?? []).map((r) => r.generation.value ?? 0));
  const le = c.low_efficiency;
  // 미적용 사유는 label에만 있다("이름: 미적용 · 사유" / "이름: 적용 · 판정 N설비·일"). be PDF처럼 이름 뒤만 보인다.
  const leText = le.label.split(": ").slice(1).join(": ") || le.label;
  const smpPrev = body.smp.compare.find((x) => x.to === "prev_week")?.value;

  return (
    <>
      <div className="rw-grid rw-grid--checks">
        <section className="rw-box">
          <div className="rw-tiles">
            <Tile icon={TriangleAlert} tone="rw-warn" label="확인 요청" value={lv["확인 요청"]} unit="건" />
            <Tile icon={Info} tone="rw-accent" label="정보 알림" value={lv["정보"]} unit="건" />
            <Tile icon={FileText} tone="rw-accent" label="행 누락" value={c.missing_rows.facility_days} unit="설비·일" />
            <Tile icon={CircleCheck} tone="rw-accent" label="0 기록" value={c.zero_records.facility_days} unit="설비·일" />
          </div>
          <p className="rw-muted">※ {c.note}</p>
          <h3 className="rw-title">설비별 실적</h3>
          {body.sections.included.includes("facility") ? (
            <>
              <div className="rw-tablewrap">
                <table className="rw-table">
                  <thead>
                    <tr><th>설비</th><th>기록용량 (kW)</th><th>기록일</th><th>발전량 (MWh)</th><th>평균 이용률 (%)<small>설비-일 단순평균</small></th><th>기록일수</th></tr>
                  </thead>
                  <tbody>
                    {body.facility_table.map((r) => (
                      <tr key={r.facility_id}>
                        <td title={r.name}>{r.facility_id}</td>
                        <td className="n">{r.capacity.display}<CapacityChip changes={c.capacity_changes.items} facilityId={r.facility_id} /></td>
                        <td className="n">{md(r.capacity_record_date)}</td>
                        <td className="n">{r.generation.display}</td>
                        <td className={`n${r.capacity_factor.value == null ? " rw-na" : ""}`}>{r.capacity_factor.display}</td>
                        <td className="n">{r.days_recorded} / {r.days_expected}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <CapacityNote changes={c.capacity_changes.items} />
            </>
          ) : <Excluded name="설비별실적" />}
        </section>

        <div className="rw-col">
          <AlertDetail items={req} byDate={byDate} />
          <section className="rw-box rw-mini">
            <span className="rw-mini__icon"><FileSearch size={16} aria-hidden="true" /></span>
            <div>
              <div className="rw-mini__head">
                <b>효율 저하일 탐지(원인 미확인)</b>
                {le.status === "not_applied"
                  ? <span className="rw-chip"><CircleMinus size={14} aria-hidden="true" />미적용</span>
                  : <span className={`rw-chip${le.facility_days ? " rw-chip--warn" : ""}`}>{le.facility_days} 설비·일</span>}
              </div>
              <p className="rw-muted">{le.status === "not_applied" ? leText : `${leText} · 원인은 제공 데이터로 확인할 수 없습니다.`}</p>
            </div>
          </section>
          <section className="rw-box rw-mini">
            <span className="rw-mini__icon"><Wrench size={16} aria-hidden="true" /></span>
            <div>
              <div className="rw-mini__head"><b>고장·정비자료</b></div>
              <p className="rw-muted">설비 고장 이력·정비 기록은 제공 데이터에 없습니다.</p>
            </div>
          </section>
        </div>
      </div>

      <div className="rw-grid rw-grid--half">
        <section className="rw-box">
          <h3 className="rw-title">발전량이 낮은 일자 <small>(전체 설비 합계, 하위 3일)</small></h3>
          <ul className="rw-lows">
            {c.low_days.map((d) => (
              <li key={d.date}>
                <span>{md(d.date)} ({byDate[d.date]?.weekday ?? ""})</span>
                <span className="rw-lows__track"><i style={{ width: `${maxDay > 0 ? Math.max(2, (100 * (d.generation.value ?? 0)) / maxDay) : 0}%` }} /></span>
                <b>{d.generation.display} <small>{d.generation.display_unit}</small></b>
              </li>
            ))}
          </ul>
          <p className="rw-muted">※ 발전량이 낮은 일자 순위이며, 이상 판정이 아님을 알려드립니다.</p>
        </section>
        <section className="rw-box">
          <div className="rw-boxhead">
            <h3 className="rw-title">SMP 현황 <small>({body.smp.label})</small></h3>
            <span className="rw-unit">단위: 원/kWh</span>
          </div>
          <div className="rw-smp">
            <div><span>이번 주</span><strong>{body.smp.current.display} <small>원/kWh</small></strong></div>
            <div><span>전주</span><strong className={smpPrev?.value == null ? "rw-na" : ""}>{smpPrev?.display ?? "—"} {smpPrev?.value != null && <small>원/kWh</small>}</strong></div>
          </div>
          <p className="rw-info"><Info size={16} aria-hidden="true" />정보 알림은 확인이 필요한 건수가 아닙니다.</p>
        </section>
      </div>
    </>
  );
}
