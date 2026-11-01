import { useLocation, useNavigate, useParams } from "react-router-dom";

import { downloadPdf, getDocument } from "../api/queries.js";
import ScrapBody from "../components/ScrapBody.jsx";
import { useLoad } from "../lib/hooks.js";
import { docKindLabel, docStamp, formatPeriod } from "../lib/labels.js";
import { ReportBody } from "./Report.jsx";

// 월간 보고서의 대상 기간 = 그 달 1일 ~ 말일
function monthPeriod(month) {
  const [y, m] = month.split("-").map(Number);
  return formatPeriod(`${month}-01`, `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`);
}

// 보관함 목록에서 고른 조건을 한 줄로(NOTE A: 필터·목록 영역을 한 줄 요약으로 축소)
function listSummary(search) {
  const p = new URLSearchParams(search);
  const format = p.get("format")?.split(",").map((f) => (f === "scrap" ? "스크랩" : "보고서")).join("·") || "전체";
  const period = p.get("start") || p.get("end") ? ` · ${p.get("start") ?? ""} ~ ${p.get("end") ?? ""}` : "";
  return `보관형식 ${format}${period}${p.get("q") ? ` · 제목 "${p.get("q")}"` : ""}`;
}

// DOCUS viewer: 문서 구분에 따라 본문에 REPORT 또는 SCRAP 템플릿이 들어간다.
export default function DocViewer() {
  const { docId } = useParams();
  const navigate = useNavigate();
  const { state } = useLocation();
  const listSearch = state?.listSearch ?? "";
  const doc = useLoad(() => getDocument(docId), docId);
  const d = doc.data;
  const queryId = d?.source?.query_ids?.[0]; // 월간 보고서는 비어 있어 데이터 원본 검증을 숨긴다(02 1-3)
  const scrap = d?.format === "scrap";

  return (
    <div className="page">
      <div className="poc-card poc-card--dense collapse-bar">
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={() => navigate(`/docs${listSearch ? `?${listSearch}` : ""}`)}>← 돌아가기</button>
        <span className="poc-body-sm"><strong>보관함</strong> <span className="poc-muted">{listSummary(listSearch)}</span></span>
      </div>

      {doc.status === "loading" && <p className="poc-body-sm poc-muted" role="status">문서를 불러오는 중이에요</p>}
      {doc.status === "error" && (
        <div className="poc-card" role="alert">
          <h2 className="poc-heading" style={{ margin: 0 }}>{doc.error?.status === 404 ? "문서를 찾을 수 없어요" : "문서를 불러오지 못했어요"}</h2>
          {doc.error?.status !== 404 && <div><button type="button" className="poc-btn poc-btn--secondary" onClick={doc.reload}>다시 불러오기</button></div>}
        </div>
      )}

      {d && (
        <>
          <section className="poc-card">
            <div className="poc-card__head">
              <span className={`kind-chip kind-chip--${d.format}`}>{docKindLabel(d)}</span>
              <div style={{ display: "flex", gap: "var(--poc-space-2)" }}>
                {scrap && queryId && (
                  <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={() => navigate(`/logs/${encodeURIComponent(queryId)}`)}>데이터 원본 검증</button>
                )}
                <button type="button" className="poc-btn poc-btn--primary poc-btn--sm" onClick={() => downloadPdf(d.id, d.title)}>PDF 출력</button>
              </div>
            </div>
            <h1 className="poc-title" style={{ margin: 0 }}>{d.title}</h1>
            <p className="poc-caption poc-muted" style={{ margin: 0 }}>{docStamp(d)}</p>
            <p className="poc-body-sm" style={{ margin: 0 }}>
              대상 기간 {scrap ? (d.answer_scope?.period ? formatPeriod(d.answer_scope.period.start, d.answer_scope.period.end) : "–") : monthPeriod(d.body.month)}
              {scrap && <> · 대상 설비 {d.answer_scope?.facility_ids ? `${d.answer_scope.facility_ids.length}기` : "–"} · 만든 곳 QUESTIONS answer 카드</>}
            </p>
          </section>

          {scrap ? <ScrapBody doc={d} /> : <ReportBody report={d} head={false} />}
        </>
      )}
    </div>
  );
}
