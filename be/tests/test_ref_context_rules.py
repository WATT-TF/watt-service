"""알림 참고 줄 + 질문이 규칙 기반 경로(InProcessAgent 와 같은 core.cli.answer)에서 물은 지표로 답하는지.

- 지표 없이 물으면 줄에 "발전량"을 붙여야 답한다(없으면 규칙 해석기가 지표를 못 찾아 not_implemented, 화면에서 시스템 오류).
- 발전량이 아닌 지표를 써서 물으면 줄에 "발전량"을 붙이지 않아야 그 지표로 답한다(붙이면 지표 표 첫 줄인 발전량이 먼저 잡힌다).
알림은 실행할 때 제공 근거(alert_query)에서 유형마다 하나씩 읽는다(설비·기간을 고정하지 않음).
물은 지표는 figures 의 **단위**로 본다(figures 이름은 계획 경로마다 다르다: 지표 ID 또는 "기간 합계" 같은 이름).
제공 데이터가 있을 때만 돈다(합성 질문, 공개 질문 문장 아님).
"""

import pytest

from watt_be.ref_context import from_alert, line
from watt_data.paths import find_data_dir

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

DETAIL = {
    "type_label": "발전량 0 기록",
    "facility": {"id": "BR-PV01"},
    "period": {"start": "2025-09-16", "end": "2025-09-21"},
}
NO_METRIC = ("이 기간에 왜 떨어졌는지 확인해줘", "이 알림 내용 확인해줘", "이 기간 어땠는지 알려줘")
METRIC_QUESTIONS = (
    ("발전량이 왜 떨어졌는지 알려줘", "kWh"),
    ("이 기간 이용률 알려줘", "%"),
    ("이 기간 추정 정산액 알려줘", "원"),
)
SYSTEM_OK = ("answered", "partial", "refused")  # 그날 기록이 없으면 partial 또는 refused(상태 판정 규칙에 따름)


def _ask(detail, question):
    from watt_ai.core.cli import answer

    return answer("syn-alert-ref", f"[참고] {line(from_alert(detail, question))}\n{question}")


def _alerts_by_type():
    """유형마다 첫 알림의 상세. 수집이 안 되면(근거 결과 없음) 빈 목록."""
    try:
        from watt_data.evidence.alert_query import get_alert_detail, get_alert_list

        first: dict[str, str] = {}
        for item in get_alert_list()["items"]:
            first.setdefault(item["type"], item["alert_id"])
        return [pytest.param(get_alert_detail(alert_id), id=kind) for kind, alert_id in sorted(first.items())]
    except Exception:  # noqa: BLE001 — 근거 결과가 없는 환경
        return []


ALERTS = _alerts_by_type()


@pytest.mark.parametrize("question", NO_METRIC)
def test_alert_reference_without_metric_word_is_answered_by_rules(question):
    assert _ask(DETAIL, question)["status"] == "answered"


@pytest.mark.parametrize("detail", ALERTS)
@pytest.mark.parametrize(("question", "unit"), METRIC_QUESTIONS)
def test_metric_named_in_question_is_kept_for_every_alert_type(detail, question, unit):
    reply = _ask(detail, question)
    units = {f.get("unit") for f in reply.get("figures", [])}
    # 그날 기록이 없는 알림(행 누락 등)은 수치 없이 partial·refused. 수치가 있으면 물은 지표의 단위 하나뿐이어야 한다
    assert reply["status"] in SYSTEM_OK
    assert units in (set(), {unit}), units
    assert reply["status"] != "answered" or units == {unit}


@pytest.mark.parametrize("detail", ALERTS)
def test_question_without_metric_is_not_a_system_error_for_every_alert_type(detail):
    assert _ask(detail, NO_METRIC[0])["status"] in SYSTEM_OK


def test_other_facility_comparison_is_not_pinned_to_answered():
    # 규칙 경로는 다른 설비를 조회하지 않고 이 설비 합계만 낸다(main 부터 같음, ai 쪽 별도 과제).
    # 상태를 answered 로 고정하지 않고, 시스템 오류(not_implemented)가 아닌 것만 본다
    assert _ask(DETAIL, "같은 기간 다른 설비랑 비교해줘")["status"] in SYSTEM_OK
