import { CircleAlert, Info } from "lucide-react";

import { formatDate } from "./labels.js";

// 알림 화면(⑧ 조회·⑨ 상세) 공용 표.

// API 대조 알림(일별 실적 API와 값 다름)은 외부 데이터라 화면에 보이지 않는다(어채은 결정 11/01, BE 전달 자료 6절).
// be 알림 API 는 아직 이 유형을 내보내므로, 유형을 고르지 않은 조회에도 보여 줄 유형 목록을 보내 be 가 건수·쪽을 세게 한다.
export const HIDDEN_ALARM_TYPES = ["SOURCE_MISMATCH"];

// 요약(by_type)의 유형 코드 중 화면에 보일 것. 유형 목록은 적재에서 읽는다(be 가 고정하지 않음).
export const shownTypes = (byType) => Object.keys(byType ?? {}).filter((t) => !HIDDEN_ALARM_TYPES.includes(t)).sort();

// 요약 응답은 유형 코드만 준다. 이름은 데이터 쪽 알림 근거(alerts.csv 유형)와 같게 두고, 모르는 유형은 코드 그대로.
export const ALARM_TYPE_LABEL = {
  ZERO_GEN: "발전량 0 기록",
  MISSING_ROW: "발전량 행 누락",
  LOW_EFFICIENCY: "효율 저하일",
  UNIT_CORRECTED: "단위 보정 구간",
  CAPACITY_CHANGE: "설비용량 기록값 변경",
};
export const typeLabel = (code) => ALARM_TYPE_LABEL[code] ?? code;

export const ALARM_LEVELS = ["확인 요청", "정보"];
// 확인 요청만 주황, 정보는 회색(색 + 아이콘 + 단어)
export const LEVEL_CHIP = {
  "확인 요청": { label: "확인 요청", cls: "partial", Icon: CircleAlert },
  정보: { label: "정보", cls: "", Icon: Info },
};

export const DETECTION_LABEL = { evidence_build: "고정 근거 기준", replay_reset: "리플레이 초기화", replay_advance: "리플레이 진행" };

// "이 알림으로 질문하기" 예시 문장. 원인을 묻지 않고 제공 데이터로 확인할 수 있는 것만 묻는다.
const ASK = {
  MISSING_ROW: "이 알림 기간의 발전량 기록 누락과 전후 발전량을 비교해줘",
  ZERO_GEN: "이 알림 기간의 발전량 0 기록과 전후 발전량을 비교해줘",
  LOW_EFFICIENCY: "이 알림 날짜의 일사량과 발전량을 직전 맑은 날과 비교해줘",
  UNIT_CORRECTED: "이 단위 보정 구간의 월별 발전량을 보여줘",
  CAPACITY_CHANGE: "이 설비의 용량 기록 변경 전후 이용률을 비교해줘",
};
export const askText = (type) => ASK[type] ?? "이 알림 기간의 발전량을 정리해줘";

// 발생 기간 "2025.04.17" 또는 "2024.12.12 ~ 2024.12.17"
export const periodText = ({ start, end }) => (start === end ? formatDate(start) : `${formatDate(start)} ~ ${formatDate(end)}`);
