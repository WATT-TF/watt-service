"""기여 분석 요약 문장 — DEC-20261031-01 결정 5~7. 숫자는 figure 값을 표시 자릿수로 옮기기만 한다.

원인 설명이라 "추정"으로 쓰고, 기준(월평균 대비)과 결론을 문장에 밝힌다. 음수 몫은 숫자로 쓰지 않고 그 요인이 기준보다 낮았다고 쓴다.
"""

from __future__ import annotations

from datetime import date, timedelta

from watt_data.query.contribution import Contribution

from .summary_format import korean_period, quantity

GENERATION, SMP = "발전량", "SMP"
_REASONS = {
    "not_derivable": "기간 도중 설비 구성이 바뀌어 기여를 나누지 않았습니다.",
    "months_differ": "월 구성이 달라 기여를 계산하지 않았습니다.",
    "invalid_value": "값이 영 이하인 달이 있어 기여를 나눌 수 없습니다.",
    "no_change": "최고 달이 기준과 같아 기여를 나눌 수 없습니다.",
}
CAPACITY_NOTE = "기간 중 일부 설비의 등록 용량이 바뀌었습니다"


def reason_sentence(analysis: Contribution | None) -> str | None:
    return _REASONS[analysis.reason] if analysis and analysis.reason else None


def conclusion_sentence(analysis: Contribution | None) -> str | None:
    """몫을 다 냈을 때의 결론. 아니면 None."""
    if analysis is None or analysis.reason is not None or analysis.month is None:
        return None
    shares = {
        name: row.value
        for row in analysis.values
        for name in (GENERATION, SMP)
        if row.label.startswith(f"{name} 몫(") and row.value is not None
    }
    if len(shares) != 2:
        return None
    year, month = (int(part) for part in analysis.month.split("-"))
    following = date(year + month // 12, month % 12 + 1, 1)
    when = korean_period(date(year, month, 1), following - timedelta(days=1))
    main, other = (GENERATION, SMP) if shares[GENERATION] >= shares[SMP] else (SMP, GENERATION)
    head = f"월평균 대비 로그 분해 기준으로 {when} 추정 정산액이 높은 데에는 {main}이 더 기여한 것으로 추정합니다"
    if shares[other] < 0:
        return f"{head}({main} 몫 {quantity(shares[main], '%')}, {other}은 기준보다 낮았습니다)."
    return f"{head}({GENERATION} 몫 {quantity(shares[GENERATION], '%')}, {SMP} 몫 {quantity(shares[SMP], '%')})."
