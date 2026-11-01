import { Navigate, useNavigate, useParams } from "react-router-dom";

import { downloadPdf, getDocument } from "../api/queries.js";
import { CaveatBadge } from "../components/AnswerCard.jsx";
import { useElapsed, useLoad } from "../lib/hooks.js";
import { docStamp, formatDate, formatRaw } from "../lib/labels.js";

// 칸 안 숫자는 body 값 그대로(반올림·재계산 없음). 값이 없으면 "-".
const num = (v) => (v == null ? "-" : formatRaw(v));
const signed = (v) => (v == null ? "-" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${formatRaw(Math.abs(v))}`);

// 일별 SMP 선 그래프(일 가중평균 + 주간평균 2선). 차트 라이브러리 없이 SVG로 그린다.
function SmpChart({ daily }) {
  const W = 720, H = 220, P = { l: 44, r: 12, t: 12, b: 28 };
  const vals = daily.flatMap((d) => [d.kpx_weighted, d.weekday_avg_07_18]);
  const lo = Math.floor(Math.min(...vals) / 10) * 10, hi = Math.ceil(Math.max(...vals) / 10) * 10;
  const x = (i) => P.l + (i * (W - P.l - P.r)) / Math.max(daily.length - 1, 1);
  const y = (v) => P.t + ((hi - v) * (H - P.t - P.b)) / (hi - lo || 1);
  const path = (key) => daily.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join(" ");
  const ticks = [lo, (lo + hi) / 2, hi];
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="일별 SMP 선 그래프" style={{ width: "100%", height: "auto" }}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="var(--poc-chart-grid)" />
            <text x={P.l - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--poc-ink-muted)">{t}</text>
          </g>
        ))}
        <path d={path("kpx_weighted")} fill="none" stroke="var(--poc-chart-1)" strokeWidth="2" />
        <path d={path("weekday_avg_07_18")} fill="none" stroke="var(--poc-chart-4)" strokeWidth="2" strokeDasharray="5 3" />
        <text x={P.l} y={H - 8} fontSize="11" fill="var(--poc-ink-muted)">{formatDate(daily[0].date)}</text>
        <text x={W - P.r} y={H - 8} textAnchor="end" fontSize="11" fill="var(--poc-ink-muted)">{formatDate(daily[daily.length - 1].date)}</text>
      </svg>
      <figcaption className="poc-caption poc-muted">
        <span style={{ color: "var(--poc-chart-1)", fontWeight: 700 }}>━</span> 일 가중평균(KPX) ·{" "}
        <span style={{ color: "var(--poc-chart-4)", fontWeight: 700 }}>┅</span> 주간평균(07~18시) · 단위 원/kWh
      </figcaption>
    </figure>
  );
}

// 설비 한 줄의 누락 여부: 없음 / 0값 [n]일 / 데이터 없음 [n]일 (둘 다 있으면 둘 다)
function missingText(f) {
  if (f.capacity_kw == null) return "데이터 없음";
  const parts = [f.zero_days ? `0값 ${f.zero_days}일` : null, f.missing_days ? `데이터 없음 ${f.missing_days}일` : null].filter(Boolean);
  return parts.join(" / ") || "없음";
}

// 표 아래 상세 줄: "0값 [설비] [날짜] · 데이터 없음 [설비] [날짜, …]" / 없으면 "누락 없음"
function missingDetail(facilities) {
  const lines = facilities.flatMap((f) => [
    f.zero_dates?.length ? `0값 ${f.facility_id} ${f.zero_dates.join(", ")}` : null,
    f.missing_dates?.length ? `데이터 없음 ${f.facility_id} ${f.missing_dates.join(", ")}` : null,
  ]).filter(Boolean);
  return lines.length ? lines.join(" · ") : "누락 없음";
}

// 월간 보고서 본문(REPORT 템플릿 ①~⑧). 칸 안 숫자는 body 값을 그대로 쓰고 다시 계산하지 않는다.
// head=false 면 제목·생성 일시 줄을 빼고 그린다(DOCUS viewer 가 문서 머리를 따로 그림).
export function ReportBody({ report, head = true }) {
  const { body, footer, data_scope: scope } = report;
  const [y, m] = body.month.split("-").map(Number);
  const n = body.facility_count;
  const region = body.facility_count_by_region;
  const totals = body.totals ?? {};
  const { latest, month_avg: avg, daily } = body.smp;

  return (
    <article className="poc-card report" style={{ gap: "var(--poc-space-6)" }}>
      <p className="poc-caption poc-muted" style={{ margin: 0 }}>※ 본 보고서의 정산 관련 수치는 추정치입니다 (실제 정산과 다름)</p>
      {head && (
        <>
          <h2 className="poc-title" style={{ margin: 0, textAlign: "center" }}>{y}년 {m}월 보령 태양광 운영실적</h2>
          <p className="poc-caption poc-muted" style={{ margin: 0, textAlign: "center" }}>- {docStamp(report)} -</p>
        </>
      )}

      <section className="report__sec">
        <h3 className="poc-heading" style={{ margin: 0 }}>1. 설비 현황 및 데이터 누락 점검</h3>
        <p className="poc-body" style={{ margin: 0 }}>
          <strong>□ 대상 설비 : {n}개</strong>
          {region && <span className="poc-caption poc-muted"> (보령 {region.BR ?? 0} · 신보령 {region.SB ?? 0} · 합계로 집계)</span>}
          <br />
          <strong>□ 설비용량 : {num(body.capacity_kw_total)}kW</strong>{" "}
          <span className="poc-caption poc-muted">({n}개 합계 · {m}월말 기준)</span>
        </p>
        <div className="poc-table-wrap">
          <table className="poc-table">
            <thead>
              <tr><th>설비 코드</th><th className="poc-num">설비용량(kW) 전월</th><th className="poc-num">{m}월</th><th className="poc-num">비중(%)</th><th className="poc-num">증감</th><th>누락 여부</th></tr>
            </thead>
            <tbody>
              {body.facilities.map((f) => (
                <tr key={f.facility_id}>
                  <td><strong>{f.facility_id}</strong></td>
                  <td className="poc-num">{num(f.capacity_kw_prev)}</td>
                  <td className="poc-num">{num(f.capacity_kw)}</td>
                  <td className="poc-num">{num(f.share_pct)}</td>
                  <td className="poc-num">{signed(f.capacity_diff)}</td>
                  <td>{missingText(f)}</td>
                </tr>
              ))}
              <tr className="report__total">
                <td><strong>합계</strong></td>
                <td className="poc-num">{num(totals.capacity_kw_prev)}</td>
                <td className="poc-num">{num(totals.capacity_kw)}</td>
                <td className="poc-num">100.0</td>
                <td className="poc-num">{signed(totals.capacity_diff)}</td>
                <td>0값 {totals.zero_days ?? "-"}일 · 데이터 없음 {totals.missing_days ?? "-"}일</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="poc-caption poc-muted" style={{ margin: 0 }}>
          ※ 비중 = 설비의 {m}월 발전량 ÷ {n}개 설비 합계 발전량 × 100 (합계 100%). 데이터가 없는 설비는 “-”<br />
          ※ 누락 여부: 없으면 “없음”, 있으면 종류를 적고 둘 다 있으면 둘 다 적음. 0값 = 날짜 행은 있으나 발전량이 0 · 데이터 없음 = 그 날짜의 행 자체가 없음 (둘 다 원인 불명, 합계에는 0값은 0으로 넣고 없는 날은 보간하지 않음)
        </p>
        <p className="poc-body-sm" style={{ margin: 0 }}>{missingDetail(body.facilities)}</p>
      </section>

      <section className="report__sec">
        <h3 className="poc-heading" style={{ margin: 0 }}>2. SMP 및 추정 정산액</h3>
        <p className="poc-body" style={{ margin: 0 }}>
          <strong>□ 최신 SMP : {latest.date} 기준 일 가중평균(KPX) {num(latest.kpx_weighted)}원/kWh</strong>
          <br /><span className="poc-body-sm">ㅇ 가장 최근 자료일의 육지 SMP (자료 기준일 이전 마지막 날짜)</span>
          <br /><span className="poc-caption poc-muted">* 태양광 발전이 몰리는 주간(07~18시) 평균은 {num(latest.weekday_avg_07_18)}원/kWh</span>
        </p>
        <div className="poc-table-wrap">
          <table className="poc-table">
            <thead>
              <tr><th>구분</th><th className="poc-num">일 가중평균(KPX) (원/kWh)</th><th className="poc-num">주간평균 07~18시 (원/kWh)</th><th className="poc-num">최대 (원/kWh)</th><th className="poc-num">최소 (원/kWh)</th></tr>
            </thead>
            <tbody>
              <tr><td>최신 자료일 {latest.date}</td><td className="poc-num">{num(latest.kpx_weighted)}</td><td className="poc-num">{num(latest.weekday_avg_07_18)}</td><td className="poc-num">{num(latest.max)}</td><td className="poc-num">{num(latest.min)}</td></tr>
              <tr><td>{m}월 평균 (최대·최소는 월 중 값)</td><td className="poc-num">{num(avg.kpx_weighted)}</td><td className="poc-num">{num(avg.weekday_avg_07_18)}</td><td className="poc-num">{num(avg.max)}</td><td className="poc-num">{num(avg.min)}</td></tr>
            </tbody>
          </table>
        </div>
        <p className="poc-body" style={{ margin: 0 }}>
          <strong>□ 추정 정산액<sup>1)</sup> : {num(body.settlement?.amount_krw)}원</strong>{" "}
          <span className="poc-tag-estimate">추정</span>{" "}
          <span className="poc-caption poc-muted">({m}월 · {n}개 발전시설 합계)</span>
          <br /><span className="poc-body-sm">ㅇ {m}월 일별 발전량 × 일별 SMP(주간 07~18시 평균)를 더한 {n}개 합계 기준 (전년동월 비교는 쓰지 않음)</span>
        </p>
        <SmpChart daily={daily} />
      </section>

      <footer className="doc-foot">
        <span>1) 추정 정산액 = Σ(일별 발전량 × 일별 SMP[주간 07~18시 평균]) (원 · 실제 정산액과 다름 · 기존 계산 도구 get_settlement 결과)</span>
        <span style={{ display: "flex", gap: "var(--poc-space-2)", alignItems: "center", flexWrap: "wrap" }}>
          데이터 한계 {body.data_caveats.map((c) => <CaveatBadge key={c} code={c} />)}
        </span>
        <span>데이터 출처 00~04 제공 데이터 · 제공 종료 {scope?.data_until ?? "–"}</span>
        <span>보고서 번호 {footer?.report_no ?? "–"} · 검증 서명 {footer?.signature ?? "–"}</span>
      </footer>
    </article>
  );
}

const monthLabel = (month) => `${month.slice(0, 4)}년 ${Number(month.slice(5, 7))}월`;

function Making({ month, startedAt }) {
  const sec = useElapsed(startedAt);
  return (
    <div className="poc-card" role="status" style={{ borderStyle: "dashed" }}>
      <div className="poc-card__head">
        <h2 className="poc-heading" style={{ margin: 0 }}>보고서 만드는 중</h2>
        <span className="poc-caption" style={{ color: "var(--poc-accent)", fontWeight: 700 }}>{sec}초 경과</span>
      </div>
      <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>{month} 월간 보고서를 만들고 있어요. 끝나면 이 자리에 바로 표시돼요.</p>
    </div>
  );
}

// QUESTIONS report: 만든 월간 보고서를 바로 보여 준다. 만들어지는 즉시 보관함에 저장된 상태다.
// 경로 /questions/report 는 만드는 중·실패, /questions/report/:docId 는 저장된 문서(D2)를 읽어 보여 준다.
export default function Report({ making, onBack, onRetry }) {
  const { docId } = useParams();
  const navigate = useNavigate();
  const doc = useLoad(() => getDocument(docId), docId);
  const ready = docId && doc.status === "done";

  if (!docId && !making) return <Navigate to="/questions" replace />;

  return (
    <div className="page">
      <div className="poc-card__head">
        <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={onBack}>← 돌아가기</button>
        <div style={{ display: "flex", gap: "var(--poc-space-2)" }}>
          <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" disabled={!ready} onClick={() => downloadPdf(docId, doc.data?.title)}>PDF 출력</button>
          <button type="button" className="poc-btn poc-btn--primary poc-btn--sm" disabled={!ready} onClick={() => navigate("/docs?format=report")}>보관함 보기</button>
        </div>
      </div>

      {(ready || making) && <p className="poc-label" style={{ margin: 0 }}>대상 월 {monthLabel(ready ? doc.data.body.month : making.month)}</p>}
      {!docId && making.status === "loading" && <Making month={making.month} startedAt={making.startedAt} />}
      {!docId && making.status === "error" && (
        <div className="poc-card" role="alert">
          <h2 className="poc-heading" style={{ margin: 0 }}>보고서를 만들지 못했어요</h2>
          <p className="poc-body-sm poc-muted" style={{ margin: 0 }}>저장되지 않았어요. 잠시 후 다시 만들어 주세요.</p>
          <div><button type="button" className="poc-btn poc-btn--primary" onClick={() => onRetry(making.month)}>다시 만들기</button></div>
        </div>
      )}
      {docId && doc.status === "loading" && <p className="poc-body-sm poc-muted" role="status">보고서를 불러오는 중이에요</p>}
      {docId && doc.status === "error" && (
        <div className="poc-card" role="alert">
          <h2 className="poc-heading" style={{ margin: 0 }}>보고서를 불러오지 못했어요</h2>
          <div><button type="button" className="poc-btn poc-btn--secondary" onClick={doc.reload}>다시 불러오기</button></div>
        </div>
      )}
      {ready && <ReportBody report={doc.data} />}
    </div>
  );
}
