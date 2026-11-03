"""서술 숫자 가림·복원(`core.narration`). 합성 문장만 쓴다."""

from __future__ import annotations

import re

import pytest

from watt_ai.core.narration import mask, restore
from watt_ai.core.summary import MAX_SUMMARY_CHARS

DRAFT = "2025년 1월 BR-PV01 발전량 합계 1,234.5 kWh입니다."
ROOM = MAX_SUMMARY_CHARS


def test_mask_hides_quantities_with_units():
    masked = mask(DRAFT)
    assert masked.spans == ("2025년 1월 BR-PV01", "1,234.5 kWh")
    assert masked.text == "[[1]] 발전량 합계 [[2]]입니다."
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


@pytest.mark.parametrize(
    ("text", "masked", "spans"),
    [
        ("2024-03-01~2024-03-31 합계 10 kWh입니다.", "[[1]] 합계 [[2]]입니다.", ("2024-03-01~2024-03-31", "10 kWh")),
        ("합계 10 kWh, BR-PV01 5 kWh입니다.", "합계 [[1]], [[2]]입니다.", ("10 kWh", "BR-PV01 5 kWh")),
    ],
)
def test_mask_joins_spans_separated_only_by_space_or_tilde(text, masked, spans):
    assert (mask(text).text, mask(text).spans) == (masked, spans)


def test_restore_puts_original_strings_back():
    restored = restore("[[1]] 발전량 합계는 [[2]]입니다.", mask(DRAFT), ROOM)
    assert restored.text == "2025년 1월 BR-PV01 발전량 합계는 1,234.5 kWh입니다."


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("[[1]] 발전량은 [[2]]로 약 12 늘었습니다.", "stray_digit"),
        ("[[1]] 발전량은 [[2]]로 １２ 늘었습니다.", "stray_digit"),
        ("[[1]] 발전량은 [[2]]로 ① 기준입니다.", "stray_digit"),
        ("[[1]] 발전량 합계 −[[2]]입니다.", "stray_symbol"),
        ("[[1]] 발전량 합계 ±[[2]]입니다.", "stray_symbol"),
        ("[[1]] 발전량 합계 ▲[[2]]입니다.", "stray_symbol"),
        ("[[1]] 발전량 합계 [[2]]％입니다.", "stray_symbol"),
        ("[[1]] 발전량 합계 二倍 [[2]]입니다.", "stray_symbol"),
        ("[[1]] 발전량 합계는 (약) [[2]]입니다.", "stray_symbol"),
        ("[[1]] 발전량은 [[2]]로 전월의 두 배입니다.", "number_word"),
        ("[[1]] 발전량은 [[2]]로 절반 수준입니다.", "number_word"),
        ("[[1]] 발전량은 [[2]]로 삼십 퍼센트 늘었습니다.", "number_word"),
        ("[[1]] 발전량 합계입니다.", "dropped_placeholder"),
        ("[[1]] [[2]] [[3]]", "unknown_placeholder"),
        ("[[2]]인 [[1]] 발전량 합계입니다.", "reordered"),
        ("[[1]] 발전량은 [[2]], 다시 말해 [[2]]입니다.", "reordered"),
        ("[[1]] 발전량은 [[2]][[2]]입니다.", "reordered"),
        ("[[1]][[2]] 발전량 합계입니다.", "glued"),
        ("[[1]] 발전량은 가장 많은 [[2]]입니다.", "claim_word"),
        ("[[1]] 발전량은 일사 영향으로 [[2]]입니다.", "claim_word"),
        ("[[1]] 합계 [[2]]입니다.", "relabeled"),
        ("[[1]] 설비 발전량 합계 [[2]]입니다.", "relabeled"),
        ("[[1]], 발전량 합계 [[2]]입니다.", "relabeled"),
        ("[[1]] 발전량 합계두배는 [[2]]입니다.", "relabeled"),  # 꼬리는 조사·어미 목록만
        ("[[1]] 발전량 합계이상 [[2]]입니다.", "claim_word"),
        ("[[1]] 합계 발전량 [[2]]입니다.", "relabeled"),  # 구간 안 순서
        ("[[1]] 발전량 합계 발전량 [[2]]입니다.", "relabeled"),  # 같은 이름 두 번
        ("[[1]]. 발전량 합계는 [[2]]입니다.", "relabeled"),  # 문장을 나눔
        ("[[1]] 발전량 합계는 각각 [[2]]입니다.", "relabeled"),  # 수량·범위 뜻의 말
        ("[[1]] 발전량 합계도 [[2]]입니다.", "relabeled"),
    ],
)
def test_restore_rejects(reply, reason):
    result = restore(reply, mask(DRAFT), ROOM)
    assert (result.text, result.reason) == (None, reason)


