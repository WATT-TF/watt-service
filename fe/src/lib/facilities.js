// 설비 8기(00_설비마스터), 조회 가능 기간, 자주 확인하는 내용(FE 고정 목록, API 없음)

export const FACILITIES = [
  { id: "BR-PV01", name: "보령화력태양광#1" },
  { id: "BR-PV03", name: "보령 #3태양광" },
  { id: "BR-PV04", name: "보령화력태양광#4" },
  { id: "BR-PV05", name: "보령화력수상태양광" },
  { id: "BR-PV06", name: "보령에너지월드태양광" },
  { id: "BR-PV07", name: "보령순수드림센터태양광" },
  { id: "SB-PV01", name: "신보령화력태양광" },
  { id: "SB-PV02", name: "신보령화력 태양광 #2 발전소" },
];
export const ALL_FACILITY_IDS = FACILITIES.map((f) => f.id);

// 하한·상한 밖은 서버가 422 out_of_range. 상한은 /api/status 가 생기면 그 값으로 바꾼다.
export const DATA_MIN = "2023-11-01";
export const DATA_MAX = "2026-08-31";
export const DEFAULT_PERIOD = { start: "2026-08-01", end: "2026-08-31" };

export const DEFAULT_SCOPE = { facilityIds: ALL_FACILITY_IDS, ...DEFAULT_PERIOD };

// 메인 조회 조건(MAIN v4): 기본은 미지정. 지정한 칸만 질문에 함께 보낸다.
export const EMPTY_CONDITION = { units: [], period: null };

export const PRESETS = [
  "[설비]의 [기간] 발전량 합계와 설비별 순위는?",
  "[기간] 동안 이용률이 가장 높은 설비와 가장 낮은 설비는?",
  "[기간] 일사량과 발전량을 비교해서 효율이 제일 낮았던 날을 찾아줘",
  "[설비]의 [기간] 추정 정산액 합계는?",
  "[기간] 동안 발전량이 0이거나 비어 있던 날이 있었어?",
];

// 표시 이름은 FE 정의를 쓴다(11/01 BE 회신). 목록·용량은 /api/facilities 에서 받는다.
export const FACILITY_NAMES = Object.fromEntries(FACILITIES.map((f) => [f.id, f.name]));

// 질문 문장에 넣는 설비 표현. 8기 전부일 때만 묶어 부르고, 그 밖에는 ID를 그대로 나열한다
// (리플레이 중 6기만 보일 때 "6기"라고 쓰면 어느 6기인지 모호해진다).
export function facilityText(ids, allIds = ALL_FACILITY_IDS) {
  if (ids.length === 0) return "선택한 설비";
  if (ids.length === 8 && ids.length === allIds.length) return "보령·신보령 태양광 8기";
  return ids.join(", ");
}

export function fillPreset(template, scope, allIds = ALL_FACILITY_IDS) {
  return template.replaceAll("[설비]", facilityText(scope.facilityIds, allIds)).replaceAll("[기간]", `${scope.start} ~ ${scope.end}`);
}

// max: 공개 상한(리플레이면 시계 기준일 − 1). 없으면 제공 자료 끝날.
export function periodError(scope, max = DATA_MAX) {
  if (!scope.start || !scope.end) return "조회 기간을 선택해 주세요.";
  if (scope.start > scope.end) return "시작일이 종료일보다 늦어요.";
  if (scope.start < DATA_MIN || scope.end > max) return `조회 가능 기간은 ${DATA_MIN} ~ ${max} 이에요.`;
  return null;
}
