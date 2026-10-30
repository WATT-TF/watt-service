"""조건부 근거·일수·전부 누락 caveat (조건부 근거 합의 2026-10-29): 순위·조건부 집계·판정기 (합성 + 실제 데이터).

- 근거 `row_count` = 그 filter가 선택하는 원천 행 수, 조건 근거 두 줄, 0행 줄 유지
- `usage.day_counts` 형태·근거 인덱스·불변식(candidate ≤ matched ≤ judged, judged + unknown = 달력일)
- figures 계약 전제: 출력·순위 지표에 `일` 단위가 없고 집계에 count가 없다
- 값을 하나도 못 냈고 발전량 누락이 있으면 `ZERO_OR_MISSING_DAYS`

합성 데이터만 쓴다(공개 질문 원문·ID·정답값 없음).
"""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import metrics as m
from watt_data.query import registry
from watt_data.query.common import ToolResult
from watt_data.query.judgement import CallRecord, judge

TEMP, IRR, SMP_COL = "평균기온_C", "일사합_MJm2", "SMP_주간평균_07to18"
BOTH = ["XA-PV01", "XB-PV01"]
WARM = {"condition_metric": "평균기온", "operator": ">=", "threshold": 20}
KEYS = ["candidate", "judged", "matched", "unknown", "outside_span"]


def _call(frames, tool, **args):
    result = registry.call(tool, {"start_date": "2024-07-01", "end_date": "2024-07-05", **args}, frames)
    assert isinstance(result, ToolResult), result
    return result


def _counts(result):
    return result.usage.to_dict()["day_counts"]


def _judge(frames, tool, **args):
    full = {"start_date": "2024-07-01", "end_date": "2024-07-05", **args}
    return judge([CallRecord(tool, full, registry.call(tool, full, frames))], frames)


@pytest.fixture
def frames(make_frames, gen_row, weather_row, smp_row):
    """07-01~05. 기온 25·25·10·25·빈 값 → 만족 01·02·04, 값 있음 4일. XB-PV01은 07-02 행이 없다."""
    gen = [gen_row("XA-PV01", f"2024-07-0{d}", str(d)) for d in range(1, 6)]
    gen += [gen_row("XB-PV01", f"2024-07-0{d}", "2") for d in (1, 3, 4, 5)]
    gen += [gen_row(f, day, "1") for f in BOTH for day in ("2023-11-01", "2026-08-31")]  # 짧은 이력 설비가 아니게
    temps = {"1": "25", "2": "25", "3": "10", "4": "25", "5": ""}
    weather = [weather_row(f"2024-07-0{d}", {TEMP: t, IRR: "10"}) for d, t in temps.items()]
    smp = [smp_row(f"2024-07-0{d}", {SMP_COL: "100"}) for d in range(1, 6)]
    return make_frames(gen, smp, weather)


# ── 근거 행 수 ───────────────────────────────────────────────────────────


def test_target_evidence_counts_only_matched_day_rows(frames):
    result = _call(
        frames, "get_conditional_summary", target_metric="발전량", aggregation="sum", facility_ids=BOTH, **WARM
    )
    target, matched, judged = result.evidence
    # 만족일 01·02·04의 01 행: XA 3 + XB 2(07-02 행 없음) = 5. 근거는 filter가 고르는 행이라 07-02의 빈 자리는 세지 않는다
    assert target.row_count == 5 and target.filter.endswith("and 일자 ∈ 조건 만족일(02 평균기온_C >= 20)")
    assert (matched.row_count, judged.row_count) == (3, 4)


def test_without_condition_ranking_evidence_is_unchanged(frames):
    result = _call(frames, "get_daily_ranking", metric="발전량", facility_ids=BOTH)
    assert len(result.evidence) == 1 and "조건 만족일" not in result.evidence[0].filter
    assert result.evidence[0].row_count == 9  # 기간 안 두 설비의 행 전부
    assert list(_counts(result)) == ["candidate"]


