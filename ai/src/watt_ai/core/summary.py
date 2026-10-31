"""임시 요약 문장(템플릿 요약 task 전 자리 채움). 숫자를 쓰지 않는다 — 요약 숫자 ⊂ figures 규칙을 깨지 않게.

템플릿 요약 task가 3문장 요약(figures 값의 표시 자릿수 인용, 질문 숫자 되풀이 금지, 거부 대안 문장)으로 바꾼다.
"""

from __future__ import annotations

from collections.abc import Sequence

_LEAD = {
    "answered": "요청한 수치를 제공 데이터 기준으로 계산했습니다.",
    "partial": "요청 가운데 일부만 제공 데이터 기준으로 계산할 수 있었습니다.",
    "refused": "요청한 항목이나 기간은 제공 데이터 기준으로 답할 수 없습니다.",
}
_CAVEAT = {
    "UNIT_CORRECTED_2025H1": "단위 보정 구간의 보정값을 썼습니다",
    "ZERO_OR_MISSING_DAYS": "발전량이 영이거나 빠진 날이 있습니다",
    "SHORT_HISTORY_FACILITY": "데이터 기간이 짧은 설비가 있습니다",
    "NO_IRRADIANCE_BEFORE_2024_03": "일사 자료가 없는 기간이 있습니다",
    "NO_WEATHER_2026": "해당 연도 기상 자료가 제공 데이터에 없습니다",
    "ESTIMATED_SETTLEMENT": "정산액은 실제 정산액이 아닌 추정치입니다",
    "CAPACITY_FACTOR_SIMPLE": "이용률은 등록 용량 기준 단순 계산입니다",
    "OUT_OF_SCOPE": "제공 데이터 범위 밖의 요청이 있습니다",
}
_DETAIL = "계산 값과 산식은 수치 항목에, 적용한 조건과 행 수는 근거 항목에 적었습니다."


def summarize(status: str, caveats: Sequence[str]) -> str:
    notes = [_CAVEAT[c] for c in caveats if c in _CAVEAT]
    third = ("데이터 한계: " + ", ".join(notes) + ".") if notes else "적용할 데이터 한계는 없습니다."
    return " ".join((_LEAD[status], _DETAIL, third))
