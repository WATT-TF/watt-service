import { Calculator, CircleCheck, CircleDashed, CircleMinus, Database, FileDown, FileText, Info, Printer, TriangleAlert, UserRound } from "lucide-react";
import { useState } from "react";

import { HWPX_ERROR_TEXT, IS_MOCK, PDF_ERROR_TEXT, downloadHwpx, downloadPdf, printPage } from "../../api/queries.js";
import { formatDateTime } from "../../lib/dates.js";
import { STAGE_LABEL, pdfExports, runLabel } from "../../lib/reportRun.js";

// 검증 결과 칩: 색 + 아이콘 + 단어. 미실행·해당 없음은 정상 상태라 회색이고, "미실행"은 통과가 아니다.
const RESULT = {
  calc: { label: "계산됨", cls: "rw-chip--calc", Icon: Calculator },
  mock: { label: "목업 값", cls: "", Icon: CircleDashed },
  pass: { label: "통과", cls: "rw-chip--ok", Icon: CircleCheck },
  fail: { label: "실패", cls: "rw-chip--fail", Icon: TriangleAlert },
  not_applicable: { label: "해당 없음", cls: "", Icon: CircleMinus },
  not_run: { label: "미실행", cls: "", Icon: CircleDashed },
};
function ResultChip({ result }) {
  const r = RESULT[result] ?? RESULT.not_run;
  return <span className={`rw-chip ${r.cls}`}><r.Icon size={13} aria-hidden="true" />{r.label}</span>;
}

// 실행 이벤트 6종(BE 전달 자료 3절 app.report_events)
const EVENTS = [
  ["started", "시작", "보고서 계산·검증 시작"],
  ["validated", "검증 완료", "모든 검증 항목 처리 완료"],
  ["saved", "저장 완료", "보고서 저장 완료(문서와 한 트랜잭션)"],
  ["skipped_duplicate", "중복 건너뜀", "같은 조건 자동 보고서가 있어 새로 만들지 않음"],
  ["exported", "출력 완료", "HTML·PDF 출력 완료"],
  ["failed", "실패", "오류로 실행 중단(단계·오류 코드 기록)"],
];

// "입력 검사(중복·SMP 값·결합키·행 수)" → ["입력 검사", "중복·SMP 값·결합키·행 수"]. 괄호 설명이 없는 검사는 짧은 설명을 붙인다(시안 ⑦).
const DESC = { csv_hash: "자료 식별자(파일 해시) 확인", future_data_block: "공개 상한 뒤 자료 차단", duplicate_key: "고유 키 확인" };
const splitLabel = (check, label) => {
  const m = label.match(/^(.*?)\((.*)\)$/);
  return m ? [m[1], m[2]] : [label, DESC[check] ?? ""];
};
// 값은 본문 그대로. 묶음(예: csv_hash 의 files {파일: ok})은 펼쳐 보이고, 0에 가까운 차이(1e-12 등)만 지수 표기로 줄인다.
const detailValue = (v) => (v && typeof v === "object" ? Object.entries(v).map(([k, x]) => `${k} ${x}`).join(", ")
  : typeof v === "number" && v !== 0 && Math.abs(v) < 1e-6 ? v.toExponential(2) : v);
const detailText = (d) => (d == null ? "—" : d.reason ?? Object.entries(d).map(([k, v]) => `${k} ${detailValue(v)}`).join(" · "));

function StatusCard({ icon, title, value, text }) {
  const Glyph = icon;
  return (
    <div className="rm-card rb-status">
      <span className="r-circle"><Glyph size={18} aria-hidden="true" /></span>
      <div><span>{title}</span><strong>{value}</strong><em>{text}</em></div>
    </div>
  );
}

