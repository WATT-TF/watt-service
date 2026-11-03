"""인자 이름 오류 문장: 다른 도구의 인자 이름을 쓰면 없는 인자와 빠진 필수 인자를 함께 알린다(합성 인자)."""

from watt_data.query import registry
from watt_data.query.common import ToolError


def test_wrong_name_reports_extra_and_missing_together():
    # 조건 요약의 인자 이름(target_metric)을 월별 도구에 쓴 경우
    args = {"target_metric": "발전량", "start_date": "2024-03", "end_date": "2024-03"}
    error = registry.call("get_monthly_series", args, frames=None)
    assert isinstance(error, ToolError) and error.code == "bad_arguments"
    assert "없는 인자: target_metric" in error.message and "빠진 필수 인자: metric" in error.message
    assert error.field == "target_metric" and "metric" in error.valid


def test_missing_only_names_missing_argument():
    error = registry.call("get_monthly_series", {"start_date": "2024-03", "end_date": "2024-03"}, frames=None)
    assert isinstance(error, ToolError)
    assert error.message == "빠진 필수 인자: metric" and error.field == "metric"


def test_month_dates_are_accepted_by_schema():
    args = {"metric": "발전량", "start_date": "2024-03", "end_date": "2024-03"}
    assert registry._schema_error("get_monthly_series", args) is None
