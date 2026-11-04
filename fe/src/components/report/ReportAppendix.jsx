import { Calculator, CircleCheck, FileJson, FileText, Search, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { CapacityChip, CapacityNote } from "./CapacityChange.jsx";
import Excluded from "./Excluded.jsx";
import { md } from "./reportText.js";

// 근거 자료 목록 한 줄: 제공 파일(01~04) + 이 보고서 본문(JSON). 파일 원본은 앱에서 열지 않고, 해시로 식별한다.
function sourceRows(body) {
  const hashes = body.basis.calc_files ?? {};
  const files = body.sources.files.map((f) => ({
    key: f.file,
    name: `제공 ${f.file.slice(0, 2)} · ${f.use}`,
    desc: f.file,
    type: "CSV",
    note: hashes[f.file] ? `SHA-256 ${hashes[f.file].slice(0, 12)}…` : "—",
  }));
  return [...files, { key: "json", name: "이 보고서 본문(JSON)", desc: `계약 v${body.schema_version} · 계산·검증에 쓴 값`, type: "JSON", note: "계산·검증 근거" }];
}

// 시안 ⑥ 월간 · 부록·근거(주간 "근거" 탭도 같은 구성, 설비별 표는 ③에 있어 뺀다).
// 기록 현황 · 설비별 월간 실적 · 추정 정산 산식과 한계 · 근거 자료 목록. 값은 본문 JSON 그대로(다시 계산하지 않음).
const NOTES_SHOWN = 3; // 한계·유의사항은 처음 몇 개만 보이고 나머지는 펼쳐 본다(화면이 길어지지 않게)

export default function ReportAppendix({ body }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [showJson, setShowJson] = useState(false);
  const [allNotes, setAllNotes] = useState(false);
  const monthly = body.kind === "monthly";
  const c = body.checks;
  const est = body.limits.caveats.find((x) => x.code === "ESTIMATED_SETTLEMENT");
  const rows = sourceRows(body).filter((r) => !query || `${r.name} ${r.desc}`.includes(query));
  const notes = [
    ...body.limits.caveats.filter((x) => x.code !== "ESTIMATED_SETTLEMENT").map((x) => x.text),
    ...body.limits.fixed,
    c.low_efficiency.label,
    ...(body.limits.partial_weather_days.length > 0 ? [`부분 관측일(${body.limits.partial_weather_days.join(", ")})의 기상은 결측으로 표시했습니다.`] : []),
    ...body.footnotes,
  ];

  const sourcesBox = (
    <section className="rw-box">
      <div className="rw-boxhead">
        <div>
          <h3 className="rw-title">근거 자료 목록 <small>{rows.length}건</small></h3>
          <p className="rw-muted">{monthly ? "월간" : "주간"} 운영보고서의 데이터 출처 및 산정 근거 자료입니다.</p>
        </div>
        <form className="r-search" role="search" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
          <label className="w-searchbox"><Search size={16} aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="자료명 또는 설명으로 검색하세요." aria-label="근거 자료 검색" />
          </label>
          <button type="submit" className="h-btn h-btn--plain">검색</button>
        </form>
      </div>
      <div className="rw-tablewrap">
        <table className="rw-table rm-srctable">
          <thead><tr><th>No.</th><th>자료명</th><th>설명</th><th>자료 유형</th><th>비고</th><th>보기</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.key}>
                <td className="c">{i + 1}</td>
                <td><b>{r.name}</b></td>
                <td>{r.desc}</td>
                <td className="c"><span className={`rw-chip${r.type === "JSON" ? " rw-chip--json" : " rw-chip--table"}`}>{r.type === "JSON" ? <FileJson size={13} aria-hidden="true" /> : null}{r.type}</span></td>
                <td>{r.note}</td>
                <td className="c">
                  {r.type === "JSON"
                    ? <button type="button" className="h-btn h-btn--plain r-open" aria-expanded={showJson} onClick={() => setShowJson(!showJson)}><FileText size={16} aria-hidden="true" />{showJson ? "닫기" : "열기"}</button>
                    : <span className="rw-na" title="제공 파일 원본은 앱에서 열지 않아요(해시로 식별)">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {showJson && <pre className="w-json" aria-label="보고서 본문 JSON">{JSON.stringify(body, null, 2)}</pre>}
      <p className="rw-muted">{body.sources.attribution}</p>
    </section>
  );

  return (
    <>
      <div className="rw-grid rm-grid">
        <div className="rw-col">
          <section className="rw-box">
            <h3 className="rw-title">발전량 기록 현황</h3>
            <p className="rw-muted">대상 설비의 {monthly ? "월간" : "주간"} 발전량 기록 현황입니다. 행이 없는 날은 보간하지 않으며 0 기록과 구분합니다.</p>
            <div className="rw-tiles rw-tiles--3">
              {c.records
                ? <div className="rw-tile"><FileText size={16} aria-hidden="true" className="rw-accent" /><span>발전량 기록</span><strong className="rw-accent">{c.records.recorded} / {c.records.expected} <small>설비·일</small></strong></div>
                : <div className="rw-tile"><FileText size={16} aria-hidden="true" className="rw-accent" /><span>대상 설비</span><strong>{body.facilities.count} <small>기</small></strong></div>}
              <div className="rw-tile"><CircleCheck size={16} aria-hidden="true" className="rw-accent" /><span>0 기록</span><strong>{c.zero_records.facility_days} <small>설비·일</small></strong></div>
              <div className="rw-tile"><TriangleAlert size={16} aria-hidden="true" className="rw-warn" /><span>행 누락</span><strong>{c.missing_rows.facility_days} <small>설비·일</small></strong></div>
            </div>
            {c.missing_rows.items.length > 0 && <p className="rw-muted">행 누락: {c.missing_rows.items.map((x) => `${md(x.date)} ${x.facility_id}`).join(", ")}</p>}
          </section>

          {monthly && (body.sections.included.includes("facility") ? (
            <section className="rw-box">
              <h3 className="rw-title">설비별 월간 발전 실적</h3>
              <p className="rw-muted">대상 월의 설비별 발전량, 기록 용량, 평균 이용률입니다.</p>
              <div className="rw-tablewrap">
                <table className="rw-table">
                  <thead>
                    <tr><th>설비</th><th>기록 용량 (kW)</th><th>기록일</th><th>발전량 (MWh)</th><th>평균 이용률 (%)<small>설비-일 단순평균</small></th><th>기록일수</th></tr>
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
              <p className="rw-muted">용량은 보고서 종료일 이하 마지막 기록값입니다. 첫 기록일 이전 날짜는 기록일수에 넣지 않습니다. 표시값 반올림으로 합계와 다를 수 있습니다.</p>
            </section>
          ) : <Excluded name="설비별실적" />)}
          {!monthly && sourcesBox}
        </div>

        <section className="rw-box">
          <h3 className="rw-title">추정 정산 산식 및 유의사항</h3>
          <div className="rw-box rm-notice">
            <span className="rw-mini__icon"><Calculator size={16} aria-hidden="true" /></span>
            <div>
              <b>추정 정산 산식</b>
              <ul>
                {est && <li>{est.text}</li>}
                {body.settlement_change?.footnote && <li>{body.settlement_change.footnote}</li>}
              </ul>
            </div>
          </div>
          <div className="rw-box rm-notice">
            <span className="rw-mini__icon"><FileText size={16} aria-hidden="true" /></span>
            <div>
              <b>주요 한계 및 유의사항</b>
              <ul id="rm-notes">{(allNotes ? notes : notes.slice(0, NOTES_SHOWN)).map((t) => <li key={t}>{t}</li>)}</ul>
              {notes.length > NOTES_SHOWN && (
                <button type="button" className="h-link rm-more" aria-expanded={allNotes} aria-controls="rm-notes" onClick={() => setAllNotes(!allNotes)}>
                  {allNotes ? "접기" : `나머지 ${notes.length - NOTES_SHOWN}개 더 보기`}
                </button>
              )}
            </div>
          </div>
        </section>
      </div>

      {monthly && sourcesBox}
    </>
  );
}
