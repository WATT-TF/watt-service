import { CircleAlert, Download, ExternalLink, MessageSquareText } from "lucide-react";
import { useRef, useState } from "react";

import { PDF_ERROR_TEXT, downloadPdf } from "../api/queries.js";
import { formatDateTime } from "../lib/dates.js";
import { CAVEAT_LABEL, formatPeriod, formatRaw } from "../lib/labels.js";
import AskBox from "./AskBox.jsx";
import { docKind } from "./docKind.js";

// 보관함 아래 미리보기: 제목 + 생성일·대상 기간(제목 옆에 기간을 겹쳐 쓰지 않음) + 요약 정보(수치) + 본문 요약. 값은 문서 본문 그대로(다시 계산하지 않음).
// 보고서 = 운영보고서 본문 계약 v1.0(kpis·summary_sentences), 질문 스크랩 = 06 답, 알림 스크랩 = 알림 상세.
// "이 문서로 질문"은 아래에 질문 상자를 열어 문서를 참고 문서로 바로 보낸다(메인을 거치지 않음, scope 없음).
export default function DocPreview({ doc, onOpen, onAsk }) {
  const [pdfError, setPdfError] = useState(null);
  const [asking, setAsking] = useState(false);
  const askInput = useRef(null);
  if (doc.status === "loading") return <section className="w-card"><p className="w-loading">문서를 불러오는 중이에요.</p></section>;
  if (doc.status === "error") return <section className="w-card"><p className="w-loading">문서를 불러오지 못했어요.</p></section>;
  const d = doc.data;
  const { Icon } = docKind(d);
  const period = d.answer_scope?.period ?? d.body?.period;
  const { kpis, lines } = previewParts(d);

  async function pdf() {
    setPdfError(null);
    try { await downloadPdf(d.id, d.title, { report: d.format === "report" }); } catch (e) { setPdfError(PDF_ERROR_TEXT[e.code] ?? PDF_ERROR_TEXT.export_failed); }
  }

  return (
    <section className="w-card" aria-label="문서 미리보기">
      <div className="w-card__title">
        <h2><span className="w-tile__icon" style={{ width: 28, height: 28 }}><Icon size={18} aria-hidden="true" /></span>{d.title}</h2>
        <dl className="w-docmeta">
          <div><dt>생성일</dt><dd>{formatDateTime(d.created_at).slice(0, 10)}</dd></div>
          {period && <div><dt>대상 기간</dt><dd>{formatPeriod(period.start, period.end)}</dd></div>}
        </dl>
      </div>
      <div className="w-split">
        <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <p className="w-sub">요약 정보</p>
          {kpis.length ? (
            <div className="w-kpis">
              {kpis.map((k) => (
                <div className="w-kpi" key={k.label}>
                  <span>{k.label} {k.estimate && <i className="w-tag">추정</i>}</span>
                  <strong>{k.value} <small>{k.unit}</small></strong>
                </div>
              ))}
            </div>
          ) : <p className="h-muted">이 문서에는 요약 수치가 없어요.</p>}
          {kpis.some((k) => k.estimate) && <p className="h-muted">※ 추정 정산액(주간 SMP 기준 근사) · 실제 정산과 다릅니다.</p>}
        </div>
        <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <p className="w-sub">본문 요약</p>
          {lines.length ? <ol className="w-lines">{lines.map((t) => <li key={t}>{t}</li>)}</ol> : <p className="h-muted">본문은 열기에서 확인하세요.</p>}
        </div>
      </div>
      <div className="w-actions">
        <span className="h-muted"><CircleAlert size={16} aria-hidden="true" />{pdfError ?? (d.format === "report" ? "보고서 생성·출력 기능은 be 연결 후 제공돼요." : "근거 원본은 열기 → 데이터 원본 검증에서 확인해요.")}</span>
        <button type="button" className="h-btn h-btn--primary" onClick={onOpen}><ExternalLink size={16} aria-hidden="true" /> 열기</button>
        <button type="button" className="h-btn h-btn--outline" onClick={() => { setAsking(true); askInput.current?.focus(); }}>
          <MessageSquareText size={16} aria-hidden="true" /> 이 문서로 질문
        </button>
        <button type="button" className="h-btn h-btn--plain" onClick={pdf}><Download size={16} aria-hidden="true" /> PDF 내려받기</button>
      </div>
      {asking && (
        <AskBox label="이 문서로 질문" placeholder="이 문서에 대해 궁금한 내용을 입력하세요" inputRef={askInput} autoFocus
          note="참고 문서로 물을 때는 설비·기간 조건을 함께 보내지 않아요."
          onSubmit={(q) => onAsk(q, { references: [{ type: d.format === "report" ? "report" : "scrap", id: d.id }] })} />
      )}
    </section>
  );
}

function previewParts(d) {
  const body = d.body ?? {};
  if (d.format === "report") {
    if (!Array.isArray(body.kpis)) return { kpis: [], lines: [] }; // 계약 v1.0 이전 모양(V0 월간 목업)
    return {
      kpis: body.kpis.slice(0, 2).map((k) => ({ label: k.label, value: k.value?.display ?? "—", unit: k.value?.display_unit ?? "", estimate: k.key === "settlement" })),
      lines: body.summary_sentences ?? [],
    };
  }
  if (d.category === "alarm") return { kpis: [], lines: [body.type_label, body.observed_fact].filter(Boolean) };
  const caveats = body.data_caveats ?? [];
  return {
    kpis: (body.figures ?? []).slice(0, 2).map((f) => ({ label: f.name, value: formatRaw(f.value), unit: f.unit, estimate: f.unit === "원" && caveats.includes("ESTIMATED_SETTLEMENT") })),
    lines: [body.answer_summary, ...caveats.map((c) => `한계 · ${CAVEAT_LABEL[c]?.label ?? c}`)].filter(Boolean),
  };
}