def test_zero_row_lines_are_kept_when_nothing_is_found(frames):
    # 2026-01: 02에 행 자체가 없다(값이 빈 것이 아니라 행 없음). 근거 줄은 0행으로 남긴다
    result = _call(
        frames, "get_conditional_summary", target_metric="발전량", aggregation="mean",
        start_date="2026-01-01", end_date="2026-01-31", **WARM,
    )  # fmt: skip
    assert [(e.source_file[:2], e.row_count) for e in result.evidence] == [("01", 0), ("02", 0), ("02", 0)]
    counts = _counts(result)
    assert (counts["judged"]["value"], counts["unknown"]["value"]) == (0, 31)
    assert counts["unknown"]["formula"] == "31 − count(일자) where 평균기온_C 값 있음"  # 실제 달력일을 숫자로


# ── day_counts ───────────────────────────────────────────────────────────


def test_day_counts_shape_values_and_evidence_index(frames):
    result = _call(
        frames, "get_conditional_summary", target_metric="발전량", aggregation="sum", facility_ids=BOTH, **WARM
    )
    counts = _counts(result)
    assert list(counts) == KEYS
    assert all(
        set(c) == {"label", "value", "unit", "formula", "evidence"} and c["unit"] == "일" for c in counts.values()
    )
    # 합성 기상은 07-04가 기온의 마지막 값이라(07-05 빈 값) 제공 기간이 07-01~07-04다 → 07-05는 제공 기간 밖
    values = {"candidate": 3, "judged": 4, "matched": 3, "unknown": 1, "outside_span": 1}
    assert {k: c["value"] for k, c in counts.items()} == values
    assert counts["candidate"]["value"] == result.values[0].observed_days
    # 각 일수는 자기 근거 줄을 가리킨다: candidate → 대상, matched → 만족일 줄, judged·unknown·outside_span → 값 있는 날 줄
    assert [counts[k]["evidence"] for k in KEYS] == [0, 2, 1, 2, 2]
    assert counts["outside_span"]["label"] == "조건 지표 제공 기간 밖 일수"
    assert counts["outside_span"]["formula"] == "count(일자) where 일자 ∉ 2024-07-01~2024-07-04(평균기온_C 제공 기간)"
    assert counts["matched"]["value"] == result.evidence[1].row_count
    assert counts["judged"]["value"] == result.evidence[2].row_count
    assert counts["candidate"]["formula"].startswith("count(distinct 일자) where 하루 값 있음[")


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("get_conditional_summary", {"target_metric": "발전량", "aggregation": "max", "facility_ids": BOTH}),
        ("get_conditional_summary", {"target_metric": "이용률", "aggregation": "mean"}),
        ("get_conditional_summary", {"target_metric": "추정정산액", "aggregation": "sum"}),
        ("get_conditional_summary", {"target_metric": "SMP", "aggregation": "mean"}),
        ("get_daily_ranking", {"metric": "발전량", "facility_ids": BOTH}),
        ("get_daily_ranking", {"metric": "kwh_per_mj"}),
        ("get_daily_ranking", {"metric": "일사량"}),
    ],
)
@pytest.mark.parametrize("threshold", [-100, 20, 100])
def test_day_count_invariants(frames, tool, args, threshold):
    result = _call(frames, tool, **args, **{**WARM, "threshold": threshold})
    counts = {k: c["value"] for k, c in _counts(result).items()}
    assert counts["candidate"] <= counts["matched"] <= counts["judged"]
    assert counts["judged"] + counts["unknown"] == 5  # 교집합 달력일
    assert counts["outside_span"] <= counts["unknown"]
    if result.values and tool == "get_conditional_summary":
        assert counts["candidate"] == result.values[0].observed_days


def test_out_of_range_period_has_no_day_counts(frames):
    result = _call(frames, "get_daily_ranking", metric="발전량", start_date="2020-01-01", end_date="2020-01-31", **WARM)
    assert _counts(result) is None


