"""생성 문장과 공개 질문 대조. 공개 질문 대신 합성 레코드를 쓴다."""

from watt_ai.eval.leakage_synthetic import audit_synthetic_questions, too_close_filter

RECORDS = [{"query_id": "synthetic-q1", "question": "가람 설비 2031년 9월 합계 발전량을 알려줘"}]


def test_exact_normalized_similar_and_id_matches_are_reported():
    questions = [
        "가람 설비 2031년 9월 합계 발전량을 알려줘",
        "가람 설비, 2031년 9월 합계 발전량을 알려줘!",
        "가람 설비 2031년 9월 합계 발전량 알려줘",
        "synthetic-q1 다시 보여줘",
        "나래 수상형 일사량 평균",
    ]
    audit = audit_synthetic_questions(questions, RECORDS)
    kinds = {item["index"]: item["kind"] for item in audit["findings"]}
    assert kinds == {0: "exact", 1: "normalized", 2: "similar", 3: "query_id"}
    assert audit["passed"] is False
    assert "가람" not in str(audit)  # 결과에 공개 질문 원문을 담지 않는다


def test_filter_matches_audit():
    is_close = too_close_filter(RECORDS)
    assert is_close("가람 설비 2031년 9월 합계 발전량 알려줘")
    assert not is_close("나래 수상형 일사량 평균")
