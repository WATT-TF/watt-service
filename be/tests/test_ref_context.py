from datetime import UTC, datetime

from watt_be.documents import StoredDocument
from watt_be.queries import QueryRequest, agent_question
from watt_be.ref_context import RefContext, answer_scope, from_alert, from_document, line, scope_of

ALERT = {"alert_id": "ZERO_GEN-XA-PV01-2025-01-05", "type_label": "발전량 0 기록", "facility": {"id": "XA-PV01"},
         "period": {"start": "2025-01-05", "end": "2025-01-07"}}  # fmt: skip


def doc(**kw):
    base = dict(id=3, category="question", format="scrap", report_kind=None, title="이전 질문 발전량 합계",
                author_user_id=1, author_name="가", author_team=None, is_auto=False,
                created_at=datetime(2026, 1, 1, tzinfo=UTC), source={}, body={})  # fmt: skip
    return StoredDocument(**(base | kw))


def test_line_format():
    assert line(RefContext("스크랩", ("XA-PV01", "XB-PV02"), "2025-01-01", "2025-01-31")) == (
        "스크랩 · 설비 XA-PV01, XB-PV02 · 기간 2025-01-01~2025-01-31"
    )
    assert line(RefContext("보고서")) == "보고서"


def test_from_alert():
    # 유형 이름은 넣지 않고, 지표 없이 물을 때만 지표 이름을 붙인다
    assert from_alert(ALERT) == RefContext("알림 발전량", ("XA-PV01",), "2025-01-05", "2025-01-07")
    assert from_alert(ALERT, "이 기간 왜 떨어졌는지 확인해줘").label == "알림 발전량"


def test_from_alert_keeps_metric_named_in_question():
    # 줄의 "발전량"이 질문의 다른 지표를 덮어쓰지 않게(규칙 해석기는 지표 표의 첫 줄인 발전량을 먼저 잡는다)
    for question in ("이 기간 이용률 알려줘", "이 기간 추정 정산액 알려줘", "이 기간 smp 평균"):
        assert from_alert(ALERT, question).label == "알림", question
    # 발전량을 물으면 그대로 붙인다(빼면 확장 계획기가 "발전량이 왜 떨어졌는지"를 거부했다, 11/02 Mistral 실측)
    assert from_alert(ALERT, "발전량이 왜 떨어졌는지 알려줘").label == "알림 발전량"
    alarm_scrap = doc(category="alarm", body=ALERT)
    assert from_document(alarm_scrap, question="이용률 알려줘").label == "스크랩(알림)"
    assert from_document(alarm_scrap, question="왜 떨어졌어?").label == "스크랩(알림) 발전량"


def test_question_scrap_uses_figures_not_title():
    figures = [
        {"facility_id": "XB-PV02", "period_start": "2025-02-01", "period_end": "2025-02-28"},
        {"facility_id": "XA-PV01", "period_start": "2025-01-01", "period_end": "2025-01-31"},
        {"facility_id": "XB-PV02", "period_start": "2025-01-15", "period_end": "2025-02-10"},
    ]
    ctx = from_document(doc(body={"figures": figures}))
    assert ctx == RefContext("스크랩", ("XB-PV02", "XA-PV01"), "2025-01-01", "2025-02-28")
    assert "발전량" not in line(ctx)  # 이전 질문의 지표 이름은 넘기지 않는다


