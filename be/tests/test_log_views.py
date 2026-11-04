from datetime import UTC, datetime

from watt_be.log_views import detail, list_item, summary
from watt_be.logs import LogItem, LogRecord, ResultCount, result_of, retry_count

AT = datetime(2026, 1, 1, tzinfo=UTC)


def answer(status="answered", retry=None):
    meta = {"model": "none"} | ({"retry_count": retry} if retry is not None else {})
    return {"status": status, "meta": meta}


def test_result_rule():
    assert result_of(None, answer()) == "pass"
    assert result_of(None, answer("partial", 0)) == "pass"
    assert result_of(None, answer(retry=2)) == "retry_pass"
    assert result_of(None, answer("refused", 1)) == "refused"  # 거부는 재시도와 상관없이 refused
    assert result_of("schema_invalid", None) == "blocked"
    assert result_of("other_error", None) == "failed"
    assert retry_count(answer(retry=True)) == 0 and retry_count(answer(retry="2")) == 0 and retry_count(None) == 0


def test_summary_counts_and_rates():
    out = summary([
        ResultCount("pass", 3, 0, 1000.0, 2000),
        ResultCount("retry_pass", 1, 2, 5000.0, 5000),
        ResultCount("failed", 1, 0, 0.0, 0),
    ])  # fmt: skip
    assert out["total"] == 5 and out["pass_rate_pct"] == 80.0
    assert out["first_pass"] == {"count": 3, "pct": 60.0} and out["retry_pass"] == {"count": 1, "avg_retry": 2.0}
    assert (out["blocked"], out["refused"], out["failed"]) == (0, 0, 1)
    assert out["latency_s"] == {"avg": 1.6, "max": 5.0}  # (3000 + 5000 + 0) / 5


def test_summary_empty_period_is_null_not_zero():
    out = summary([])
    assert out["total"] == 0 and out["pass_rate_pct"] is None and out["first_pass"]["pct"] is None
    assert out["retry_pass"]["avg_retry"] is None and out["latency_s"] == {"avg": None, "max": None}


def test_list_item():
    item = list_item(LogItem("q-1", AT, "합성 질의", "가", "합성팀", "none", "pass", 18240, 2))
    assert (
        item["latency_s"] == 18.2 and item["user"] == {"name": "가", "team": "합성팀"} and item["documents_count"] == 2
    )
    assert item["status"] is None and item["answer_summary"] is None  # 답이 없으면(오류·차단) 둘 다 null


def test_list_item_answer_fields():
    item = list_item(LogItem("q-1", AT, "합성 질의", "가", None, "none", "pass", 1000, 0, "partial", "합성 요약"))
    assert item["status"] == "partial" and item["answer_summary"] == "합성 요약"


def record(**kw):
    base = dict(query_id="q-1", created_at=AT, question="합성 질의", user_login="u", user_name="가", user_team=None,
                auth_method="dev", error_code=None, error_message=None, answer=answer(retry=1), model="none",
                prompt_version="p0", ext_llm_model="m", tool_calls=None, validation={"schema_ok": True},
                elapsed_ms=10, scope=None, ref_docs=None, run_log=None, documents=[])  # fmt: skip
    return LogRecord(**(base | kw))


def test_detail_fields_and_later_fields_null():
    out = detail(record(ref_docs=[{"type": "scrap", "id": "doc_2"}]), {2: ("원본", True)})
    assert out["result"] == "retry_pass" and out["env"]["retry_count"] == 1 and out["env"]["latency_ms"] == 10
    assert out["references"] == [{"type": "scrap", "id": "doc_2", "title": "원본", "status": "deleted"}]
    assert (out["attempts"], out["timing_ms"], out["tool_calls"]) == (None, None, None)
    assert out["blocked"] is None and out["error"] is None and out["data_scope"]["source"] == "files"


def test_detail_reads_run_log_and_errors():
    run_log = {"attempts": [{"n": 1}], "timing_ms": {"plan": 5}, "tool_calls": [{"tool": "t"}]}
    out = detail(record(run_log=run_log), {})
    assert out["attempts"] == [{"n": 1}] and out["timing_ms"] == {"plan": 5} and out["tool_calls"] == [{"tool": "t"}]
    blocked = detail(record(answer=None, error_code="schema_invalid", error_message="검증 실패"), {})
    assert blocked["result"] == "blocked" and blocked["blocked"]["reason"] == "검증 실패" and blocked["error"] is None
    assert blocked["env"]["retry_count"] is None
    failed = detail(record(answer=None, error_code="other_error", error_message="오류"), {})
    assert failed["error"] == {"error_code": "other_error", "message": "오류"} and failed["blocked"] is None
