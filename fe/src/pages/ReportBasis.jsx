import { ChevronRight, Info, Monitor } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { IS_MOCK, getDocument, getReportEvents } from "../api/queries.js";
import BasisVerify from "../components/report/BasisVerify.jsx";
import { periodShort } from "../components/report/reportText.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { setPcView, useIsMobile } from "../lib/mobile.js";
import { exportRuns } from "../lib/reportRun.js";

const TABS = ["자료 출처", "계산내역", "검증결과", "출력이력"];
const BASIS = { total: "총량", daily_mean: "일평균" };

// 해시·고유 키 같은 긴 원문은 앞 12자만 보이고 전체는 펼쳐 본다(값은 본문 그대로).
function Hash({ value }) {
  if (!value) return "—";
  if (value.length <= 16) return <span className="w-code">{value}</span>;
  return <details className="w-more"><summary className="w-code">{value.slice(0, 12)}…</summary><span>{value}</span></details>;
}

function Sources({ body }) {
  const b = body.basis;
  const a = b.alerts;
  return (
    <div className="rw-grid rm-grid">
      <section className="rw-box">
        <h3 className="rw-title">제공 파일</h3>
        <div className="rw-tablewrap">
          <table className="rw-table">
            <thead><tr><th>파일</th><th>쓰임</th><th>SHA-256</th></tr></thead>
            <tbody>
              {body.sources.files.map((f) => (
                <tr key={f.file}><td>{f.file}</td><td>{f.use}</td><td className="rb-hash"><Hash value={b.calc_files[f.file]} /></td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="rw-muted">{body.sources.attribution}</p>
      </section>
      <section className="rw-box">
        <h3 className="rw-title">자료 기준과 판</h3>
        <dl className="rw-kv rw-kv--box">
          <dt>자료 모드</dt><dd>{b.mode === "replay" ? "리플레이" : "일반"}</dd>
          <dt>자료 기준</dt><dd>~{b.data_until}</dd>
          <dt>본문 생성</dt><dd>{formatDateTime(b.generated_at)}</dd>
          <dt>알림 근거</dt><dd className="rb-lines">{a.source === "replay" ? <span>리플레이 세대 {a.replay_generation ?? "—"}</span> : <span className="rb-inline">적재 <Hash value={a.load_id} /></span>}<span>규칙 {a.rule_version}</span></dd>
          <dt>외부 데이터</dt><dd>{a.external_data ? "사용" : "사용 안 함"}</dd>
          <dt>판</dt><dd className="rb-lines"><span>계산 {b.versions.calc}</span><span>알림 규칙 {b.versions.alert_rule}</span><span>본문 {b.versions.body_schema}</span><span>템플릿 {b.versions.template}</span></dd>
          <dt>고유 키</dt><dd className="rb-hash"><Hash value={b.report_key} /></dd>
        </dl>
      </section>
    </div>
  );
}

function Calc({ body }) {
  const label = Object.fromEntries(body.comparisons.map((c) => [c.key, c.label]));
  return (
    <>
      <section className="rw-box">
        <h3 className="rw-title">대상 설비와 비교 기간</h3>
        <p className="rw-muted">대상 설비 {body.facilities.label}: {body.facilities.ids.join(", ")} — 보고서 종료일까지 첫 기록이 확인된 설비(가동 설비 수가 아님)</p>
        <div className="rw-tablewrap">
          <table className="rw-table">
            <thead><tr><th>비교</th><th>기간</th><th>일수</th><th>비교 여부</th><th>공통 설비</th><th>사유</th></tr></thead>
            <tbody>
              {body.comparisons.map((c) => (
                <tr key={c.key}>
                  <td>{c.label}</td>
                  <td className="c">{c.start && c.end ? `${c.start} ~ ${c.end}` : "—"}</td>
                  <td className="n">{c.days ?? "—"}</td>
                  <td className={`c${c.available ? "" : " rw-na"}`}>{c.available ? "비교함" : "비교 불가"}</td>
                  <td>{c.common_facility_ids ? c.common_facility_ids.join("·") : "같음"}</td>
                  <td className="rw-na">{c.reason ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="rw-box">
        <h3 className="rw-title">지표 계산 내역</h3>
        <div className="rw-tablewrap">
          <table className="rw-table rb-table">
            <thead><tr><th>지표</th><th>값</th><th>비교</th><th>이번 값</th><th>비교 값</th><th>증감</th></tr></thead>
            <tbody>
              {body.kpis.flatMap((k) => {
                const cmps = k.compare.length ? k.compare : [null];
                return cmps.map((c, i) => (
                  <tr key={`${k.key}-${i}`}>
                    {i === 0 && <td rowSpan={cmps.length}><b>{k.label}</b>{k.label_note && <small>{k.label_note}</small>}</td>}
                    {i === 0 && <td rowSpan={cmps.length} className="n">{k.value.display} {k.value.value == null ? "" : k.value.display_unit}</td>}
                    {c ? (
                      <>
                        <td>{label[c.to] ?? c.to} · {BASIS[c.basis] ?? c.basis}{c.facility_basis === "common" ? " · 공통 설비" : ""}</td>
                        <td className="n">{c.current.display}</td>
                        <td className={`n${c.value.value == null ? " rw-na" : ""}`}>{c.value.display}</td>
                        <td className={`n${c.change.value == null ? " rw-na" : ""}`}>{c.change.display}{c.change.value == null ? "" : c.change.display_unit}</td>
                      </>
                    ) : <td colSpan={4} className="rw-na">{k.secondary ? `${k.secondary.label} ${k.secondary.value.display}${k.secondary.value.display_unit} 별도` : "비교 없음"}</td>}
                  </tr>
                ));
              })}
            </tbody>
          </table>
        </div>
        <p className="rw-muted">값은 data 계산 함수가 만든 본문 JSON 그대로이며 화면에서 다시 계산하지 않습니다. 증감 단위 %p 는 퍼센트포인트 차이입니다.</p>
      </section>
    </>
  );
}

function Exports({ events }) {
  if (events.error?.code === "not_implemented") return <p className="w-info"><Info size={16} aria-hidden="true" />출력 이력은 실행 기록 API(be)가 생기면 보여요.</p>;
  if (events.status === "loading") return <p className="w-loading">불러오는 중이에요.</p>;
  if (events.status === "error") return <p className="w-loading" role="alert">출력 이력을 불러오지 못했어요.</p>;
  // 출력 완료와 출력 실패를 함께 보인다(실패를 숨기지 않음). 자동 생성은 출력이 아니라 여기 들지 않는다.
  const rows = exportRuns(events.data ?? []);
  return (
    <section className="rw-box">
      <h3 className="rw-title">출력 이력 <small>{rows.length}건</small></h3>
      {rows.length === 0 ? <p className="rw-muted">출력 기록이 없습니다.</p> : (
        <table className="rw-table">
          <thead><tr><th>출력 일시</th><th>형식</th><th>결과</th></tr></thead>
          <tbody>{rows.map((e) => (
            <tr key={`${e.attempt_id}-${e.event}`}>
              <td className="c">{formatDateTime(e.occurred_at)}</td>
              <td className="c">{e.detail?.format?.toUpperCase() ?? "—"}</td>
              <td className="c">{e.event === "exported" ? "출력 완료" : `실패 · ${e.error_code ?? "—"}`}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </section>
  );
}

// 시안 ⑦ 보고서 계산·검증 근거(/reports/:docId/basis). 탭: 자료 출처 · 계산내역 · 검증결과 · 출력이력.
// 본문 JSON(verification·basis·sources·kpis·comparisons)과 실행 기록 API(events)만 보여 준다. 숫자는 만들지 않는다.
export default function ReportBasis() {
  const { docId } = useParams();
  const doc = useLoad(() => getDocument(docId), docId);
  const events = useLoad(() => getReportEvents(docId), docId);
  const [tab, setTab] = useState(2);
  const d = doc.data;
  const body = d?.body;
  const v1 = typeof body?.schema_version === "string" && body.schema_version.startsWith("1.");
  const kind = d?.report_kind === "monthly" ? "monthly" : "weekly";
  const mobile = useIsMobile();

  return (
    <div className="w-page r-page">
      {doc.status === "loading" && <p className="w-loading" role="status">불러오는 중이에요.</p>}
      {doc.status === "error" && <p className="w-loading" role="alert">{doc.error?.status === 404 ? "보고서를 찾을 수 없어요." : "보고서를 불러오지 못했어요."}</p>}
      {d && (
        <header className="r-head">
          <div>
            <p className="rb-crumb">
              <Link to="/reports">운영보고서</Link><ChevronRight size={16} aria-hidden="true" />
              <Link to={`/reports/${encodeURIComponent(d.id)}`}>{v1 ? periodShort(kind, body.period) : d.title}</Link><ChevronRight size={16} aria-hidden="true" />
              <span>검증근거</span>
            </p>
            <h1>보고서 계산 · 검증 근거</h1>
            <p>{kind === "monthly" ? "월간" : "주간"} 운영보고서의 계산 과정과 검증 항목별 결과를 확인할 수 있습니다.</p>
          </div>
          <div className="r-head__basis">
            <span>자료 기준 ~{v1 ? body.basis.data_until : d.data_basis?.public_until ?? "—"} · {(v1 ? body.basis.mode : d.data_basis?.mode) === "replay" ? "리플레이" : "일반"}</span>
            {IS_MOCK && <span className="r-pill"><Info size={15} aria-hidden="true" />목업 값 · 서비스 실행 결과 아님</span>}
          </div>
        </header>
      )}
      {d && mobile && ( // 휴대폰 화면: 표가 많은 화면이라 PC 화면으로 보기를 먼저 권한다(보고서 보기와 같은 방식)
        <div className="m-rsum__pcnote m-pcbar">
          <Monitor size={18} aria-hidden="true" />
          <span>검증 항목 표는 PC 화면에서 읽기 쉬워요.</span>
          <button type="button" className="h-btn h-btn--primary" onClick={() => setPcView(true)}>PC 화면으로 보기</button>
        </div>
      )}
      {d && !v1 && <p className="w-info"><Info size={16} aria-hidden="true" />이전 보고서 형식이라 계산·검증 근거가 없어요.</p>}
      {d && v1 && (
        <section className="w-card rv-body">
          {events.error?.code === "not_implemented" && (
            <p className="rw-info rb-banner"><Info size={16} aria-hidden="true" />실행 기록 API(be)가 아직 없어 저장·출력 기록은 "be 연결 전"으로 둡니다. 검증 항목 결과는 본문에 저장된 값입니다.</p>
          )}
          <div className="rv-tabs" role="tablist" aria-label="계산·검증 근거">
            {TABS.map((t, i) => <button key={t} type="button" role="tab" aria-selected={tab === i} className={tab === i ? "is-on" : ""} onClick={() => setTab(i)}>{t}</button>)}
          </div>
          {tab === 0 && <Sources body={body} />}
          {tab === 1 && <Calc body={body} />}
          {tab === 2 && <BasisVerify doc={d} events={events} />}
          {tab === 3 && <Exports events={events} />}
        </section>
      )}
    </div>
  );
}
