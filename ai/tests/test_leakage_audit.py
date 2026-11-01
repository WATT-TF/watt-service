"""Guards for runtime-only questions and gold-answer isolation."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

from watt_ai.core.planning.rules import QueryPlanner
from watt_ai.eval.leakage import audit_generation_sources
from watt_data.paths import find_data_dir, public_questions_path

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")


ROOT = Path(__file__).resolve().parents[2]
_REVIEWED_FILES_PRESENT = all(
    (ROOT / path).is_file() for path in ("data/db/test_db_contract.py", "data/src/watt_data/evidence/build.py")
)


def _public_rows() -> list[dict[str, str]]:
    return [json.loads(line) for line in public_questions_path().read_text(encoding="utf-8").splitlines()]


def _generation_sources() -> list[Path]:
    paths = set(ROOT.glob("run_*.py"))
    for name in ("contracts", "data", "ai", "be"):
        paths |= set((ROOT / name).rglob("*.py"))
    return sorted(path for path in paths if path.is_file())


def test_public_questions_and_ids_are_not_embedded_in_generation_sources():
    source = "\n".join(path.read_text(encoding="utf-8") for path in _generation_sources())

    for row in _public_rows():
        assert row["query_id"] not in source
        assert row["question"] not in source


def test_runtime_leakage_audit_accepts_only_domain_and_generic_vocabulary():
    audit = audit_generation_sources(ROOT, _public_rows())
    assert audit["passed"] is True, audit["findings"]
    assert {"data/src", "data/db", "ai/src", "ai/tests"}.issubset(audit["checked_contract_roots"])
    if _REVIEWED_FILES_PRESENT:
        assert audit["stale_reviewed_overlaps"] == [], "reviewed overlap entries no longer match; re-review them"


def test_runtime_leakage_audit_catches_synthetic_future_boundary_file(tmp_path):
    records = [{"query_id": "runtime-public-id", "question": "synthetic public question"}]
    for directory in ("data/src", "be/tests"):
        (tmp_path / directory).mkdir(parents=True)
    (tmp_path / "data" / "src" / "engine.py").write_text(
        "def run():\n    return 'synthetic public question'\n", encoding="utf-8"
    )
    (tmp_path / "be" / "tests" / "test_boundary.py").write_text("QUERY = 'runtime-public-id'\n", encoding="utf-8")

    audit = audit_generation_sources(tmp_path, records)

    assert audit["passed"] is False
    assert any(
        item["kind"] == "exact_question" and item["file"] == str(Path("data") / "src" / "engine.py")
        for item in audit["findings"]
    )
    assert any(
        item["kind"] == "exact_query_id" and item["file"] == str(Path("be") / "tests" / "test_boundary.py")
        for item in audit["findings"]
    )


def test_planner_semantics_are_independent_of_query_id():
    planner = QueryPlanner()
    question = "2025??8??蹂대졊 3?멸린??諛쒖쟾?됱? ?쇰쭏?멸???"

    first = planner.plan(question, "runtime-one")
    second = planner.plan(question, "runtime-two")

    first_plan = first.to_dict()
    second_plan = second.to_dict()
    first_plan.pop("query_id")
    second_plan.pop("query_id")
    assert first_plan == second_plan


def test_generation_modules_have_no_gold_import_or_gold_input_parameter():
    for path in _generation_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all("gold" not in alias.name.casefold() for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert "gold" not in (node.module or "").casefold()
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert all("gold" not in arg.arg.casefold() for arg in node.args.args)


def test_no_gold_report_is_explicitly_unverified():
    source = (ROOT / "ai" / "src" / "watt_ai" / "eval" / "run_public.py").read_text(encoding="utf-8")
    assert "unverified_no_gold" in source


# --- reviewed overlap exceptions (candidate for DEC-20261025-02) ---------------------------

_SYN_RECORDS = [{"query_id": "synthetic-qid-9", "question": "zetaword quorumword"}]
_SYN_LINE = "# zetaword is a reviewed generic term"
_SYN_FILE = "data/src/doc.py"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_SYN_REVIEWED = {(_SYN_FILE, _sha("zetaword")): frozenset({_sha(_SYN_LINE)})}


def _syn_audit(tmp_path, files):
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return audit_generation_sources(tmp_path, _SYN_RECORDS, reviewed=_SYN_REVIEWED)


def _overlap_tokens(audit):
    return {
        (item["file"].replace("\\", "/"), token)
        for item in audit["findings"]
        if item["kind"] == "token_overlap"
        for token in item["tokens"]
    }


def test_reviewed_line_is_excused_by_content_not_line_number(tmp_path):
    audit = _syn_audit(tmp_path, {_SYN_FILE: "\n\n" + _SYN_LINE + "\n"})
    assert audit["passed"] is True, audit["findings"]
    assert audit["reviewed_overlaps"] == [{"file": _SYN_FILE, "token_count": 1}]
    assert audit["stale_reviewed_overlaps"] == []


@pytest.mark.parametrize(
    "files, expected",
    [
        ({_SYN_FILE: _SYN_LINE + "\n# zetaword again\n"}, (_SYN_FILE, "zetaword")),
        ({_SYN_FILE: _SYN_LINE + " now changed\n"}, (_SYN_FILE, "zetaword")),
        ({_SYN_FILE: _SYN_LINE + "\n" + _SYN_LINE + "\n"}, (_SYN_FILE, "zetaword")),
        ({_SYN_FILE: _SYN_LINE + " quorumword\n"}, (_SYN_FILE, "quorumword")),
        ({_SYN_FILE: _SYN_LINE + "\n", "data/db/other.py": "# zetaword\n"}, ("data/db/other.py", "zetaword")),
    ],
    ids=[
        "same-file-new-line",
        "registered-line-changed",
        "registered-line-duplicated",
        "other-question-word-on-line",
        "other-file",
    ],
)
def test_reviewed_exception_does_not_hide_new_overlap(tmp_path, files, expected):
    audit = _syn_audit(tmp_path, files)
    assert audit["passed"] is False
    assert expected in _overlap_tokens(audit)


def test_registered_line_replaced_by_question_text_is_detected(tmp_path):
    audit = _syn_audit(tmp_path, {_SYN_FILE: "Q = 'zetaword quorumword'\n"})
    assert audit["passed"] is False
    assert any(
        item["kind"] == "exact_question" and item["file"].replace("\\", "/") == _SYN_FILE for item in audit["findings"]
    )


def test_unused_reviewed_entry_is_reported_as_stale(tmp_path):
    audit = _syn_audit(tmp_path, {_SYN_FILE: "# unrelated\n"})
    assert audit["passed"] is True
    assert audit["stale_reviewed_overlaps"] == [f"{_SYN_FILE}:{_sha('zetaword')[:12]}"]


# --- P3 병합 전 재검토에서 더한 반례(2026-10-25) ------------------------------------------


def _write_files(tmp_path, files):
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_partially_unused_registered_line_is_reported_as_stale(tmp_path):
    # 한 항목에 등록한 줄 두 개 중 하나에서 단어가 사라지면(docstring 수정 등) 그 줄을 정리 대상으로 보고한다.
    second = "# zetaword second reviewed line"
    reviewed = {(_SYN_FILE, _sha("zetaword")): frozenset({_sha(_SYN_LINE), _sha(second)})}
    _write_files(tmp_path, {_SYN_FILE: _SYN_LINE + "\n# second line without the word\n"})
    audit = audit_generation_sources(tmp_path, _SYN_RECORDS, reviewed=reviewed)
    assert audit["passed"] is True
    assert audit["stale_reviewed_overlaps"] == [f"{_SYN_FILE}:{_sha('zetaword')[:12]}:line:{_sha(second)[:12]}"]

    _write_files(tmp_path, {_SYN_FILE: _SYN_LINE + "\n" + second + "\n"})
    audit = audit_generation_sources(tmp_path, _SYN_RECORDS, reviewed=reviewed)
    assert audit["passed"] is True
    assert audit["stale_reviewed_overlaps"] == []


def test_reviewed_file_keeps_query_id_check(tmp_path):
    audit = _syn_audit(tmp_path, {_SYN_FILE: _SYN_LINE + "\nX = 'synthetic-qid-9'\n"})
    assert audit["passed"] is False
    assert [(item["file"].replace("\\", "/"), item["kind"]) for item in audit["findings"]] == [
        (_SYN_FILE, "exact_query_id")
    ]
    assert audit["reviewed_overlaps"] == [{"file": _SYN_FILE, "token_count": 1}]


@pytest.mark.parametrize("other", ["data/tests/doc.py", "data/src/sub/doc.py", "data/src/doc2.py"])
def test_registered_line_at_other_path_is_not_excused(tmp_path, other):
    audit = _syn_audit(tmp_path, {_SYN_FILE: _SYN_LINE + "\n", other: _SYN_LINE + "\n"})
    assert audit["passed"] is False
    assert _overlap_tokens(audit) == {(other, "zetaword")}


def test_particle_variant_on_new_line_is_not_excused(tmp_path):
    records = [{"query_id": "synthetic-qid-8", "question": "퀘타단어를 zetaword"}]
    line = "# 퀘타단어 synthetic reviewed line"
    reviewed = {(_SYN_FILE, _sha("퀘타단어")): frozenset({_sha(line)})}
    _write_files(tmp_path, {_SYN_FILE: line + "\n# 퀘타단어의 another line\n"})
    audit = audit_generation_sources(tmp_path, records, reviewed=reviewed)
    assert _overlap_tokens(audit) == {(_SYN_FILE, "퀘타단어")}


@pytest.mark.skipif(not _REVIEWED_FILES_PRESENT, reason="검토 예외 대상 파일(data/db, data/evidence)이 아직 없음")
def test_registered_exceptions_cover_only_the_reviewed_lines():
    from watt_ai.eval.leakage import _REVIEWED_OVERLAPS

    assert sorted((path, len(lines)) for (path, _), lines in _REVIEWED_OVERLAPS.items()) == [
        ("data/db/test_db_contract.py", 1),
        ("data/src/watt_data/evidence/build.py", 1),
    ]
    rows = _public_rows()
    audit = audit_generation_sources(ROOT, rows)
    assert sorted((item["file"], item["token_count"]) for item in audit["reviewed_overlaps"]) == [
        ("data/db/test_db_contract.py", 1),
        ("data/src/watt_data/evidence/build.py", 1),
    ]
    # 예외 없이 검사하면 등록한 파일마다 단어 하나씩만 남는다(예외가 그 밖의 일치를 덮지 않음)
    bare = audit_generation_sources(ROOT, rows, reviewed={})
    assert sorted(
        (item["file"].replace("\\", "/"), item["kind"], len(item.get("tokens", []))) for item in bare["findings"]
    ) == [
        ("data/db/test_db_contract.py", "token_overlap", 1),
        ("data/src/watt_data/evidence/build.py", "token_overlap", 1),
    ]


# --- 일반 집계어 허용(DEC-20261028-03). 합성 질문만 쓴다 -------------------------------------------
# 탐지 조건: 기준 질문과 겹치는 정규화 토큰 중 일반어도 아니고 검토 등록도 아닌 것이 하나라도 있으면 실패
# (최소 겹침 수 기준 없음). 질문과 겹치지 않는 단어는 낯설어도 탐지 대상이 아니다.


def _generic_audit(tmp_path, question, source):
    _write_files(tmp_path, {_SYN_FILE: source})
    records = [{"query_id": "synthetic-qid-7", "question": question}]
    return audit_generation_sources(tmp_path, records, reviewed={})


def test_generic_aggregation_words_alone_pass(tmp_path):
    audit = _generic_audit(tmp_path, "제타발전소의 평균을 설비별 순위를", "# 평균은 설비별 순위를 본다\n")
    assert audit["passed"] is True, audit["findings"]


def test_generic_word_does_not_allow_compound_metric_name(tmp_path):
    # 토큰 완전 일치: 일반어를 허용해도 그 단어로 시작하는 합성 지표명은 따로 탐지한다
    audit = _generic_audit(tmp_path, "평균은 몰라도 평균퀘타량이 높은 날", "# 평균은 기준이고 평균퀘타량은 지표다\n")
    assert _overlap_tokens(audit) == {(_SYN_FILE, "평균퀘타량")}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("# 평균은 설비별 순위를 제타발전소 기준으로\n", {(_SYN_FILE, "제타발전소")}),
        ("# 평균은 설비별 순위를 오메가창고 기준으로\n", set()),
    ],
    ids=["question-token-mixed-in", "unfamiliar-word-not-in-question"],
)
def test_only_question_tokens_outside_allowlist_are_detected(tmp_path, source, expected):
    audit = _generic_audit(tmp_path, "제타발전소의 평균을 설비별 순위를", source)
    assert _overlap_tokens(audit) == expected
    assert audit["passed"] is (not expected)


# --- 데이터 사전 어휘 허용(DEC-20261028-05). 열 이름·도구 enum·기간 단위만, 질문 원문·ID 검사는 그대로 ------


def test_column_name_and_period_unit_are_allowed(tmp_path):
    audit = _generic_audit(tmp_path, "제타발전소 평균전운량 상반기 기준", "# 조건: 평균전운량, 기간: 상반기\n")
    assert audit["passed"] is True, audit["findings"]
    assert {"02_columns", "tool_enums", "period_units"} <= set(audit["allowlist"]["data_dictionary"])


def test_dictionary_words_do_not_cover_other_question_words(tmp_path):
    audit = _generic_audit(tmp_path, "제타발전소 평균전운량 퀘타단어", "# 평균전운량 퀘타단어\n")
    assert _overlap_tokens(audit) == {(_SYN_FILE, "퀘타단어")}


def test_exact_question_made_only_of_dictionary_words_is_still_caught(tmp_path):
    question = "평균전운량 상반기 일사합"
    audit = _generic_audit(tmp_path, question, f"Q = '{question}'\n")
    assert any(item["kind"] == "exact_question" for item in audit["findings"])


def test_prompt_markdown_files_are_scanned(tmp_path):
    records = [{"query_id": "synthetic-qid-6", "question": "synthetic prompt question"}]
    _write_files(tmp_path, {"ai/src/pkg/prompts/plan_v9.md": "예시: synthetic prompt question\n"})
    audit = audit_generation_sources(tmp_path, records, reviewed={})
    assert any(item["kind"] == "exact_question" and item["file"].endswith("plan_v9.md") for item in audit["findings"])
