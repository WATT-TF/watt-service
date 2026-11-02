"""실행 후 "N기" 판정. 합성 마스터만 쓴다."""

from __future__ import annotations

from types import SimpleNamespace

from watt_ai.core.count_check import CountCheck

ROWS = [
    {"설비ID": "XB-PV01", "발전설비명_원본": "나래1", "사업현황_사업명": "나래 #1 태양광", "발전본부": "나래본부"},
    {"설비ID": "XB-PV02", "발전설비명_원본": "나래2", "사업현황_사업명": "나래 #2 태양광", "발전본부": "나래본부"},
]
FRAMES = SimpleNamespace(master=ROWS)
QUESTION = "나래본부 태양광 2기의 2025년 발전량 합계"


def test_reports_facilities_no_call_computed():
    assert CountCheck()(QUESTION, [("XB-PV02",), ()], FRAMES) == ("XB-PV01",)


def test_all_computed_or_no_facility_calls_pass():
    check = CountCheck()
    assert check(QUESTION, [("XB-PV01", "XB-PV02"), ()], FRAMES) == ()
    assert check(QUESTION, [(), ()], FRAMES) == ()


def test_question_without_count_is_not_checked():
    assert CountCheck()("나래본부 태양광 발전량", [("XB-PV02",)], FRAMES) == ()


def test_narrowed_question_is_not_checked():
    assert CountCheck()("나래본부 2기 중 #2의 발전량", [("XB-PV02",)], FRAMES) == ()
    assert CountCheck()("나래본부 2기 중 수상형 발전량", [("XB-PV02",)], FRAMES) == ()
