"""보고서 고정 문구 — 회사 문서 규칙을 따른 표현만 둔다. 문구는 이 파일에서만 정한다.

근거(회사 문서):
- 제공 README_데이터사전: 38행 추정정산액 "추정" 필수, 42~53행 caveat 적용 조건, 52행 원인 불명, 60~66행 계산 관례.
- 11 산출물 권리·공개 가이드라인 3절(쓰지 말 것 → 대신 쓸 표현): "실제 정산액·발전 수익" → "추정 정산액(주간 SMP 기준 근사)",
  "고장 탐지·이상 원인 진단" → "효율 저하일 탐지(원인 미확인)", "1,000배 틀린 데이터" → "2025년 상반기 단위 불일치 구간 보정",
  "실시간 모니터링" → "과거 일별 데이터 분석", 권장 출처 문구.
- 12 도메인 용어집: "평균"은 어떤 평균인지 밝힌다(5절), REC는 범위 밖, 기온·효율 관계는 제공 데이터에서 증명되지 않음.
팀 확정 문구는 v2.1 보완 9-3절(어채은 11/01)이다. 문구에 실제 값(발전량·정산액)을 넣지 않는다.
"""

from __future__ import annotations

from datetime import date

ATTRIBUTION = (
    "본 프로젝트는 한국중부발전·기상청·한국전력거래소가 공개한 데이터를 활용하여, "
    "㈜에임위드의 멘토링으로 수행한 경기AI멤버십 채용연계교육 PoC입니다."
)
SETTLEMENT_LABEL = "추정 정산액"
SETTLEMENT_NOTE = "주간 SMP 기준 근사"
SETTLEMENT_FULL = "추정 정산액(주간 SMP 기준 근사)"

# 평균 종류(용어집 5절, README 61·63·64행)
NOTE_DAILY_MEAN = "날짜별 설비 합계의 평균"
NOTE_CF_MEAN = "설비-일 단순평균"
SMP_WEEKLY_LABEL = "SMP 주간평균(06~18시) · 주 평균(날짜별 단순평균)"

# caveat 문구. 코드 적용 여부는 limits.py가 README 적용 조건으로 판정한다
CAVEAT_TEXT = {
    "UNIT_CORRECTED_2025H1": "2025-01-01~2025-06-30 발전량은 2025년 상반기 단위 불일치 구간 보정값(원본 ÷1,000)입니다.",
    "NO_IRRADIANCE_BEFORE_2024_03": "일사는 2024-03-07부터 관측값이 있습니다. 그 이전은 관측 전입니다.",
    "NO_WEATHER_2026": "기상 자료는 2025-12-31까지만 제공됩니다.",
    "ESTIMATED_SETTLEMENT": (
        "추정 정산액은 일별 발전량 × 일별 SMP 주간평균(06~18시)의 합이며, 실제 정산과 다른 근사치입니다."
    ),
    "CAPACITY_FACTOR_SIMPLE": (
        "이용률 = 발전량 ÷ 설비용량 ÷ 24이며, 방위·경사·인버터 손실을 반영하지 않습니다. 평균 이용률은 설비-일 단순평균입니다."
    ),
    "ZERO_OR_MISSING_DAYS": (
        "계산에 쓴 기간에 발전량 0 기록 또는 행이 없는 날이 있습니다. "
        "행이 없는 날은 보간하지 않았고, 원인은 제공 데이터에서 확인할 수 없습니다."
    ),
}


def short_history_text(first_days: dict[str, date]) -> str:
    """`SHORT_HISTORY_FACILITY` 문구. 설비와 첫 기록일은 데이터에서 받는다(설비 ID를 고정하지 않는다)."""
    by_day: dict[date, list[str]] = {}
    for facility_id, day in sorted(first_days.items()):
        by_day.setdefault(day, []).append(facility_id)
    parts = [f"{'·'.join(ids)}은 {day.isoformat()}부터" for day, ids in sorted(by_day.items())]
    return ", ".join(parts) + " 기록이 있습니다."


