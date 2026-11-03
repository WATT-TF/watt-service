"""서술 숫자 가림·복원(`core.narration`). 합성 문장만 쓴다."""

from __future__ import annotations

import re

from watt_ai.core.narration import mask, restore
from watt_ai.core.summary import MAX_SUMMARY_CHARS

DRAFT = "2025년 1월 BR-PV01 발전량 합계 1,234.5 kWh입니다. 데이터 한계: 단위 보정 구간의 보정값을 썼습니다."


def test_mask_hides_every_digit_and_keeps_facility_id_whole():
    masked = mask(DRAFT)
    assert masked.spans == ("2025", "1", "BR-PV01", "1,234.5")
    assert not re.search(r"\d", re.sub(r"\[\[\d+\]\]", "", masked.text))
    assert "[[3]] 발전량" in masked.text


def test_mask_keeps_iso_date_as_one_span():
    assert mask("2024-03-01부터 ~ 2024-03-31").spans == ("2024-03-01", "2024-03-31")


def test_restore_puts_original_strings_back_in_new_order():
    masked = mask(DRAFT)
    reply = "[[3]] 설비의 [[1]]년 [[2]]월 발전량은 모두 [[4]] kWh입니다. 단위 보정 구간은 보정값을 썼습니다."
    restored = restore(reply, masked)
    assert (
        restored.text
        == "BR-PV01 설비의 2025년 1월 발전량은 모두 1,234.5 kWh입니다. 단위 보정 구간은 보정값을 썼습니다."
    )


def test_restore_rejects_number_written_by_model():
    masked = mask(DRAFT)
    assert restore("[[1]]년 [[2]]월 [[3]] 발전량은 [[4]] kWh로 약 12% 늘었습니다.", masked).reason == "stray_digit"


def test_restore_rejects_dropped_and_unknown_placeholders():
    masked = mask(DRAFT)
    assert restore("[[1]]년 [[2]]월 발전량은 [[4]] kWh입니다.", masked).reason == "dropped_placeholder"
    assert restore("[[1]] [[2]] [[3]] [[4]] [[5]]", masked).reason == "unknown_placeholder"


def test_restore_strips_thinking_and_rejects_empty_or_long():
    masked = mask("값이 없습니다.")
    assert restore("<think>생각</think>  값이 없습니다. ", masked).text == "값이 없습니다."
    assert restore("<think>생각</think>", masked).reason == "empty"
    assert restore("가" * (MAX_SUMMARY_CHARS + 1), masked).reason == "too_long"
