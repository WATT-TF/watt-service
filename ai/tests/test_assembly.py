"""답 조립(`core.assembly`) — source_ref 재배치, 설비·기간 채우기, 중복 제거, 일수 행 규칙. 합성 결과만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

from watt_ai.core.assembly import assemble, call_figures
from watt_data.query.common import ValueRow
from watt_data.query.records import DayCount


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


fx = _fakes()
JAN = {"start_date": "2025-01-01", "end_date": "2025-01-31"}


@pytest.fixture
def frames(tmp_path):
    return fx.synthetic_frames(tmp_path, [f"2025-01-{d:02d}" for d in range(1, 32)])


def test_source_ref_is_offset_by_previous_evidence_and_uses_row_index(frames):
    two = (fx.evidence(), fx.evidence(fx.SMP_FILE, "2025-01-01<=일자<=2025-01-31"))
    first = fx.result([fx.total(1.0)], two)
    second = fx.result([fx.RefRow("값", 2.0, "kWh", "f", evidence=1)], two)
    answer = assemble(
        [fx.executed("get_settlement", JAN, first), fx.executed("x", JAN, second)], fx.judgement(), frames
    )
    refs = [f["source_ref"] for f in answer.figures]
    assert refs == [0, 3]  # 첫 호출 0번(주 근거), 둘째 호출 = 앞 2줄 + 도구 안 1번
    assert len(answer.evidence) == 4


def test_total_without_row_index_points_to_primary_evidence_not_smp_line():
    """정산액처럼 근거가 01·03 두 줄이면 합계는 01 줄을 가리킨다(M2)."""
    res = fx.result([fx.total(5.0, "원")], (fx.evidence(), fx.evidence(fx.SMP_FILE, "2025-01-01<=일자<=2025-01-31")))
    (figure,) = call_figures(res, 0)
    assert figure.source_ref == 0


def test_single_used_facility_fills_facility_and_dedups_rank_row(frames):
    rows = [fx.total(100.0), ValueRow("BR-PV01", 100.0 + 1e-11, "kWh", "by", "BR-PV01", rank=1)]
    answer = assemble([fx.executed("get_generation", JAN, fx.result(rows))], fx.judgement(), frames)
    assert len(answer.figures) == 1
    assert answer.figures[0]["facility_id"] == "BR-PV01"


def test_group_total_keeps_facility_null_and_period_from_usage():
    row = ValueRow("기간 합계", 7.0, "kWh", "sum")
    res = fx.result([row], used=("BR-PV01", "BR-PV03"))
    (figure,) = call_figures(res, 0)
    assert figure.facility_id is None
    assert (figure.period_start, figure.period_end) == (date(2025, 1, 1), date(2025, 1, 31))


def test_date_value_tools_do_not_get_a_facility():
    res = fx.result([fx.total(3.0, "원/kWh")], used=(), facility_tool=False)
    assert call_figures(res, 0)[0].facility_id is None


def test_diagnostics_and_null_values_are_not_figures():
    res = fx.result([fx.total(1.0), ValueRow("없음", None, "kWh", "f")], diagnostics=[ValueRow("배율", 9.0, "배", "f")])
    assert [f.name for f in call_figures(res, 0)] == ["기간 합계"]


def test_day_counts_replace_day_rows_and_keep_zero_matched():
    counts = (
        DayCount("judged", "판단일", 30, "count", 0),
        DayCount("matched", "만족일", 0, "count", 0),
        DayCount("unknown", "결측일", 0, "count", 0),
    )
    rows = [fx.total(4.0), ValueRow("만족일", 0.0, "일", "count")]
    figures = call_figures(fx.result(rows, day_counts=counts), 0)
    names = [f.name for f in figures]
    assert names == ["기간 합계", "판단일", "만족일"]  # 단위 `일` 값 행 대신 day_counts, unknown 0만 뺀다
    assert all(f.facility_id is None for f in figures if f.unit == "일")


def test_nonzero_unknown_days_are_kept():
    counts = (DayCount("unknown", "결측일", 2, "count", 0),)
    assert [f.value for f in call_figures(fx.result([], day_counts=counts), 0)] == [2.0]


@pytest.mark.parametrize(("candidate", "matched"), [(0, 0), (23, 23)])
def test_matched_count_survives_assembly_even_when_equal_to_candidate(frames, candidate, matched):
    # 일수 figure는 값·기간이 같아도 뜻이 달라 중복 제거하지 않는다(v0.5: judged·matched는 0이어도 반드시)
    counts = (
        DayCount("candidate", "계산한 날 수", candidate, "count", 0),
        DayCount("judged", "조건 값이 있는 일수", 31, "count", 0),
        DayCount("matched", "조건 만족 일수", matched, "count", 0),
    )
    res = fx.result([fx.total(0.0)], day_counts=counts)
    answer = assemble([fx.executed("get_conditional_summary", JAN, res)], fx.judgement(), frames)
    names = [f["name"] for f in answer.figures]
    assert names == ["기간 합계", "계산한 날 수", "조건 값이 있는 일수", "조건 만족 일수"]


def test_bad_row_evidence_index_is_an_error():
    # 값 행 인덱스는 ToolResult를 만들 때 data가 검사한다(만드는 줄을 raises 안에 둔다)
    with pytest.raises(ValueError):
        call_figures(fx.result([fx.RefRow("값", 1.0, "kWh", "f", evidence=5)]), 0)


def test_bad_count_evidence_index_is_an_error():
    # 일수 행 인덱스는 만들 때 검사하지 않으므로 조립(`_local_ref`)이 막는다
    res = fx.result([], day_counts=(DayCount("judged", "조건 값이 있는 일수", 3, "count", 5),))
    with pytest.raises(ValueError):
        call_figures(res, 0)


def test_status_and_caveats_come_from_judgement(frames):
    res = fx.result([fx.total(1.0)])
    judgement = fx.judgement("partial", ("ZERO_OR_MISSING_DAYS",))
    answer = assemble([fx.executed("get_generation", JAN, res)], judgement, frames)
    assert (answer.status, answer.caveats) == ("partial", ("ZERO_OR_MISSING_DAYS",))


def test_refused_answer_drops_day_count_figures(frames):
    # 설비 데이터 기간 밖 조건 순위: 판정은 refused인데 일수(계산 0일·조건 만족일)가 남으면 06 일관성에서 막힌다
    counts = (
        DayCount("candidate", "계산한 날 수", 0, "count", 0),
        DayCount("matched", "조건 만족 일수", 31, "count", 0),
    )
    res = fx.result([], day_counts=counts)
    answer = assemble([fx.executed("get_daily_ranking", JAN, res)], fx.judgement("refused"), frames)
    assert (answer.status, answer.figures) == ("refused", ())
    assert answer.evidence  # 근거는 남긴다


def test_no_status_is_not_assembled(frames):
    with pytest.raises(ValueError):
        assemble([fx.executed("get_generation", JAN, fx.result([fx.total(1.0)]))], fx.judgement(None), frames)
