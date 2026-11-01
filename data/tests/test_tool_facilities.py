"""tools/facilities.py `list_facilities`: 데이터 기간 기반 짧은 이력, 기간별 용량, 일수, 본부 필터 (합성 + 실제 데이터)."""

from __future__ import annotations

import pytest

from watt_data.paths import find_data_dir
from watt_data.query import registry
from watt_data.query.common import ToolResult

MASTER_HEADER = "설비ID,발전설비명_원본,사업현황_사업명,발전본부,설치유형_추정"
# 끝자리가 06인 설비에 전체 기간의 행을 두어, ID가 아니라 데이터 기간으로 판정하는지 본다
MASTER = (
    "XA-PV06,가나태양광,가나 태양광,보령발전본부,지상형",
    "XA-PV01,다라태양광,(사업현황 미등재),보령발전본부,건물형",
    "XB-PV01,마바태양광,마바 태양광,신보령발전본부,수상형",
)


@pytest.fixture
def frames(make_frames, gen_row, tmp_path):
    rows = [
        gen_row("XA-PV06", "2023-11-01", "5", capacity="100"),
        gen_row("XA-PV06", "2023-11-02", "0", capacity="100"),
        gen_row("XA-PV06", "2026-04-01", "7", capacity="110"),  # 용량 변경, 그 사이 행 없음
        gen_row("XA-PV06", "2026-08-31", "7", capacity="110"),
        gen_row("XA-PV01", "2025-06-01", "3", capacity="50"),  # 늦게 시작
        gen_row("XA-PV01", "2025-06-02", "3", capacity="50"),
    ]
    built = make_frames(rows)
    (tmp_path / "00_설비마스터.csv").write_text("﻿" + "\n".join((MASTER_HEADER, *MASTER)) + "\n", encoding="utf-8")
    return built


def _call(frames, **args):
    result = registry.call("list_facilities", args, frames)
    assert isinstance(result, ToolResult), result
    return result


def _records(result):
    return {r.facility_id: r for r in result.facilities}


def _values(result, facility_id):
    return [
        (v.label, v.value, v.unit, str(v.period_start), str(v.period_end))
        for v in result.values
        if v.facility_id == facility_id
    ]


def test_short_history_is_judged_by_data_period_not_id(frames):
    records = _records(_call(frames))
    assert records["XA-PV06"].short_history is False  # ID 끝자리가 06이어도 전체 기간에 행이 있다
    assert records["XA-PV01"].short_history is True  # 데이터가 늦게 시작한다
    assert (str(records["XA-PV01"].data_start), str(records["XA-PV01"].data_end)) == ("2025-06-01", "2025-06-02")


def test_facility_without_rows_is_listed_without_values(frames):
    result = _call(frames)
    record = _records(result)["XB-PV01"]
    # 데이터가 아예 없는 설비는 원인을 알 수 없어 짧은 이력으로 단정하지 않는다(DEC-20261028-04 보완)
    assert (record.data_start, record.data_end, record.short_history) == (None, None, False)
    assert (record.name, record.headquarters, record.install_type) == ("마바태양광", "신보령발전본부", "수상형")
    assert _values(result, "XB-PV01") == []
    # 숫자가 빠진 설비는 members.excluded로 알리고 전체는 partial(D07이 coverage + members로 판정)
    assert result.members.included == ("XA-PV06", "XA-PV01")
    assert [(e.facility_id, e.reason) for e in result.members.excluded] == [("XB-PV01", "no_data_in_period")]
    assert result.coverage == "partial"


def test_capacity_by_period_and_day_counts(frames):
    values = _values(_call(frames), "XA-PV06")
    assert values[:2] == [
        ("XA-PV06 설비용량", 100.0, "kW", "2023-11-01", "2023-11-02"),
        ("XA-PV06 설비용량", 110.0, "kW", "2026-04-01", "2026-08-31"),
    ]
    counts = {label: value for label, value, unit, *_ in values if unit == "일"}
    assert counts == {
        "XA-PV06 데이터 일수": 4.0,
        "XA-PV06 발전량이 영인 날 수": 1.0,
        "XA-PV06 데이터 기간 안 행 없는 날 수": 1035.0 - 4.0,  # 데이터 기간(첫날~마지막 날) 일수 - 행 있는 날
    }


