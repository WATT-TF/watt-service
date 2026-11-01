"""알림 참고 줄 + 지표 없는 질문이 규칙 기반 경로(InProcessAgent 와 같은 core.cli.answer)에서 답이 되는지.

참고 줄에 지표 이름이 없으면 규칙 해석기가 지표를 못 찾아 not_implemented(화면에서는 시스템 오류)가 된다.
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


@pytest.mark.parametrize(
    "question",
    [
        "이 기간에 왜 떨어졌는지 확인해줘",
        "이 알림 내용 확인해줘",
        "이 기간 어땠는지 알려줘",
        "같은 기간 다른 설비랑 비교해줘",
    ],
)
def test_alert_reference_without_metric_word_is_answered_by_rules(question):
    from watt_ai.core.cli import answer

    reply = answer("syn-alert-ref", f"[참고] {line(from_alert(DETAIL))}\n{question}")
    assert reply["status"] == "answered"