FIXED_LIMITS = (
    "추정 정산액(주간 SMP 기준 근사)은 실제 정산과 다른 근사치입니다.",
    "설비 고장 이력·정비 기록·실제 정산 실적은 제공 데이터에 없습니다.",
    "행이 없는 날은 보간하지 않으며, 0 기록과 구분합니다.",
    "원인은 판정하지 않습니다(과거 일별 데이터 분석).",
)
WEATHER_LIMIT = "기상은 보령 ASOS 관측소 값이며 현장 측정값이 아닙니다."
ROUNDING_NOTE = "표시값 반올림으로 합계와 다를 수 있습니다."
LOW_DAYS_NOTE = "발전량이 낮은 일자는 전체 설비 합계 기준 하위 3일이며, 이상 판정이 아닙니다."
PARTIAL_WEATHER_NOTE = "일부 시간 관측이 빠진 날은 일사를 결측으로 두었습니다(제공 데이터 정제 규칙)."
CHECK_NOTE = "각 항목은 서로 겹칠 수 있어 합산하지 않습니다."
REVIEW_BOX_TITLE = "회의 후 확인 사항(인쇄용 · 앱에 저장하지 않음)"
NO_CAUSE = "원인은 제공 데이터에서 확인할 수 없습니다."

# 효율 저하일(11 3절 대체 표현). 미적용과 0건을 구분한다(v2 2-5)
LOW_EFF_NAME = "효율 저하일 탐지(원인 미확인)"
# 판정하지 못한 사유(evidence.low_efficiency 사유 코드) → 표시 문구
LOW_EFF_REASONS = {
    "no_weather": "기상 자료 없음",
    "not_clear_day": "맑은 날(전운량 2 이하·강수 0) 없음",
    "no_irradiance": "일사 자료 없음",
    "no_capacity": "설비용량 기록 없음",
    "zero_generation": "발전량 0 기록만 있음",
    "generation_missing": "발전량 값 없음",
    "few_comparison_days": "직전 60일 맑은 날 비교일 부족",
    "baseline_nonpositive": "비교 기준값 없음",
}

# 알림 유형 표시 이름과 등급. SOURCE_MISMATCH(일별 실적 API 대조)는 외부 데이터라 받지 않는다(어채은 결정 11/01)
ALERT_TYPES = {
    "MISSING_ROW": ("발전량 행 누락", "확인 요청"),
    "ZERO_GEN": ("발전량 0 기록", "확인 요청"),
    "LOW_EFFICIENCY": (LOW_EFF_NAME, "확인 요청"),
    "UNIT_CORRECTED": ("2025년 상반기 단위 불일치 구간 보정", "정보"),
    "CAPACITY_CHANGE": ("설비용량 기록값 변경", "정보"),
}

SOURCE_USES = {
    "00": "설비 이름·본부",
    "01": "발전량·용량·이용률(단위 보정 완료)",
    "02": "일사·강수(보령 관측소)",
    "03": "SMP 주간평균(06~18시)",
    "04": "추정정산액 행별 대조",
}

# ---------- 월간(v2 2-3·2-7, v2.1 2-3·9-3) ----------
SMP_MONTHLY_LABEL = "SMP 주간평균(06~18시) · 월평균(날짜별 단순평균)"
SMP_MONTHLY_KPI = "SMP 주간평균의 월평균"
NOTE_SMP_MEAN = "날짜별 단순평균"
UNIT_PRICE_LABEL = "추정 정산단가"  # 멘토 확인(11/02) 결과에 따라 이 한 곳만 바꾼다
UNIT_PRICE_NOTE = (
    "추정 정산단가 = Σ(일별 발전량 × 일별 SMP 주간평균) ÷ Σ(일별 발전량)이며, 분자와 분모는 같은 행을 씁니다. "
    '월 정산액을 "월 발전량 × 월 평균 SMP"로 계산하지 않습니다. 추정 정산액(주간 SMP 기준 근사)은 '
    "실제 정산(시간별 발전량 × 시간별 가격, 기타 요금)과 다른 근사치입니다."
)
RELATION_TAIL = "세 지표의 산술 관계이며, 원인별 기여율이 아닙니다."
MONTHLY_DAILY_MEAN_NOTE = "일평균 발전량은 날짜별 설비 합계의 평균이며, 누락 영향을 보정한 값이 아닙니다."
MONTHLY_REVIEW_BOX_TITLE = "경영진 확인·결정 요청(인쇄용 · 담당자 기입 · 앱에 저장하지 않음)"
