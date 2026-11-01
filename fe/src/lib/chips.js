import { Ban, CircleAlert, CircleCheck, RefreshCw, ShieldAlert, TriangleAlert } from "lucide-react";

// 상태 칩: 색 + 아이콘 + 단어. 범위 밖 거절·답변 불가는 정상 동작이라 회색(빨강 금지).
export const RESULT_CHIP = {
  pass: { label: "통과", cls: "ok", Icon: CircleCheck },
  retry_pass: { label: "재시도 후 통과", cls: "retry", Icon: RefreshCw },
  blocked: { label: "검증 차단", cls: "blocked", Icon: ShieldAlert },
  refused: { label: "범위 밖 거절", cls: "", Icon: Ban },
  failed: { label: "시스템 오류", cls: "failed", Icon: TriangleAlert },
};

export const ANSWER_CHIP = {
  answered: { label: "답변 완료", cls: "ok", Icon: CircleCheck },
  partial: { label: "부분 답변", cls: "partial", Icon: CircleAlert },
  refused: { label: "답변 불가", cls: "", Icon: Ban },
};
