"""Scorer judgements on synthetic run reports (fake question ids, no provided data)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from watt_ai.eval import score
from watt_ai.eval.score_input import POLICY, ScoreInputError, canonical, file_sha256, load_expected, load_run
from watt_ai.eval.score_markdown import render
from watt_ai.eval.score_report import build_result
from watt_contracts import load_schema, schema_path

EXAMPLE = json.loads((schema_path().parent / "examples" / "06_answer_example_answered.json").read_text("utf-8"))
FIG = EXAMPLE["figures"][0]
LOCAL = {"files": {"01": "g", "02": "w", "03": "s"}, "combined": "d"}
WANT = {k: FIG[k] for k in ("value", "unit", "facility_id", "period_start", "period_end")}


def _expected_file(tmp_path: Path) -> Path:
    figure = {"key": "v", "name": "값", "required": True, **WANT}
    items = [
        {"query_id": "TQ-A", "status": "answered", "caveats_required": [], "caveats_optional": [], "figures": [figure]},
        {"query_id": "TQ-B", "status": "partial", "caveats_required": ["NO_WEATHER_2026"], "caveats_optional": [],
         "figures": [figure]},
        {"query_id": "TQ-C", "status": "refused", "caveats_required": ["OUT_OF_SCOPE"],
         "caveats_optional": ["SHORT_HISTORY_FACILITY"], "figures": []},
    ]  # fmt: skip
    sources = {"generation": "g", "weather": "w", "smp": "s", "schema": file_sha256(schema_path())}
    path = tmp_path / "expected.json"
    path.write_text(json.dumps({"tolerance": 0.01, "spec_sha256": "x", "sources": sources, "items": items}), "utf-8")
    return path


def _answer(qid: str, **over) -> dict:
    answer = copy.deepcopy(EXAMPLE)
    answer.update(query_id=qid, **over)
    return answer


def _good(qid: str) -> dict:
    if qid == "TQ-B":
        return _answer(qid, status="partial", data_caveats=["NO_WEATHER_2026"])
    if qid == "TQ-C":
        summary = "요청 범위는 제공 데이터 밖입니다. 제공 기간 안의 발전량은 조회할 수 있습니다."
        return _answer(
            qid, status="refused", figures=[], evidence=[], data_caveats=["OUT_OF_SCOPE"], answer_summary=summary
        )
    return _answer(qid)


def _item(qid: str, answer: dict | str | None, exit_code: int | None = 0, timed_out: bool = False) -> dict:
    raw = answer if isinstance(answer, str) or answer is None else json.dumps(answer, ensure_ascii=False)
    return {
        "query_id": qid,
        "question": EXAMPLE["question"],
        "latency_ms": 120000 if timed_out else 150,
        "process": {"exit_code": exit_code, "timed_out": timed_out, "elapsed_ms": 150},
        "answer_file": {"exists": raw is not None, "raw": raw},
    }


def _report(tmp_path: Path, items: list[dict], name: str = "run.json", **env) -> Path:
    report = {
        "report_version": 2,
        "data_sha256": "d",
        "run_environment": {"single_version": True, "schema_sha256": file_sha256(schema_path()), **env},
        "items": items,
    }
    report["report_sha256"] = hashlib.sha256(canonical(report)).hexdigest()
    path = tmp_path / name
    path.write_text(json.dumps(report, ensure_ascii=False), "utf-8")
    return path


def _score(tmp_path: Path, items: list[dict], **env) -> dict:
    expected = load_expected(_expected_file(tmp_path))
    run = load_run(_report(tmp_path, items, **env), expected, LOCAL)
    return build_result(expected, [run], load_schema(), "s", POLICY)["runs"][0]


def _good_items(**replace) -> list[dict]:
    return [replace.get(q, _item(q, _good(q))) for q in ("TQ-A", "TQ-B", "TQ-C")]


def test_all_correct_run_keeps_manual_items_pending(tmp_path: Path):
    run = _score(tmp_path, _good_items())
    m = run["metrics"]
    assert run["comparable"] is True
    assert (m["numeric"]["pass"], m["numeric"]["total"], m["limit"]["pass"], m["limit"]["total"]) == (2, 2, 2, 2)
    assert m["refusal"]["auto_ok_manual_pending"] == 1 and m["refusal"]["score"]["range"] == [0.0, 10.0]
    assert m["schema"]["first_pass"] == 3 and m["latency"]["score"]["range"] == [5, 5]
    assert m["evidence"]["score"]["range"] is None  # 근거는 수동 채점 대기
    assert [row["kind"] for row in run["manual_review"]] == ["거부 대안 문장"]


@pytest.mark.parametrize(
    ("item", "reason", "latency_ms", "included"),
    [
        (_item("TQ-A", _good("TQ-A"), exit_code=None, timed_out=True), "timeout_file_not_scored", 120000, True),
        (_item("TQ-A", _good("TQ-A"), exit_code=5), "nonzero_exit_file_not_scored", 150, True),
        (_item("TQ-A", None, exit_code=7), "no_answer_file", None, False),
        (_item("TQ-A", "{not json"), "answer_not_parsed", 150, True),
        (_item("TQ-A", _answer("TQ-WRONG")), "query_id_mismatch", 150, True),  # 다른 문항의 답
    ],
)
def test_unusable_result_files_fail_but_stay_in_the_denominator(tmp_path, item, reason, latency_ms, included):
    run = _score(tmp_path, _good_items(**{"TQ-A": item}))
    judged = run["items"][0]
    assert judged["answer_state"] == reason
    assert judged["numeric"]["verdict"] == "fail" and judged["schema"]["first_pass"] is False
    assert run["metrics"]["numeric"]["total"] == 2 and run["metrics"]["schema"]["total"] == 3
    assert (judged["latency"]["ms"], judged["latency"]["included"]) == (latency_ms, included)
    assert run["metrics"]["latency"]["aux"]["failed"] == 1


def test_missing_item_fails_with_fixed_denominator(tmp_path: Path):
    run = _score(tmp_path, _good_items()[1:])
    assert run["missing_items"] == ["TQ-A"]
    assert run["metrics"]["numeric"]["total"] == 2 and run["metrics"]["numeric"]["pass"] == 1
    assert run["items"][0]["latency"]["reason"] == "missing_item"


@pytest.mark.parametrize(("meta_retry", "first", "final"), [(None, True, True), (0, True, True), (2, False, True)])
def test_retry_count_missing_counts_as_zero(tmp_path: Path, meta_retry, first, final):
    answer = _good("TQ-A")
    if meta_retry is None:
        answer["meta"].pop("retry_count")
    else:
        answer["meta"]["retry_count"] = meta_retry
    schema = _score(tmp_path, _good_items(**{"TQ-A": _item("TQ-A", answer)}))["items"][0]["schema"]
    assert (schema["first_pass"], schema["final_pass"], schema["retry_count_recorded"]) == (
        first,
        final,
        meta_retry is not None,
    )


def test_schema_failure_is_judged_from_the_raw_file(tmp_path: Path):
    answer = _good("TQ-A")
    answer["status"] = "done"
    judged = _score(tmp_path, _good_items(**{"TQ-A": _item("TQ-A", answer)}))["items"][0]
    assert judged["schema"]["final_pass"] is False and judged["schema"]["reasons"]
    assert {"field": "schema_ok", "claimed": True, "independent": False} in judged["validation_diff"]


def test_caveats_missing_extra_and_optional(tmp_path: Path):
    extra = _item("TQ-B", _answer("TQ-B", status="partial", data_caveats=["NO_WEATHER_2026", "OUT_OF_SCOPE"]))
    optional = _item("TQ-C", _answer("TQ-C", status="refused", figures=[], evidence=[],
                                     data_caveats=["OUT_OF_SCOPE", "SHORT_HISTORY_FACILITY"]))  # fmt: skip
    run = _score(tmp_path, _good_items(**{"TQ-B": extra, "TQ-C": optional}))
    assert run["items"][1]["limit"]["reasons"] == ["extra_caveat:OUT_OF_SCOPE"]
    assert run["items"][2]["limit"]["verdict"] == "pass"
    missing = _item("TQ-B", _answer("TQ-B", status="partial", data_caveats=[]))
    (tmp_path / "m").mkdir()
    reasons = _score(tmp_path / "m", _good_items(**{"TQ-B": missing}))["items"][1]["limit"]["reasons"]
    assert reasons == ["missing_caveat:NO_WEATHER_2026"]


def test_refusing_an_answerable_question_is_reported(tmp_path: Path):
    refused = _item("TQ-A", _answer("TQ-A", status="refused", figures=[], evidence=[], data_caveats=["OUT_OF_SCOPE"]))
    run = _score(tmp_path, _good_items(**{"TQ-A": refused}))
    assert run["metrics"]["refusal"]["over_refusals"] == ["TQ-A"]
    assert run["items"][0]["numeric"]["verdict"] == "fail"


def test_meaning_unknown_needs_review(tmp_path: Path):
    figure = {k: v for k, v in FIG.items() if k not in ("facility_id", "period_start", "period_end")}
    evidence = [{**EXAMPLE["evidence"][0], "filter": "조건 없음"}]
    item = _item("TQ-A", _answer("TQ-A", figures=[figure], evidence=evidence))
    run = _score(tmp_path, _good_items(**{"TQ-A": item}))
    assert run["items"][0]["numeric"]["verdict"] == "review"
    assert run["metrics"]["numeric"]["score"]["range"] == [10.0, 20.0]
    assert run["metrics"]["numeric"]["pass_line_met"] is None


@pytest.mark.parametrize("change", ["tamper", "mixed_version", "no_local_data"])
def test_not_comparable_runs_are_still_scored(tmp_path: Path, change: str):
    expected = load_expected(_expected_file(tmp_path))
    path = _report(tmp_path, _good_items(), single_version=change != "mixed_version")
    if change == "tamper":
        report = json.loads(path.read_text("utf-8"))
        report["items"][0]["latency_ms"] = 1  # 다른 검사에는 걸리지 않는 값을 바꾼다
        path.write_text(json.dumps(report), "utf-8")
    run = load_run(path, expected, None if change == "no_local_data" else LOCAL)
    flagged = {"tamper": ["report_hash"], "mixed_version": ["single_version"],
               "no_local_data": ["data_local_vs_expected", "data_run_vs_local"]}[change]  # fmt: skip
    assert run.comparable is False and run.issues == flagged
    assert build_result(expected, [run], load_schema(), "s", POLICY)["runs"][0]["metrics"]["numeric"]["total"] == 2


def test_duplicate_items_and_unknown_versions_are_input_errors(tmp_path: Path):
    expected = load_expected(_expected_file(tmp_path))
    with pytest.raises(ScoreInputError, match="두 번 이상"):
        load_run(_report(tmp_path, [*_good_items(), _item("TQ-A", _good("TQ-A"))]), expected, LOCAL)
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"items": []}), "utf-8")
    with pytest.raises(ScoreInputError, match="report_version"):
        load_run(path, expected, LOCAL)
    for n, bad in enumerate([None, "", " ", ["TQ-A"], {"id": "TQ-A"}, 7]):
        item = _item("TQ-A", _good("TQ-A"))
        item["query_id"] = bad
        if bad is None:
            del item["query_id"]
        with pytest.raises(ScoreInputError, match="query_id"):
            load_run(_report(tmp_path, [*_good_items()[1:], item], name=f"id{n}.json"), expected, LOCAL)


def test_summary_numbers_are_traced_by_meaning(tmp_path: Path):
    summary = "BR-PV03의 2025-09 발전량은 69,589 kWh이고 2025-09-01부터 집계했다. 777건은 근거가 없다."
    item = _item("TQ-A", _answer("TQ-A", answer_summary=summary))
    trace = _score(tmp_path, _good_items(**{"TQ-A": item}))["items"][0]["trace"]
    assert {t["text"]: t["category"] for t in trace["traced"]} == {
        "2025-09-01": "기간", "2025-09": "기간", "BR-PV03": "설비", "69,589": "figure",
    }  # fmt: skip
    assert trace["untraced"] == ["777"] and trace["auto_ok"] is False


def test_cli_writes_both_files_and_refuses_overwrite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(score, "local_data", lambda: LOCAL)
    expected, report = _expected_file(tmp_path), _report(tmp_path, _good_items())
    args = ["--reports", str(report), "--expected", str(expected), "--out", str(tmp_path / "out" / "s")]
    assert score.main(args) == 0
    text = (tmp_path / "out" / "s.md").read_text("utf-8")
    assert "공식 채점 아님" in text and "수동 확인 목록" in text
    assert json.loads((tmp_path / "out" / "s.json").read_text("utf-8"))["policy"]["version"] == POLICY["version"]
    assert score.main(args) == 4
    assert score.main(["--reports", str(tmp_path / "none.json"), "--out", str(tmp_path / "x")]) == 2


BAD_VALUES = [123, "x", None, {"a": 1}, [1, "a", None, [2]], [{"value": "x", "unit": 5, "facility_id": [1]}], 10**400]


@pytest.mark.parametrize(
    "field", ["figures", "evidence", "data_caveats", "answer_summary", "meta", "status", "validation"]
)
def test_malformed_fields_never_stop_scoring(tmp_path: Path, field: str):
    """스키마가 틀린 답 하나가 채점 전체를 멈추면 안 된다. 그 문항만 실패하고 원문은 남는다."""
    for n, bad in enumerate(BAD_VALUES):
        answer = _good("TQ-A")
        answer[field] = bad
        if field == "figures" and isinstance(bad, list):
            answer["evidence"] = [123, {"filter": 5}]
        folder = tmp_path / str(n)
        folder.mkdir()
        run = _score(folder, _good_items(**{"TQ-A": _item("TQ-A", answer)}))
        judged = run["items"][0]
        valid = not list(Draft202012Validator(load_schema(), format_checker=FormatChecker()).iter_errors(answer))
        assert judged["schema"]["final_pass"] is valid  # 스키마 판정은 원문 그대로
        assert run["items"][1]["numeric"]["verdict"] == "pass"  # 다른 문항은 그대로 채점된다
        json.dumps(run, allow_nan=False)
        render({"label": "", "generated_at": "", "policy": {"version": "", "sha256": ""}, "schema_sha256": "",
                "expected": {"sha256": "", "spec_sha256": "", "tolerance": 0.01}, "runs": [run]})  # fmt: skip


def test_non_numeric_latency_is_left_out_of_the_mean(tmp_path: Path):
    item = _item("TQ-A", _good("TQ-A"))
    item["latency_ms"] = "slow"
    run = _score(tmp_path, _good_items(**{"TQ-A": item}))
    assert run["items"][0]["latency"]["reason"] == "latency_not_recorded"
    assert run["metrics"]["latency"]["included"] == 2
