"""서술 숫자 가림·복원(`core.narration`). 합성 문장만 쓴다."""

from __future__ import annotations

import re

import pytest

from watt_ai.core.narration import mask, restore
from watt_ai.core.summary import MAX_SUMMARY_CHARS

DRAFT = "2025년 1월 BR-PV01 발전량 합계 1,234.5 kWh입니다. 데이터 한계: 단위 보정 구간의 보정값을 썼습니다."
TAIL = "데이터 한계: 단위 보정 구간의 보정값을 썼습니다."


def test_mask_hides_quantities_with_units_and_keeps_limits_out():
    masked = mask(DRAFT)
    assert masked.spans == ("2025년", "1월", "BR-PV01", "1,234.5 kWh")
    assert masked.text == "[[1]] [[2]] [[3]] 발전량 합계 [[4]]입니다."
    assert masked.tail == TAIL
    assert not re.search(r"\d", re.sub(r"\[\[\d+\]\]", "", masked.text))


@pytest.mark.parametrize(
    ("text", "spans"),
    [
        ("2024-03-01부터 2024-03-31까지", ("2024-03-01", "2024-03-31")),
        ("비율 -12.3%, 정산 1.2억 원, 효율 0.123 kWh/kW/MJ, 30일", ("-12.3%", "1.2억 원", "0.123 kWh/kW/MJ", "30일")),
        ("용량 500 kW, 발전 500 kWh", ("500 kW", "500 kWh")),
    ],
)
def test_mask_keeps_sign_scale_and_unit_in_one_span(text, spans):
    assert mask(text).spans == spans


def test_restore_puts_original_strings_back_and_appends_limits():
    masked = mask(DRAFT)
    restored = restore("[[1]] [[2]] [[3]] 설비의 발전량은 모두 [[4]]입니다.", masked)
    assert restored.text == f"2025년 1월 BR-PV01 설비의 발전량은 모두 1,234.5 kWh입니다. {TAIL}"


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 약 12 늘었습니다.", "stray_digit"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 １２ 늘었습니다.", "stray_digit"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 ① 기준입니다.", "stray_digit"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 전월의 두 배입니다.", "number_word"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 절반 수준입니다.", "number_word"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]]로 삼십 퍼센트 늘었습니다.", "number_word"),
        ("[[1]] [[2]] 발전량은 [[4]]입니다.", "dropped_placeholder"),
        ("[[1]] [[2]] [[3]] [[4]] [[5]]", "unknown_placeholder"),
        ("[[3]] 설비의 [[1]] [[2]] 발전량은 [[4]]입니다.", "reordered"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]], 다시 말해 [[4]]입니다.", "reordered"),
        ("[[1]] [[2]] [[3]] 발전량은 [[4]][[4]]입니다.", "reordered"),
        ("[[1]][[2]] [[3]] 발전량은 [[4]]입니다.", "glued"),
    ],
)
def test_restore_rejects(reply, reason):
    result = restore(reply, mask(DRAFT))
    assert (result.text, result.reason) == (None, reason)


def test_restore_allows_glue_that_was_in_template():
    masked = mask("2024-03-01~2024-03-31 합계 10 kWh입니다.")
    assert (
        restore("[[1]]~[[2]] 기간 합계는 [[3]]입니다.", masked).text
        == "2024-03-01~2024-03-31 기간 합계는 10 kWh입니다."
    )


def test_restore_strips_thinking_and_rejects_empty_or_long():
    masked = mask("값이 없습니다.")
    assert restore("<think>생각</think>  값이 없습니다. ", masked).text == "값이 없습니다."
    assert restore("<think>생각</think>", masked).reason == "empty"
    assert restore("가" * (MAX_SUMMARY_CHARS + 1), masked).reason == "too_long"
