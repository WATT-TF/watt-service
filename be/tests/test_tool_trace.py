"""ai 추적 기록 → 검증로그 도구 호출 표: 답에 쓰인 계획의 성공한 호출만, 행 수·시간은 None. 합성 기록만 쓴다."""

from watt_be import tool_trace


def call(tool, ok=True, **args):
    return {"tool": tool, "arguments": args, "ok": ok, "error_code": None if ok else "bad_arguments",
            "error_message": None if ok else "합성 오류"}  # fmt: skip


def trace(*plans, follow_ups=0, failed=None):
    return {"plan_source": plans[-1]["source"] if plans else None, "fallback_reason": None, "replans": 0,
            "plans": list(plans), "follow_ups": follow_ups, "follow_up_failed": failed}  # fmt: skip


FIRST = {"source": "llm", "calls": [call("get_monthly_series", ok=False)]}
FINAL = {"source": "llm", "calls": [call("get_generation", facility_ids=["XA-PV01"]), call("get_smp", ok=False)]}
FOLLOW = {"source": "llm", "calls": [call("get_weather")]}


def test_only_ok_calls_of_final_plan():
    out = tool_trace.tool_calls(trace(FIRST, FINAL))
    assert out == [{"tool": "get_generation", "args": {"facility_ids": ["XA-PV01"]}, "plan_source": "llm",
                    "row_count": None, "ms": None}]  # fmt: skip


def test_follow_up_plans_are_included_unless_failed():
    assert [c["tool"] for c in tool_trace.tool_calls(trace(FIRST, FINAL, FOLLOW, follow_ups=1))] == [
        "get_generation", "get_weather"]  # fmt: skip
    failed = trace(FIRST, FINAL, FOLLOW, follow_ups=1, failed="합성 실패")
    assert [c["tool"] for c in tool_trace.tool_calls(failed)] == ["get_generation"]


def test_run_log_keeps_every_plan_and_empty_trace_adds_nothing():
    log = tool_trace.run_log(trace(FIRST, FINAL))
    assert log["plans"] == [FIRST, FINAL] and log["plan_source"] == "llm" and len(log["tool_calls"]) == 1
    assert tool_trace.run_log(None) == {} and tool_trace.run_log({}) == {}
    assert tool_trace.tool_calls({"plans": [FINAL], "follow_ups": 3}) == tool_trace.tool_calls(trace(FINAL))