def test_values_point_at_the_generation_evidence_line(frames):
    """숫자(용량·일수)는 모두 01에서 센다 → 00 마스터 줄이 아니라 01 줄을 가리킨다(답 조립의 source_ref)."""
    result = _call(frames)
    files = [e.source_file[:2] for e in result.evidence]
    assert files == ["00", "01"] and {files[v.evidence] for v in result.values} == {"01"}


def test_headquarters_filter(frames):
    result = _call(frames, headquarters="신보령발전본부")
    assert [r.facility_id for r in result.facilities] == ["XB-PV01"]
    assert result.evidence[0].filter == "발전본부 = 신보령발전본부" and result.evidence[0].row_count == 1
    assert result.evidence[1].row_count == 0
    assert result.coverage == "none"  # 행이 있는 설비가 없어 숫자 값이 없다
    assert result.members.included == () and [e.facility_id for e in result.members.excluded] == ["XB-PV01"]
    whole = _call(frames)
    assert [r.facility_id for r in whole.facilities] == ["XA-PV06", "XA-PV01", "XB-PV01"]  # 마스터 순서
    assert whole.evidence[0].filter == "전체 설비" and whole.coverage == "partial"
    boryeong = _call(frames, headquarters="보령발전본부")  # 두 설비 모두 행이 있다
    assert boryeong.coverage == "full" and boryeong.members.excluded == ()


def test_result_contract_and_notes(frames):
    result = _call(frames)
    out = result.to_dict()
    assert out["tool"] == "list_facilities"
    assert out["members"] == {
        "included": ["XA-PV06", "XA-PV01"],
        "excluded": [{"facility_id": "XB-PV01", "reason": "no_data_in_period"}],
    }
    assert {v["unit"] for v in out["values"]} == {"kW", "일"}
    assert out["facilities"][0] == {
        "facility_id": "XA-PV06",
        "name": "가나태양광",
        "headquarters": "보령발전본부",
        "install_type": "지상형",
        "data_start": "2023-11-01",
        "data_end": "2026-08-31",
        "short_history": False,
    }
    assert result.usage.facilities == ("XA-PV06", "XA-PV01", "XB-PV01")
    assert (str(result.usage.start), str(result.usage.end)) == ("2023-11-01", "2026-08-31")
    assert any("추정 분류" in n for n in result.notes) and any("짧은 설비" in n for n in result.notes)
    assert not any(ch.isdigit() for n in result.notes for ch in n)
    (gen,) = [e for e in result.evidence if e.source_file.startswith("01_")]
    assert gen.columns == ("설비ID", "일자", "설비용량_kW", "발전량_kWh") and gen.row_count == 6


def test_unknown_headquarters_is_an_input_error(frames):
    error = registry.call("list_facilities", {"headquarters": "가본부"}, frames)
    assert error.code == "bad_arguments" and error.field == "headquarters"


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_real_data_matches_master_and_data_dictionary():
    """설비별 데이터 일수는 00 마스터 `일수`와 같고, 0 행·행 없는 날 합계는 데이터사전 기재(31건·10일)와 같다."""
    from watt_data.query.frames import load_frames

    frames = load_frames()
    result = _call(frames)
    master_days = {r["설비ID"]: float(r["일수"]) for r in frames.master}
    days = {v.facility_id: v.value for v in result.values if v.label.endswith("데이터 일수")}
    assert days == master_days
    assert sum(v.value for v in result.values if v.label.endswith("발전량이 영인 날 수")) == 31
    assert sum(v.value for v in result.values if v.label.endswith("행 없는 날 수")) == 10
    assert {r.facility_id for r in result.facilities if r.short_history} == {"BR-PV06", "BR-PV07"}
    assert result.coverage == "full" and result.members.excluded == ()  # 8기 모두 01에 행이 있다
    capacity_changes = {v.facility_id for v in result.values if v.unit == "kW" and str(v.period_start) == "2026-04-01"}
    # 데이터사전: 2026-04-01부터 5개 설비의 등록 용량이 바뀜. 06·07은 그날 데이터가 시작한다. BR-PV01은 변경 없음
    assert capacity_changes == {"BR-PV03", "BR-PV04", "BR-PV05", "SB-PV01", "SB-PV02", "BR-PV06", "BR-PV07"}