def test_question_scrap_with_all_is_unknown_without_scope():
    """설비 2기 이상은 figures 에 ALL 로만 남아 목록을 되살릴 수 없다 → 모름(None), 전체(())와 다르다."""
    figures = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    ctx = from_document(doc(body={"figures": figures}))
    assert ctx == RefContext("스크랩", None, "2025-07-01", "2025-07-31") and not ctx.facilities_known
    assert from_document(doc(body={"figures": figures}), [None]) == ctx  # 조건 없이 물은 질의
    assert from_document(doc(body={})).facility_ids is None  # figures 가 없으면 모름
    no_facility = [{"name": "total", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    assert from_document(doc(body={"figures": no_facility})).facility_ids == ()  # 설비를 좁히지 않은 답 = 전체


def test_question_scrap_takes_facilities_from_saved_scope():
    figures = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    scope = {"facility_ids": ["XA-PV01", "XC-PV03"], "period": {"start": "2025-07-01", "end": "2025-07-31"}}
    ctx = from_document(doc(body={"figures": figures}), [scope])
    assert ctx == RefContext("스크랩", ("XA-PV01", "XC-PV03"), "2025-07-01", "2025-07-31")
    assert line(ctx) == "스크랩 · 설비 XA-PV01, XC-PV03 · 기간 2025-07-01~2025-07-31"
    # 조건에서 설비를 고르지 않음(빈 목록): 설비는 figures 판단, figures 에 기간이 없으면 조건의 기간
    period_only = {"facility_ids": [], "period": {"start": "2025-03-01", "end": "2025-03-31"}}
    assert from_document(doc(body={"figures": []}), [period_only]) == RefContext(
        "스크랩", None, "2025-03-01", "2025-03-31"
    )
    one = [{"facility_id": "XA-PV01", "period_start": "2025-03-01", "period_end": "2025-03-31"}]
    assert from_document(doc(body={"figures": one}), [period_only]).facility_ids == ("XA-PV01",)  # 글에 쓴 1기
    assert from_document(doc(body={"figures": figures}), [period_only]).facility_ids is None  # 글에 쓴 2기 이상
    whole = [{"name": "total", "period_start": "2025-03-01", "period_end": "2025-03-31"}]
    assert from_document(doc(body={"figures": whole}), [period_only]).facility_ids == ()  # 설비를 좁히지 않은 답
    # 여러 질의(보고서): 하나라도 조건이 없으면 figures 기준
    assert from_document(doc(body={"figures": figures}), [scope, None]).facility_ids is None


def test_alarm_scrap_and_other_documents():
    assert from_document(doc(category="alarm", body=ALERT)) == RefContext(
        "스크랩(알림) 발전량", ("XA-PV01",), "2025-01-05", "2025-01-07"
    )
    smp = doc(category="smp", format="report", source={"start": "2025-03-01", "end": "2025-03-31"})
    assert from_document(smp) == RefContext("보고서", (), "2025-03-01", "2025-03-31")
    assert from_document(doc(category="efos", body={})) == RefContext("스크랩")


def test_answer_scope_from_figures():
    figures = [
        {"facility_id": "XB-PV02", "period_start": "2025-02-01", "period_end": "2025-02-28"},
        {"facility_id": "XB-PV02", "period_start": "2025-01-01", "period_end": "2025-01-31"},
    ]
    assert answer_scope({"figures": figures}) == {
        "facility_ids": ["XB-PV02"],
        "period": {"start": "2025-01-01", "end": "2025-02-28"},
    }
    # 2기 이상(ALL)·figures 없음(refused 등)은 전체([])가 아니라 모름(null)
    several = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    assert answer_scope({"figures": several})["facility_ids"] is None
    assert answer_scope({"status": "refused", "figures": []}) == {"facility_ids": None, "period": None}
    assert answer_scope(None) is None


def test_answer_scope_prefers_saved_scope():
    several = [{"facility_id": "ALL", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    scope = {"facility_ids": ["XA-PV01", "XC-PV03"], "period": {"start": "2025-07-01", "end": "2025-07-31"}}
    assert answer_scope({"figures": several}, scope) == {
        "facility_ids": ["XA-PV01", "XC-PV03"],
        "period": {"start": "2025-07-01", "end": "2025-07-31"},
    }
    # 조건에서 설비를 고르지 않았으면 figures 판단: 글에 쓴 1기는 그 설비, figures 가 없으면 모름
    one = [{"facility_id": "XA-PV01", "period_start": "2025-07-01", "period_end": "2025-07-31"}]
    assert answer_scope({"figures": one}, {"facility_ids": [], "period": None})["facility_ids"] == ["XA-PV01"]
    assert answer_scope({"figures": []}, {"facility_ids": [], "period": None}) == {"facility_ids": None, "period": None}


def test_scope_of_needs_both_dates():
    assert scope_of(RefContext("x", ("XA-PV01",), "2025-01-01", None)) == {"facility_ids": ["XA-PV01"], "period": None}


def test_agent_question_uses_contexts_by_position():
    body = QueryRequest.model_validate(
        {"question": "합성 질의", "references": [{"type": "alarm", "id": "A"}, {"type": "scrap", "id": "doc_9"}]}
    )
    text = agent_question(body, {0: from_alert(ALERT)})
    assert text.splitlines() == [
        "[참고] 알림 발전량 · 설비 XA-PV01 · 기간 2025-01-05~2025-01-07",
        "[참고] 스크랩 doc_9",  # 원본을 못 읽은 문서는 ID 만
        "합성 질의",
    ]
