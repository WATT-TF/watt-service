"""도구 선언이 확정 스키마(P1-X01, docs/guides/도구_인자_스키마_초안.md)와 일치하는지. 바꾸면 gemma 재학습 필요."""

import json

from watt_data.query import registry
from watt_data.query.export_tools import main, render

OUTPUT_BASE = [
    "발전량",
    "이용률",
    "추정정산액",
    "일사량",
    "일조시간",
    "강수량",
    "평균기온",
    "최고기온",
    "최저기온",
    "평균습도",
]
WEATHER7 = OUTPUT_BASE[3:10]
CONDITION = [*WEATHER7, "평균풍속", "평균전운량", "SMP"]
# 06 v1.0(2026-10-29)에 m/s·할·cm 단위가 추가되어 풍속·전운량·적설도 출력 지표다. 적설은 조건 지표가 아니다
OUTPUT = [*OUTPUT_BASE, *CONDITION[7:9], "적설", "SMP"]
PERIOD = {"start_date", "end_date"}

# 도구 → (인자 전부, 필수 인자)
EXPECTED = {
    "list_facilities": ({"headquarters"}, set()),
    "get_generation": ({*PERIOD, "facility_ids", "value_basis"}, PERIOD),
    "get_capacity_factor": ({*PERIOD, "facility_ids", "metric"}, PERIOD),
    "get_settlement": ({*PERIOD, "facility_ids"}, PERIOD),
    "get_weather": ({*PERIOD, "metric", "aggregation"}, {*PERIOD, "metric", "aggregation"}),
    "get_smp": ({*PERIOD, "kind"}, {*PERIOD, "kind"}),
    "get_daily_ranking": (
        {*PERIOD, "facility_ids", "metric", "order", "n", "condition_metric", "operator", "threshold"},
        {*PERIOD, "metric"},
    ),
    "get_monthly_series": ({*PERIOD, "facility_ids", "metric", "aggregation"}, {*PERIOD, "metric"}),
    "get_conditional_summary": (
        {*PERIOD, "facility_ids", "target_metric", "aggregation", "condition_metric", "operator", "threshold"},
        {*PERIOD, "target_metric", "aggregation", "condition_metric", "operator", "threshold"},
    ),
    "refuse": ({"reason", "requested"}, {"reason"}),
}


def _params():
    return {d["function"]["name"]: d["function"]["parameters"] for d in registry.declarations()}


def test_nine_query_tools_plus_refuse_in_order():
    assert registry.tool_names() == list(EXPECTED)


def test_arguments_and_required_match_confirmed_schema():
    for name, params in _params().items():
        args, required = EXPECTED[name]
        assert set(params["properties"]) == args, name
        assert set(params["required"]) == required, name
        assert params["additionalProperties"] is False


def test_enums_match_confirmed_schema():
    p = _params()
    assert p["get_weather"]["properties"]["metric"]["enum"] == [*WEATHER7, *CONDITION[7:9], "적설"]  # 06 v1.0 단위 추가
    assert p["get_monthly_series"]["properties"]["metric"]["enum"] == OUTPUT
    assert p["get_conditional_summary"]["properties"]["target_metric"]["enum"] == OUTPUT
    assert p["get_conditional_summary"]["properties"]["condition_metric"]["enum"] == CONDITION
    assert p["get_daily_ranking"]["properties"]["condition_metric"]["enum"] == CONDITION
    assert p["get_daily_ranking"]["properties"]["metric"]["enum"] == [*OUTPUT, "kwh_per_mj", "kwh_per_kw_mj"]
    assert p["get_capacity_factor"]["properties"]["metric"]["enum"] == ["이용률", "kwh_per_mj", "kwh_per_kw_mj"]
    assert p["get_smp"]["properties"]["kind"]["enum"] == ["주간평균", "일가중평균", "단순평균", "최대", "최소"]
    assert p["get_generation"]["properties"]["value_basis"]["enum"] == ["보정", "원본"]
    assert p["get_daily_ranking"]["properties"]["order"]["enum"] == ["top", "bottom"]
    assert p["get_conditional_summary"]["properties"]["operator"]["enum"] == [">=", ">", "<=", "<"]
    assert p["list_facilities"]["properties"]["headquarters"]["enum"] == ["보령발전본부", "신보령발전본부"]
    assert p["refuse"]["properties"]["reason"]["enum"] == ["item_not_in_data", "period_out_of_range"]
    n = p["get_daily_ranking"]["properties"]["n"]
    assert (n["minimum"], n["maximum"], n["default"]) == (1, 31, 10)
    for name in ("get_weather", "get_monthly_series", "get_conditional_summary"):
        assert p[name]["properties"]["aggregation"]["enum"] == ["sum", "mean", "max", "min"]


def test_by_month_removed_and_refuse_names_unavailable_items():
    assert "by_month" not in _params()["get_generation"]["properties"]  # 쟁점 A
    refuse = next(d for d in registry.declarations() if d["function"]["name"] == "refuse")
    assert all(word in refuse["function"]["description"] for word in ("설비 고장", "인버터 효율", "REC"))


def test_every_declaration_has_description():
    for d in registry.declarations():
        assert d["type"] == "function" and d["function"]["description"]
        for name, schema in d["function"]["parameters"]["properties"].items():
            assert schema.get("description") or schema.get("enum"), (d["function"]["name"], name)


def test_export_writes_the_same_json(tmp_path, capsys):
    assert json.loads(render()) == registry.declarations()
    out = tmp_path / "tools.json"
    assert main(["--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8")) == registry.declarations()
    assert main([]) == 0 and json.loads(capsys.readouterr().out) == registry.declarations()
