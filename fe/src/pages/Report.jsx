import { Bell, CalendarDays, ChartColumn, ChevronLeft, Database, FileText, FileX2, Info, Percent, Printer, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { IS_MOCK, PDF_ERROR_TEXT, downloadPdf, getDocument, printPage } from "../api/queries.js";
import { formatDateTime } from "../lib/dates.js";
import { useLoad } from "../lib/hooks.js";
import { reportKind } from "../lib/reportPeriods.js";

const KPI_ICON = {
  generation: ChartColumn, daily_mean_generation: CalendarDays, ytd_generation: CalendarDays, capacity_factor: Percent,
  settlement: Database, smp_daytime_mean: ChartColumn, alerts: TriangleAlert, missing_rows: FileText,
};
const TABS = { weekly: ["요약 · 실적", "확인사항", "근거"], monthly: ["요약 · 추이", "본부별 실적", "부록 · 근거"] };
const DESC = {
  weekly: "발전소의 주간 발전 실적, 이용률, 추정 정산액 및 데이터 품질 현황을 한눈에 확인할 수 있습니다.",
  monthly: "월간 발전 실적과 추정 정산액(주간 SMP 기준 근사)을 한눈에 확인할 수 있습니다.", // v2.1 9-3 #2 확정 문구
};

// 제목 옆 기간: 주간 "2025.04.14 - 04.20", 월간 "2025년 04월"
function periodShort(kind, p) {
  if (!p) return "";
  if (kind === "monthly") return `${p.start.slice(0, 4)}년 ${p.start.slice(5, 7)}월`;
  const s = p.start.replaceAll("-", ".");
  return p.start.slice(0, 4) === p.end.slice(0, 4) ? `${s} - ${p.end.slice(5).replace("-", ".")}` : `${s} - ${p.end.replaceAll("-", ".")}`;
}

// 카드 아래 줄: 보조 값("정보 6건 별도") 또는 첫 비교("전주 188.108MWh · ▼ −6.12%"). 증감은 ▲▼ + 부호, 색 없음(BE 전달 자료 5절).
function KpiSub({ kpi, comparisons }) {
  if (kpi.secondary) return <em>{kpi.secondary.label} {kpi.secondary.value.display}{kpi.secondary.value.display_unit} 별도</em>;
  const c = kpi.compare?.[0];
  if (!c) return null;
  const label = comparisons.find((x) => x.key === c.to)?.label ?? c.to;
  const ch = c.change?.value;
  const arrow = ch > 0 ? "▲ " : ch < 0 ? "▼ " : "";
  return <em>{label} {c.value.display}{c.value.display_unit}{c.change ? ` · ${arrow}${c.change.display}${c.change.display_unit}` : ""}</em>;
}

function KpiCard({ kpi, comparisons }) {
  const Icon = KPI_ICON[kpi.key] ?? Bell;
  return (
    <div className={`rv-kpi${kpi.key === "alerts" ? " rv-kpi--warn" : ""}`}>
      <div className="rv-kpi__head">
        <span className="rv-kpi__icon"><Icon size={20} aria-hidden="true" /></span>
        <span><b>{kpi.label}</b>{kpi.label_note && <small>{kpi.label_note}</small>}</span>
      </div>
      <strong>{kpi.value?.display ?? "—"}<small>{kpi.value?.display_unit ?? ""}</small></strong>
      <KpiSub kpi={kpi} comparisons={comparisons} />
    </div>
  );
}

// 운영보고서 보기(/reports/:docId). 머리·버튼·지표 카드·탭은 채택 시안 ②(주간)·④(월간) 구성을 따른다.
// 칸 안 값은 본문 JSON 의 display 를 그대로 쓴다(다시 계산하지 않음). 탭 본문(②③·④⑤⑥)과 ⑦은 다음 작업에서 채운다.
export default function Report() {
  const { docId } = useParams();
  const doc = useLoad(() => getDocument(docId), docId);
  const [tab, setTab] = useState(0);
  const [pdfError, setPdfError] = useState(null);
  const d = doc.data;
  const body = d?.body;
  const v1 = typeof body?.schema_version === "string" && body.schema_version.startsWith("1.");
  const kind = d?.report_kind === "monthly" ? "monthly" : "weekly";
  const basis = v1 ? { until: body.basis.data_until, mode: body.basis.mode } : { until: d?.data_basis?.public_until, mode: d?.data_basis?.mode };

  function pdf() {
    setPdfError(null);
    downloadPdf(d.id, d.title).catch((e) => setPdfError(PDF_ERROR_TEXT[e.code] ?? PDF_ERROR_TEXT.export_failed));
  }

  return (
    <div className="w-page r-page">
      <Link to="/reports" className="rv-back"><ChevronLeft size={18} aria-hidden="true" />운영보고서 목록</Link>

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
            <p className="rv-basis">자료 기준 {basis.until ?? "—"} · {basis.mode === "replay" ? "리플레이" : "일반"}</p>
            <div className="rv-titlerow">
              <h1>{reportKind(d.report_kind).name}</h1>
              <span>{v1 ? periodShort(kind, body.period) : ""}</span>
            </div>
            <p className="rv-stamp">생성 일시: {formatDateTime(d.created_at)} · {d.is_auto ? "자동" : "수동"}{v1 ? ` · 대상 설비 ${body.facilities.label}` : ""}</p>
            <p className="rv-desc">{DESC[kind]}</p>
          </div>
          <div className="rv-head__side">
            {IS_MOCK && <span className="r-pill"><Info size={15} aria-hidden="true" />목업 값 · 서비스 실행 결과 아님</span>}
            <div className="rv-actions">
              <button type="button" className="h-btn h-btn--outline" disabled title="계산·검증 근거 화면(⑦)은 다음 작업에서 연결돼요"><FileText size={18} aria-hidden="true" />계산 · 검증 근거</button>
              <button type="button" className="h-btn h-btn--outline" onClick={printPage}><Printer size={18} aria-hidden="true" />브라우저 인쇄</button>
              <button type="button" className="h-btn h-btn--primary" onClick={pdf}><FileText size={18} aria-hidden="true" />PDF 내려받기</button>
              <button type="button" className="h-btn h-btn--plain" disabled><FileX2 size={18} aria-hidden="true" />한글(HWPX) 추후 제공</button>
            </div>
            {pdfError && <span className="r-status r-status--warn" role="alert">{pdfError}</span>}
          </div>
        </header>
      )}

      {d && v1 && (
        <div className="rv-kpis">{(body.kpis ?? []).map((k) => <KpiCard key={k.key} kpi={k} comparisons={body.comparisons ?? []} />)}</div>
      )}

      {d && v1 && (
        <section className="w-card rv-body">
          <div className="rv-tabs" role="tablist" aria-label="보고서 보기">
            {TABS[kind].map((t, i) => (
              <button key={t} type="button" role="tab" aria-selected={tab === i} className={tab === i ? "is-on" : ""} onClick={() => setTab(i)}>{t}</button>
            ))}
          </div>
          {tab === 0 && body.summary_sentences?.length > 0 && (
            <ol className="w-lines" aria-label="요약 3문장">{body.summary_sentences.map((t) => <li key={t}>{t}</li>)}</ol>
          )}
          <p className="w-info"><Info size={18} aria-hidden="true" />{TABS[kind][tab]} 화면(그래프·표)은 다음 작업에서 이 자리에 채워요.</p>
        </section>
      )}

      {d && !v1 && <p className="w-info" role="status"><Info size={18} aria-hidden="true" />이전 보고서 형식(#78 월간)이라 이 화면에서 본문을 그리지 않아요. 새로 만든 보고서부터 보여요.</p>}
    </div>
  );
}