def test_figures_contract_premise_no_day_unit_metric_or_count_aggregation():
    """day_counts가 있는 결과에서 `일` 단위 values 행은 일수 행뿐이라는 전제. 깨지면 제외 규칙을 바꿔야 한다."""
    assert not [x.name for x in (*m.OUTPUT_METRICS, *m.RANKING_METRICS) if x.unit == "일"]
    assert "count" not in m.AGGREGATIONS


# ── 전부 누락 caveat ──────────────────────────────────────────────────────


def test_all_missing_generation_gets_the_caveat_with_refused(make_frames, gen_row):
    # XA-PV01 데이터 기간은 넓지만 07-01~05 행이 전부 없다 → 값 없이 refused, 원인 코드가 붙는다
    frames = make_frames([gen_row("XA-PV01", day, "1") for day in ("2023-11-01", "2026-08-31")])
    judged = _judge(frames, "get_generation", facility_ids=["XA-PV01"])
    assert judged.status == "refused" and "ZERO_OR_MISSING_DAYS" in judged.caveats


def test_no_caveat_when_nothing_is_missing(frames, make_frames, gen_row, smp_row):
    # 데이터 시작 전 설비: 누락이 아니라 짧은 이력이다
    late = make_frames([gen_row("XA-PV02", d, "1") for d in ("2026-04-01", "2026-08-31")])
    early = _judge(late, "get_generation", facility_ids=["XA-PV02"])
    assert "ZERO_OR_MISSING_DAYS" not in early.caveats and "SHORT_HISTORY_FACILITY" in early.caveats
    # SMP만 없어 정산을 못 냄: 발전량은 빠지지 않았다
    no_price = make_frames([gen_row("XA-PV01", f"2024-07-0{d}", "1") for d in range(1, 6)])
    settled = _judge(no_price, "get_settlement", facility_ids=["XA-PV01"])
    assert settled.status == "refused" and "ZERO_OR_MISSING_DAYS" not in settled.caveats
    # 조건을 만족한 날이 없음: 계산 대상 날이 없어 누락으로 세지 않는다
    unmet = _judge(frames, "get_conditional_summary", target_metric="발전량", aggregation="sum", facility_ids=BOTH,
                   **{**WARM, "threshold": 100})  # fmt: skip
    assert "ZERO_OR_MISSING_DAYS" not in unmet.caveats


# ── 실제 데이터 ───────────────────────────────────────────────────────────


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_evidence_counts_day_counts_and_all_missing_caveat():
    from watt_data.query.frames import load_frames

    frames = load_frames()
    rain = {"condition_metric": "강수량", "operator": ">=", "threshold": 20}
    args = {"target_metric": "발전량", "aggregation": "mean", "start_date": "2025-01", "end_date": "2025-12", **rain}
    result = registry.call("get_conditional_summary", args, frames)
    assert [(e.source_file[:2], e.row_count) for e in result.evidence] == [("01", 138), ("02", 23), ("02", 365)]
    assert {k: c["value"] for k, c in _counts(result).items()} == {
        "candidate": 23,
        "judged": 365,
        "matched": 23,
        "unknown": 0,
        "outside_span": 0,
    }
    # 기간 전체가 행 누락인 설비-기간은 caveat가 붙고, 데이터 시작 전 설비는 붙지 않는다
    gap = {"start_date": "2024-12-12", "end_date": "2024-12-17", "facility_ids": ["SB-PV01"]}
    missing = judge([CallRecord("get_generation", gap, registry.call("get_generation", gap, frames))], frames)
    assert missing.status == "refused" and "ZERO_OR_MISSING_DAYS" in missing.caveats
    early = {"start_date": "2025-01-01", "end_date": "2025-12-31", "facility_ids": ["BR-PV06"]}
    before = judge([CallRecord("get_generation", early, registry.call("get_generation", early, frames))], frames)
    assert before.caveats == ("SHORT_HISTORY_FACILITY",)
