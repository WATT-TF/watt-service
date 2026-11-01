"""불일치 문항 비교: 도구별로 고르기, 예측 인자 모양 집계, 텍스트 출력."""

from watt_ai.eval.plan_accuracy.examples import mismatches, to_text

ALL = {"name": "list_facilities", "arguments": {}}
HQ = {"name": "list_facilities", "arguments": {"headquarters": "가 본부"}}


def sample(i, expected, predicted, exact, template="t1"):
    return {
        "index": i,
        "question": f"q{i}",
        "meta": {"template_id": template},
        "expected": expected,
        "also_accept": [],
        "predicted": predicted,
        "parse_source": "tool_calls",
        "schema_errors": [],
        "args_exact": {"strict": exact, "lenient": exact},
    }


def test_counts_patterns_only_for_mismatches_of_that_tool():
    gen = {"name": "get_generation", "arguments": {}}
    result = {
        "label": "base",
        "samples": [
            sample(0, [ALL], [HQ], False),
            sample(1, [ALL], [HQ], False, "t2"),
            sample(2, [ALL], [ALL], True),
            sample(3, [ALL], [], False),
            sample(4, [gen], [HQ], False),  # 정답에 그 도구가 없으면 뺀다
            sample(5, None, [HQ], None),  # 공개 질문
        ],
    }
    report = mismatches(result, "list_facilities", n=2)
    assert (report["n_expected"], report["n_mismatch"]) == (4, 3)
    assert report["patterns"] == {'{"headquarters": "가 본부"}': 2, "(이 도구 호출 없음)": 1}
    assert report["templates"] == {"t1": 2, "t2": 1}
    assert [e["index"] for e in report["examples"]] == [0, 1]
    text = to_text(report)
    assert "인자 불일치 3/4" in text and "#0 q0" in text and "#3" not in text
