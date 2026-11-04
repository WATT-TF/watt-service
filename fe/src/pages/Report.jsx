import { Bell, CalendarDays, ChartColumn, ChevronLeft, ClipboardCopy, Database, Eye, FileDown, FileText, Info, Monitor, Percent, Printer, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { HWPX_ERROR_TEXT, IS_MOCK, PDF_ERROR_TEXT, downloadHwpx, downloadPdf, getDocument, printPage } from "../api/queries.js";
import MonthlyHq from "../components/report/MonthlyHq.jsx";
import ReportAppendix from "../components/report/ReportAppendix.jsx";
import MonthlySummary from "../components/report/MonthlySummary.jsx";
import ReportBasis from "../components/report/ReportBasis.jsx";
import ReportBrief from "../components/report/ReportBrief.jsx";
import ReportPreview from "../components/report/ReportPreview.jsx";
import WeeklyChecks from "../components/report/WeeklyChecks.jsx";
import WeeklySummary from "../components/report/WeeklySummary.jsx";
import { briefText, periodShort } from "../components/report/reportText.js";
import Trend from "../components/report/Trend.jsx";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { setPcView, useIsMobile } from "../lib/mobile.js";
import { reportKind } from "../lib/reportPeriods.js";

const KPI_ICON = {
  generation: ChartColumn, daily_mean_generation: CalendarDays, ytd_generation: CalendarDays, capacity_factor: Percent,
  settlement: Database, smp_daytime_mean: ChartColumn, alerts: TriangleAlert, missing_rows: FileText,
};
// 보고서 왼쪽 목차(사이드바). 예전 탭 3개와 계산·검증 근거 화면(/reports/:docId/basis)의 탭 4개를 한 단계로 펼쳤다.
// 한 번에 한 칸만 보인다. 예전 근거 주소는 ?tab=basis 로 와서 검증결과 칸을 연다.
const BASIS_SECTIONS = [["verify", "검증결과"], ["sources", "자료 출처"], ["calc", "계산내역"], ["exports", "출력이력"]];
const SECTIONS = {
  weekly: [["보고서", [["summary", "요약 · 실적"], ["checks", "확인사항"], ["appendix", "근거"]]], ["계산 · 검증 근거", BASIS_SECTIONS]],
  monthly: [["보고서", [["summary", "요약 · 추이"], ["hq", "본부별 실적"], ["appendix", "부록 · 근거"]]], ["계산 · 검증 근거", BASIS_SECTIONS]],
};
const BASIS_KEYS = BASIS_SECTIONS.map(([k]) => k);
const DESC = {
  weekly: "발전소의 주간 발전 실적, 이용률, 추정 정산액 및 데이터 품질 현황을 한눈에 확인할 수 있습니다.",
  monthly: "월간 발전 실적과 추정 정산액(주간 SMP 기준 근사)을 한눈에 확인할 수 있습니다.", // v2.1 9-3 #2 확정 문구
};

// 카드 아래 줄. 증감은 ▲▼ + 부호, 증가 빨강·감소 파랑(Trend).
// 주간(시안 ②): 평균 이용률에만 "전주 18.31% ▼", 확인 요청은 "정보 6건 별도".
// 월간(시안 ④): 월간 발전량 "▲ +9.14% (전월 총량 대비)", 연 누계 "▲ +13.16% (전년 동일 누계 대비)".
function KpiSub({ kpi, comparisons, kind }) {
  if (kpi.secondary) return kind === "weekly" ? <em>{kpi.secondary.label} {kpi.secondary.value.display}{kpi.secondary.value.display_unit} 별도</em> : null;
  const c = kpi.compare?.find((x) => x.basis === "total");
  if (!c) return null;
  const label = comparisons.find((x) => x.key === c.to)?.label ?? c.to;
  const base = c.facility_basis === "common" ? " · 공통 설비" : "";
  if (kind === "weekly") {
    if (kpi.key !== "capacity_factor") return null;
    return <em>{label} {c.value.display}{c.value.value == null ? "" : c.value.display_unit} <Trend change={c.change} /></em>;
  }
  if (kpi.key !== "generation" && kpi.key !== "ytd_generation") return null;
  if (c.change.value == null) return <em>{label} 비교 불가</em>;
  return <em><Trend change={c.change}>{c.change.display}{c.change.display_unit}</Trend> ({label}{kpi.key === "generation" ? " 총량" : ""} 대비{base})</em>;
}

function KpiCard({ kpi, comparisons, kind }) {
  const Icon = KPI_ICON[kpi.key] ?? Bell;
  // 월간 확인 요청 칸은 시안 ④처럼 "확인 요청 / 정보 · 1건 / 6건"
  const both = kind === "monthly" && kpi.key === "alerts" && kpi.secondary;
  return (
    <div className={`rv-kpi${kpi.key === "alerts" ? " rv-kpi--warn" : ""}`}>
      <div className="rv-kpi__head">
        <span className="rv-kpi__icon"><Icon size={16} aria-hidden="true" /></span>
        <span><b>{both ? `${kpi.label} / ${kpi.secondary.label}` : kpi.label}</b>{kpi.label_note && <small>{kpi.label_note}</small>}</span>
      </div>
      {both
        ? <strong>{kpi.value.display}<small>건</small> / {kpi.secondary.value.display}<small>건</small></strong>
        : <strong>{kpi.value?.display ?? "—"}<small>{kpi.value?.value == null ? "" : kpi.value?.display_unit ?? ""}</small></strong>}
      <KpiSub kpi={kpi} comparisons={comparisons} kind={kind} />
    </div>
  );
}

// 휴대폰 화면의 보고서: 지표 카드(위) · 요약 문장 · 유의사항 · PC 화면으로 전체 보기 · PDF.
// 표·그래프가 많은 탭 본문은 휴대폰 화면으로 다시 그리지 않고 PC 화면(폭 1280px)으로 연다. 문장은 본문 JSON 그대로.
function MobileReport({ body, onPc, onPdf, onBasis, pdfError }) {
  return (
    <>
      <section className="w-card m-rsum" aria-label="본문 요약">
        <h2>본문 요약</h2>
        <ol>{(body.summary_sentences ?? []).map((t, i) => <li key={i}><b>{i + 1}</b><span>{t}</span></li>)}</ol>
        {(body.limits?.caveats ?? []).length > 0 && (
          <ul className="m-rsum__caveats">{body.limits.caveats.map((c, i) => <li key={i}>※ {c.text}</li>)}</ul>
        )}
      </section>
      <p className="m-rsum__pcnote"><Monitor size={18} aria-hidden="true" />13개월 추이 그래프, 본부별 실적 표, 부록·근거는 PC 화면에서 봅니다. 두 손가락으로 확대해 읽을 수 있어요.</p>
      <div className="m-rsum__actions">
        <button type="button" className="h-btn h-btn--primary" onClick={onPc}><Monitor size={18} aria-hidden="true" />PC 화면으로 전체 보기</button>
        <div>
          <button type="button" className="h-btn h-btn--plain" onClick={onPdf}><FileText size={16} aria-hidden="true" />PDF 내려받기</button>
          <button type="button" className="h-btn h-btn--plain" onClick={onBasis}>계산 · 검증 근거</button>
        </div>
        {pdfError && <span className="r-status r-status--warn" role="alert">{pdfError}</span>}
      </div>
    </>
  );
}

// 운영보고서 보기(/reports/:docId). 머리·버튼·지표 카드·탭은 채택 시안 ②(주간)·④(월간) 구성을 따른다.
// 칸 안 값은 본문 JSON 의 display 를 그대로 쓴다(다시 계산하지 않음). 탭 본문 ②~⑦은 components/report(⑦ = ReportBasis).
export default function Report({ onAsk }) {
  const { docId } = useParams();
  const [params] = useSearchParams();
  const doc = useLoad(() => getDocument(docId), docId);
  const [sec, setSec] = useState(() => (params.get("tab") === "basis" ? "verify" : "summary"));
  const [fileError, setFileError] = useState(null); // PDF·HWPX 내려받기 실패 안내
  const [brief, setBrief] = useState(false);
  const [preview, setPreview] = useState(false); // 화면 안 미리 보기(be preview=true HTML)
  const mobile = useIsMobile(); // 휴대폰 화면: 지표·요약만 보이고 전체 보고서는 "PC 화면으로 보기"
  const d = doc.data;
  const body = d?.body;
  const v1 = typeof body?.schema_version === "string" && body.schema_version.startsWith("1.");
  const kind = d?.report_kind === "monthly" ? "monthly" : "weekly";
  const basis = v1 ? { until: body.basis.data_until, mode: body.basis.mode } : { until: d?.data_basis?.public_until, mode: d?.data_basis?.mode };

  function pdf() {
    setFileError(null);
    downloadPdf(d.id, d.title, { report: true }).catch((e) => setFileError(PDF_ERROR_TEXT[e.code] ?? PDF_ERROR_TEXT.export_failed));
  }

  // 한글(HWPX): be 개조식 월간 보고서(report_hwpx). 주간은 만들지 않아 버튼을 끈다.
  function hwpx() {
    setFileError(null);
    downloadHwpx(d.id, d.title).catch((e) => setFileError(HWPX_ERROR_TEXT[e.code] ?? HWPX_ERROR_TEXT.export_failed));
  }

  return (
    <div className="w-page r-page rv-page">
      {doc.status === "loading" && <p className="w-loading" role="status">보고서를 불러오는 중이에요.</p>}
      {doc.status === "error" && (
        <section className="w-card" role="alert">
          <h2 className="r-cardtitle">{doc.error?.status === 404 ? "보고서를 찾을 수 없어요" : "보고서를 불러오지 못했어요"}</h2>
          {doc.error?.status !== 404 && <div><button type="button" className="h-btn h-btn--plain" onClick={doc.reload}>다시 불러오기</button></div>}
        </section>
      )}

      {d && (
        <header className="rv-head">
          <div className="rv-head__main">
            <p className="rv-basis">
              <Link to="/reports" className="rv-back"><ChevronLeft size={16} aria-hidden="true" />운영보고서 목록</Link>
              <span>자료 기준 {basis.until ?? "—"} · {basis.mode === "replay" ? "리플레이" : "일반"}</span>
            </p>
            <div className="rv-titlerow">
              <h1>{reportKind(d.report_kind).name}</h1>
              <span>{v1 ? periodShort(kind, body.period) : ""}</span>
            </div>
            <p className="rv-stamp">생성 일시: {formatDateTime(d.created_at)} · {d.is_auto ? "자동" : "수동"}{v1 ? ` · 대상 설비 ${body.facilities.label}` : ""}</p>
            <p className="rv-desc">{DESC[kind]}</p>
          </div>
          {!mobile && <div className="rv-head__side">
            {IS_MOCK && <span className="r-pill"><Info size={15} aria-hidden="true" />목업 값 · 서비스 실행 결과 아님</span>}
            <div className="rv-actions">
              <button type="button" className="h-btn h-btn--outline" disabled={!v1} aria-expanded={brief} onClick={() => setBrief(!brief)}><ClipboardCopy size={16} aria-hidden="true" />보고용 문구</button>
              <button type="button" className="h-btn h-btn--outline" disabled={!v1 || IS_MOCK} title={IS_MOCK ? "목업 화면에는 미리 보기가 없어요" : undefined} onClick={() => setPreview(true)}><Eye size={16} aria-hidden="true" />미리 보기</button>
              <button type="button" className="h-btn h-btn--outline" onClick={printPage}><Printer size={16} aria-hidden="true" />브라우저 인쇄</button>
              <button type="button" className="h-btn h-btn--primary" onClick={pdf}><FileText size={16} aria-hidden="true" />PDF 내려받기</button>
              {kind === "monthly" && v1
                ? <button type="button" className="h-btn h-btn--outline" onClick={hwpx}><FileDown size={16} aria-hidden="true" />한글(HWPX) 내려받기</button>
                : <button type="button" className="h-btn h-btn--plain" disabled title="한글(HWPX)은 월간 보고서만 있어요"><FileDown size={16} aria-hidden="true" />한글(HWPX) 월간만</button>}
            </div>
            {fileError && <span className="r-status r-status--warn" role="alert">{fileError}</span>}
          </div>}
          {mobile && IS_MOCK && <span className="r-pill"><Info size={15} aria-hidden="true" />목업 값 · 서비스 실행 결과 아님</span>}
        </header>
      )}

      {d && preview && !mobile && <ReportPreview docId={d.id} onClose={() => setPreview(false)} onPdf={pdf} />}

      {d && v1 && brief && !mobile && <ReportBrief text={briefText(body, kind, reportKind(d.report_kind).name, basis)} />}

      {d && v1 && (sec === "summary" || mobile) && ( // 지표 카드는 요약 칸에서만(시안 ③은 확인사항 4칸 요약을 따로 둔다)
        <div className="rv-kpis">{(body.kpis ?? []).map((k) => <KpiCard key={k.key} kpi={k} comparisons={body.comparisons ?? []} kind={kind} />)}</div>
      )}

      {d && v1 && mobile && <MobileReport body={body} onPc={() => setPcView(true)} onPdf={pdf} pdfError={fileError}
        onBasis={() => { setPcView(true); setSec("verify"); }} />}

      {d && v1 && !mobile && (
        <section className="w-card rv-body">
          <nav className="rv-side" aria-label="보고서 목차">
            {SECTIONS[kind].map(([group, items]) => (
              <div key={group} className="rv-side__group">
                <span className="rv-side__label">{group}</span>
                {items.map(([key, label]) => (
                  <button key={key} type="button" className={sec === key ? "is-on" : ""} aria-current={sec === key ? "true" : undefined} onClick={() => setSec(key)}>{label}</button>
                ))}
              </div>
            ))}
          </nav>
          <div className="rv-panel">
            {kind === "weekly" && sec === "summary" && <WeeklySummary body={body} onMore={() => setSec("checks")} />}
            {kind === "weekly" && sec === "checks" && <WeeklyChecks body={body} onAsk={onAsk} />}
            {kind === "monthly" && sec === "summary" && <MonthlySummary body={body} />}
            {kind === "monthly" && sec === "hq" && <MonthlyHq body={body} onAppendix={() => setSec("appendix")} />}
            {sec === "appendix" && <ReportAppendix body={body} />}
            {BASIS_KEYS.includes(sec) && <ReportBasis doc={d} section={sec} />}
          </div>
        </section>
      )}

      {d && !v1 && <p className="w-info" role="status"><Info size={16} aria-hidden="true" />이전 보고서 형식(#78 월간)이라 이 화면에서 본문을 그리지 않아요. 새로 만든 보고서부터 보여요.</p>}
    </div>
  );
}
