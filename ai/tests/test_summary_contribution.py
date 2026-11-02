"""기여 분석 요약 문장(`core.summary_contribution`). DEC-20261031-01 결정 5·6."""

from __future__ import annotations

from watt_ai.core.summary_contribution import conclusion_sentence, reason_sentence
from watt_data.query.common import ValueRow
from watt_data.query.contribution import Contribution


def analysis(generation: float, smp: float, reason: str | None = None) -> Contribution:
    rows = (
        ValueRow("발전량 몫(2099-03)", generation, "%", "f"),
        ValueRow("SMP 몫(2099-03)", smp, "%", "f"),
    )
    return Contribution("2099-03", () if reason else rows, reason, False)


def test_conclusion_names_basis_and_larger_factor_as_estimate():
    text = conclusion_sentence(analysis(70.0, 30.0))
    assert text and "월평균 대비" in text and "발전량이 더 기여" in text and "추정" in text
    assert "2099년 3월" in text and "70.0%" in text and "30.0%" in text


def test_negative_share_is_described_without_the_number():
    text = conclusion_sentence(analysis(-16.0, 116.0))
    assert text and "SMP이 더 기여" in text and "발전량은 기준보다 낮았습니다" in text and "-16" not in text


def test_no_conclusion_without_shares_and_reason_is_stated():
    assert conclusion_sentence(analysis(0, 0, "months_differ")) is None
    assert "월 구성" in (reason_sentence(analysis(0, 0, "months_differ")) or "")
    assert reason_sentence(None) is None
