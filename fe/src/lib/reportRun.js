// 운영보고서 실행 결과를 화면 글자로(BE 전달 자료 2-1·2-2, be #100 routes_reports·reports.py). 숫자는 만들지 않는다.
import { DATA_MAX, DATA_MIN } from "./facilities.js";

// 실패 단계(실행 기록 stage, report_check_failed 의 detail.check.stage)
export const STAGE_LABEL = {
  request: "요청 확인",
  input_check: "입력 검사",
  row_check_04: "04 행별 대조",
  aggregate_check: "집계 연결 검사",
  build: "본문 계산",
  schema_check: "계약 검사",
  save: "저장",
  export_html: "HTML 출력",
  export_pdf: "PDF 출력",
  export_hwpx: "한글(HWPX) 출력",
};

// 만들기 오류 → 안내. 자료가 바뀐 오류(replay_generation_changed)도 다시 만들지 않고, 새 자료 기준을 보인 뒤 사용자가 다시 누른다.
export function createErrorText(e, { kind, publicUntil }) {
  switch (e?.code) {
    case "not_connected": return "보고서 만들기는 be 연결 뒤 제공돼요.";
    case "not_implemented": return kind === "monthly" ? "월간 보고서 만들기는 아직 지원하지 않아요. 지금은 주간 보고서만 만들 수 있어요." : "이 종류의 보고서는 아직 만들 수 없어요.";
    case "period_invalid": return "기간이 맞지 않아요. 주간은 월요일 시작 7일, 월간은 1일 시작 달력 월이에요.";
    case "period_incomplete": return `자료 기준(~${publicUntil})까지 끝나지 않은 기간이에요.`;
    case "out_of_range": return `데이터 기간(${DATA_MIN} ~ ${DATA_MAX}) 또는 자료 기준 밖의 기간이에요.`;
    case "facility_invalid": return "선택한 설비를 확인해 주세요. 보고서 종료일까지 기록이 없는 설비가 있어요.";
    case "section_invalid": return "보고서 포함 내용을 확인해 주세요.";
    case "report_check_failed": {
      const stage = e.detail?.check?.stage;
      return `보고서 검증(${STAGE_LABEL[stage] ?? stage ?? "단계 미상"})에서 멈춰 저장하지 않았어요.`;
    }
    case "replay_generation_changed": return "리플레이가 초기화돼 자료 기준이 바뀌었어요. 바뀐 자료 기준을 확인한 뒤 다시 만들어 주세요.";
    case "load_unavailable": return "사용할 수 있는 데이터 적재가 없어요. 데이터 준비 상태를 확인해 주세요.";
    case "storage_unavailable": return "보고서를 저장하지 못했어요. 잠시 뒤 다시 만들어 주세요.";
    case "network_error": return "서버 응답이 없어요. 잠시 뒤 다시 시도해 주세요.";
    default: return "보고서를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.";
  }
}

// 실행 기록 1건의 작업 종류. 생성은 trigger manual·backfill, 출력은 trigger export(be 는 출력에 자동·수동을 남기지 않는다).
export function runLabel(event) {
  if (event?.trigger === "export") return `${event.detail?.format?.toUpperCase() ?? ""} 출력`.trim();
  return { manual: "수동 생성", backfill: "자동 생성" }[event?.trigger] ?? event?.trigger ?? "—";
}

// 출력 이력: 출력 완료(exported)와 출력 실패(failed, stage export_*). 시각 순.
// 화면 미리 보기 실패(detail.preview, be #163)는 출력이 아니라 뺀다(미리 보기 성공은 be 가 기록하지 않는다).
export const exportRuns = (events) =>
  events.filter((e) => e.event === "exported" || (e.event === "failed" && e.trigger === "export" && !e.detail?.preview));

// PDF 내려받기 성공 횟수에 드는 기록(HTML 출력·실패는 빼고 센다)
export const pdfExports = (events) => events.filter((e) => e.event === "exported" && e.detail?.format === "pdf");