def test_restore_allows_glue_that_was_in_template():
    masked = mask("비 10 kWh/20 kWh입니다.")
    assert masked.text == "비 [[1]]/[[2]]입니다."
    assert restore("비는 [[1]]/[[2]]입니다.", masked, ROOM).text == "비는 10 kWh/20 kWh입니다."


def test_restore_strips_thinking_and_rejects_empty_or_long():
    masked = mask("값이 없습니다.")
    assert restore("<think>생각</think>  값이 없습니다. ", masked, ROOM).text == "값이 없습니다."
    assert restore("<think>생각</think>", masked, ROOM).reason == "empty"
    assert restore("값이 없습니다.", masked, 5).reason == "too_long"


def test_claim_word_kept_from_template_is_allowed():
    masked = mask("2025년 1월 발전량 최고일 10 kWh입니다.")
    assert restore("[[1]] 발전량 최고일은 [[2]]입니다.", masked, ROOM).reason is None
    assert restore("[[1]] 발전량은 [[2]]입니다.", masked, ROOM).reason == "claim_word"


PAIRS = "[[1]] 발전량 기간 합계 [[2]], 일 평균 [[3]], [[4]]입니다."
PAIRS_DRAFT = "BR-PV02 발전량 기간 합계 10 kWh, 일 평균 1 kWh, BR-PV01 5 kWh입니다."


def test_labels_may_take_particles_and_connectives():
    masked = mask(PAIRS_DRAFT)
    assert restore("[[1]] 발전량 기간 합계는 [[2]]이며, 일 평균은 [[3]], [[4]]입니다.", masked, ROOM).reason is None
    assert restore("[[1]] 발전량 기간 합계는 [[2]]이었고, 일 평균 [[3]], [[4]]이었습니다.", masked, ROOM).reason is None


def test_final_period_is_optional_but_symbols_keep_their_places():
    masked = mask("발전량 절대차(BR-PV01 > BR-PV02) 10 kWh입니다.")
    assert masked.text == "발전량 절대차([[1]] > [[2]]) [[3]]입니다."
    assert restore("발전량 절대차([[1]] > [[2]])는 [[3]]입니다", masked, ROOM).reason is None
    for reply in (
        "발전량 절대차([[1]] [[2]]) [[3]]입니다.",  # 기호를 지움
        "발전량 절대차([[1]] [[2]]) >[[3]]입니다.",  # 기호를 옮김
        "발전량 절대차([[1]] > [[2]]) > [[3]]입니다.",  # 기호를 더 씀
    ):
        assert restore(reply, masked, ROOM).reason == "relabeled"


def test_motion_particle_after_value_is_rejected_unless_in_template():
    masked = mask(PAIRS_DRAFT)
    reply = "[[1]] 발전량 기간 합계는 [[2]]에서, 일 평균은 [[3]]로, [[4]]입니다."
    assert restore(reply, masked, ROOM).reason == "relabeled"


@pytest.mark.parametrize(
    "reply",
    [
        "[[1]] 발전량 기간 합계 [[2]] 일 평균, [[3]], [[4]]입니다.",  # 쉼표가 값 앞으로 밀림
        "[[1]] 발전량 기간 합계 [[2]], 일 평균 [[3]] [[4]]입니다.",  # 값 사이 쉼표가 빠짐
        "[[1]] 발전량 기간 합계 [[2]], 일 [[3]], 평균 [[4]]입니다.",  # 항목 이름이 다음 구간으로 밀림
        "[[1]] 발전량 기간 합계 [[2]], 일 평균 이용률 [[3]], [[4]]입니다.",  # 없던 항목 이름
    ],
)
def test_label_shift_or_comma_shift_is_rejected(reply):
    masked = mask(PAIRS_DRAFT)
    assert masked.text == PAIRS
    assert restore(reply, masked, ROOM).reason == "relabeled"