// 시안 ⑦ 검증결과 탭: 상태 4칸 · 검증 항목별 결과 · 오류 기록 필드 · 실행 이벤트.
// events: { status: loading|done|error, data, error } — 실행 기록 API 가 없으면 error.code = not_implemented.
export default function BasisVerify({ doc, events }) {
  const body = doc.body;
  const [pdfError, setPdfError] = useState(null);
  const pending = events.error?.code === "not_implemented";
  const list = events.data ?? [];
  const of = (type) => list.filter((e) => e.event === type);
  const saved = of("saved").at(-1);
  const exported = pdfExports(list); // PDF 성공만 센다(HTML 출력·실패 제외)
  const failed = of("failed").at(-1); // be 는 이 문서를 저장한 시도와 이 문서의 출력만 준다 → 실제로는 출력 실패만 온다
  const gen = body.kpis.find((k) => k.key === "generation");
  const settle = body.kpis.find((k) => k.key === "settlement");
  const unknown = pending ? "be 연결 전" : events.status === "loading" ? "불러오는 중" : events.status === "error" ? "불러오지 못함" : null;

  function pdf() {
    setPdfError(null);
    downloadPdf(doc.id, doc.title, { report: true }).catch((e) => setPdfError(PDF_ERROR_TEXT[e.code] ?? PDF_ERROR_TEXT.export_failed));
  }

  function hwpx() { // 한글(HWPX)은 월간 공문형 양식만
    setPdfError(null);
    downloadHwpx(doc.id, doc.title).catch((e) => setPdfError(HWPX_ERROR_TEXT[e.code] ?? HWPX_ERROR_TEXT.export_failed));
  }

  return (
    <>
      <div className="rm-cards rb-cards">
        <StatusCard icon={Database} title="본문 계산" value={IS_MOCK ? "목업 값" : "계산됨"} text={IS_MOCK ? "목업 본문이라 data 계산을 거치지 않았습니다." : "발전량·추정 정산액 등 집계를 계산했습니다."} />
        <StatusCard icon={FileText} title="보고서 저장" value="저장됨" text={`${formatDateTime(saved?.occurred_at ?? doc.created_at)} 저장`} />
        <StatusCard icon={FileText} title="PDF 출력" value={unknown ?? (exported.length ? `출력 ${exported.length}회` : "미실행")}
          text={unknown ? "실행 기록 API(be)가 생기면 보여요." : exported.length ? `마지막 ${formatDateTime(exported.at(-1).occurred_at)}` : "PDF 출력이 실행되지 않았습니다."} />
        <StatusCard icon={UserRound} title="승인" value="인쇄용" text="결재란은 인쇄용 빈칸이며 앱에 저장하지 않습니다." />
      </div>

      <div className="rw-grid rm-grid">
        <section className="rw-box">
          <h3 className="rw-title">검증 항목별 결과</h3>
          <div className="rw-tablewrap">
            <table className="rw-table rb-table">
              <thead><tr><th>검사 항목</th><th>검사 설명</th><th>결과 상세</th><th>상태</th></tr></thead>
              <tbody>
                <tr><td><b>발전량 집계</b></td><td>제공 01 일별 합계</td><td className="n">{gen?.value.display} {gen?.value.display_unit}</td><td className="c"><ResultChip result={IS_MOCK ? "mock" : "calc"} /></td></tr>
                <tr><td><b>추정 정산액 집계</b></td><td>01 발전량 × 03 SMP 주간평균(일별)</td><td className="n">{settle?.value.display} {settle?.value.display_unit}</td><td className="c"><ResultChip result={IS_MOCK ? "mock" : "calc"} /></td></tr>
                {body.verification.map((v) => {
                  const [name, desc] = splitLabel(v.check, v.label);
                  return (
                    <tr key={v.check}>
                      <td><b>{name}</b></td>
                      <td>{desc || "—"}</td>
                      <td className={v.detail && v.result !== "not_run" ? "" : "rw-na"}>{detailText(v.detail)}</td>
                      <td className="c"><ResultChip result={v.result} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rw-box">
          <h3 className="rw-title">최근 실행 실패</h3>
          <p className="rw-info"><Info size={16} aria-hidden="true" />
            {unknown ? "실행 기록 API(be) 연결 뒤 실패 기록이 있으면 여기에 보여요." : failed ? "이 보고서 실행 기록 중 가장 최근 실패입니다." : "이 보고서 실행 기록에 실패가 없습니다. 만들기에 실패한 시도는 문서가 생기지 않아 여기에 남지 않습니다."}
          </p>
          <dl className="rw-kv rw-kv--box rb-fields">
            <dt>작업 종류</dt><dd>{failed ? runLabel(failed) : "—"}</dd>
            <dt>attempt_id</dt><dd>{failed?.attempt_id ?? "—"}</dd>
            <dt>stage</dt><dd>{failed?.stage ? `${failed.stage}${STAGE_LABEL[failed.stage] ? ` (${STAGE_LABEL[failed.stage]})` : ""}` : "—"}</dd>
            <dt>error_code</dt><dd>{failed?.error_code ?? "—"}</dd>
            <dt>occurred_at</dt><dd>{failed ? formatDateTime(failed.occurred_at) : "—"}</dd>
            <dt>document_id</dt><dd>{failed ? doc.id : "—"}</dd>
          </dl>
        </section>
      </div>

      <section className="rw-box">
        <h3 className="rw-title">실행 이벤트</h3>
        <div className="rw-grid rb-events">
          <div className="rw-tablewrap">
            <table className="rw-table">
              <thead><tr><th>이벤트</th><th>설명</th><th>기록 상태</th><th>기록 일시</th></tr></thead>
              <tbody>
                {EVENTS.map(([type, label, desc]) => {
                  const hit = of(type);
                  return (
                    <tr key={type}>
                      <td>{label}</td>
                      <td>{desc}</td>
                      <td className={`c${hit.length ? "" : " rw-na"}`}>{unknown ?? (hit.length ? `기록됨${hit.length > 1 ? ` ${hit.length}건` : ""}` : "기록 없음")}</td>
                      <td className={`c${hit.length ? "" : " rw-na"}`}>{hit.length ? formatDateTime(hit.at(-1).occurred_at) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="rw-col">
            <p className="rw-info rb-note"><Info size={16} aria-hidden="true" /><span><b>미실행은 통과가 아닙니다.</b><br />보고서 실행 기록은 질문 이력과 분리합니다.</span></p>
            <div className="rw-actions">
              <button type="button" className="h-btn h-btn--outline" onClick={printPage}><Printer size={16} aria-hidden="true" />근거 화면 인쇄</button>
              <button type="button" className="h-btn h-btn--primary" onClick={pdf}><FileText size={16} aria-hidden="true" />PDF 내려받기</button>
              {doc.report_kind === "monthly" && <button type="button" className="h-btn h-btn--outline" onClick={hwpx}><FileDown size={16} aria-hidden="true" />한글(HWPX)</button>}
            </div>
            {pdfError && <span className="r-status r-status--warn" role="alert">{pdfError}</span>}
          </div>
        </div>
      </section>
    </>
  );
}
