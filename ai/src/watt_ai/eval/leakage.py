"""Runtime evidence for the Seed 2 generation-path leakage boundary.

This module deliberately has no knowledge of gold answers.  It only compares
the public input's lexical material with source files and reports findings;
the data-dictionary vocabulary is kept in a separate allow-list.
"""

from __future__ import annotations

import ast
import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from watt_data.paths import provided_files

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_:-]{2,}|[^\W\d_]{3,}", re.UNICODE)
_GENERIC = {
    "query_id",
    "question",
    "status",
    "answer",
    "figures",
    "evidence",
    "data_caveats",
    "source_ref",
    "facility",
    "metric",
    "operation",
    "generation",
    "utilization",
    "weather",
    "temperature",
    "precipitation",
    "irradiance",
    "sunshine",
    "settlement",
    "comparison",
    "explanation",
    "partial",
    "answered",
    "refused",
    "ready",
    "out_of_scope",
    # Domain and request vocabulary is expected to exist independently of the
    # public question set.  Exact question text and IDs are still forbidden.
    "데이터",
    "설비",
    "합계",
    "발전량",
    "강수량",
    "일사량",
    "정산액",
    "주간평균",
    "태양광",
    "이용률",
    "알려줘",
    "설명해줘",
    "비교해줘",
    "비교하고",
    "이유",
    "월부터",
    "월까지",
    "rec",
    # 어떤 집계 질문에나 쓰는 일반 집계어. 특정 질문을 가리키지 못한다(DEC-20261028-03).
    # 비교는 정규화 토큰 완전 일치라 이 단어를 앞부분으로 가진 지표명(복합어)까지 허용되지는 않는다.
    "평균",
    "순위",
    "설비별",
}

# 검토를 거친 개별 일치(근거: docs/decisions/legacy/DEC-20261025-02).
# 키는 (저장소 기준 파일 경로, 정규화 단어의 SHA-256), 값은 그 단어가 있어도 되는 줄 원문(앞뒤 공백 제거)의
# SHA-256이다. 단어를 해시로 적어 이 파일 자체가 같은 검사에 걸리지 않게 한다. 줄 번호는 쓰지 않는다.
# 예외가 적용되지 않아 다시 실패하는 경우:
#   - 등록한 줄의 내용이 바뀜(문맥이 달라지면 다시 검토해야 함)
#   - 같은 파일의 다른 줄에 같은 단어가 생김, 또는 등록한 줄이 복제됨
#   - 다른 파일에 같은 단어가 생김, 같은 줄에 다른 공개 질문 단어가 더해짐
# 등록했지만 쓰이지 않는 항목·줄은 stale_reviewed_overlaps로 보고한다(실제 저장소 검사에서는 0건이어야 함).
# 질문 원문·질문 ID 검사는 이 목록과 관계없이 항상 수행한다.
_REVIEWED_OVERLAPS: dict[tuple[str, str], frozenset[str]] = {
    # data/db/test_db_contract.py 비교기 테스트 docstring
    ("data/db/test_db_contract.py", "b9b47d9dee081fdee3de274f86f721d62a36c0d060f6ec3a7cb7d780e8cfacd3"): frozenset(
        {
            "5427e8f0863fb9a3abc5bb7aba18276440eacb67a1b585808840cc291bf1db48",
        }
    ),
    # data/src/watt_data/evidence/build.py 알림 안내 문장("원인은 … 확인되지 않아"). 이전 저장소에서는 검사 범위 밖이던 파일
    (
        "data/src/watt_data/evidence/build.py",
        "a2670e871baf379c65a4a095b326100e4a547880ac842150af06766b13a1b518",
    ): frozenset(
        {
            "a80ac7f40c7174f99805ba2645f8a195f0d6a097a2b6284cab021551d300b533",
        }
    ),
    # (data/src/watt_data/evidence/provided.py의 등록 2줄은 그 단어가 일반 집계어가 되어 지웠다, DEC-20261028-03)
    # 02 기상 조건 지표명(제공 열 이름이자 확정 도구 스키마의 조건 enum, DEC-20261028-03).
    # 지표 표 한 줄과 선언 계약 테스트의 기대값 한 줄만 허용한다. 프롬프트·예시 등 다른 줄에 나오면 다시 검토한다.
    (
        "data/src/watt_data/query/metrics.py",
        "88012e62c0efbf7d3a4417f7ec629207b14ca8b4418bc2e1e9e8b447729fd012",
    ): frozenset(
        {
            "2d4365a7397b10ca8ba36ce611e47fb028ce12869ac7e2c471c9927b9502ff18",
        }
    ),
    (
        "data/tests/test_tool_declarations.py",
        "88012e62c0efbf7d3a4417f7ec629207b14ca8b4418bc2e1e9e8b447729fd012",
    ): frozenset(
        {
            "6a46a76f6a66210bb524bda3f1cc73af6959df9bd3a927c890752698e81c289f",
        }
    ),
}

_KOREAN_SUFFIXES = (
    "으로부터",
    "에게서",
    "에서",
    "으로",
    "부터",
    "까지",
    "에게",
    "와",
    "과",
    "을",
    "를",
    "은",
    "는",
    "이",
    "가",
    "의",
)


def _normalize_token(token: str) -> str:
    normalized = token.casefold()
    if any("가" <= char <= "힣" for char in normalized):
        for suffix in _KOREAN_SUFFIXES:
            if normalized.endswith(suffix) and len(normalized) - len(suffix) >= 2:
                return normalized[: -len(suffix)]
    return normalized


def _tokens(value: str) -> set[str]:
    return {_normalize_token(token) for token in _TOKEN.findall(value)}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _reviewed_lines(
    reviewed: dict[tuple[str, str], frozenset[str]], relative: str, token: str, source: str
) -> frozenset[str] | None:
    """token이 들어 있는 모든 줄이 등록된 줄과 같고 등록된 줄이 각각 한 번만 나오면 그 줄들의 해시.

    조건을 하나라도 어기면 None(예외 미적용)."""
    allowed = reviewed.get((relative, _sha256(token)))
    if not allowed:
        return None
    hashes = [_sha256(line.strip()) for line in source.splitlines() if token in _tokens(line)]
    if hashes and all(h in allowed for h in hashes) and all(count == 1 for count in Counter(hashes).values()):
        return frozenset(hashes)
    return None


def _stale_reviews(reviewed: dict[tuple[str, str], frozenset[str]], used: set[tuple[str, str, str]]) -> list[str]:
    """등록됐지만 이번 검사에서 쓰이지 않은 예외. 항목 전체가 안 쓰이면 `경로:단어해시`,
    항목의 일부 줄만 안 쓰이면(예: 등록 줄 두 개 중 하나의 단어를 지움) `경로:단어해시:line:줄해시`."""
    stale: list[str] = []
    for (path, digest), lines in reviewed.items():
        unused = sorted(line for line in lines if (path, digest, line) not in used)
        if len(unused) == len(lines):
            stale.append(f"{path}:{digest[:12]}")
        else:
            stale.extend(f"{path}:{digest[:12]}:line:{line[:12]}" for line in unused)
    return sorted(stale)


def _literal_strings(path: Path) -> Iterable[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeError, SyntaxError):
        return ()
    return (node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str))


# 검사 대상: 영역 패키지 소스·테스트, DB 도구, 루트 진입점. 새 영역을 만들면 여기에 추가한다.
_SUPPORTING_CODE_DIRS = (
    "contracts/src",
    "contracts/tests",
    "data/src",
    "data/tests",
    "data/db",
    "ai/src",
    "ai/tests",
    "ai/serving",
    "be/src",
    "be/tests",
)


def _generation_source_paths(root: Path) -> list[Path]:
    """Enumerate runtime/test boundaries, including future import roots."""
    paths = set(root.glob("run_*.py"))
    for directory_name in _SUPPORTING_CODE_DIRS:
        directory = root / directory_name
        if directory.is_dir():
            paths.update(directory.rglob("*.py"))
    return sorted(path for path in paths if path.is_file())


def audit_generation_sources(
    root: Path, records: list[dict[str, str]], reviewed: dict[tuple[str, str], frozenset[str]] | None = None
) -> dict[str, Any]:
    """Return a deterministic, non-gold leakage audit for a public run.

    Facility names and field vocabulary are explicitly allowed from 00 CSV;
    source findings therefore indicate only public-specific lexical overlap.
    Exact question text and exact query IDs are always checked separately.
    """
    all_paths = _generation_source_paths(root)
    dictionary_tokens: set[str] = set()
    for path in [provided_files()["00"]]:
        try:
            dictionary_tokens |= _tokens(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError):
            pass
    allowed = dictionary_tokens | _GENERIC
    ids = {str(row.get("query_id", "")) for row in records}
    questions = {str(row.get("question", "")) for row in records}
    reviewed_map = _REVIEWED_OVERLAPS if reviewed is None else reviewed
    findings: list[dict[str, Any]] = []
    reviewed_matches: list[dict[str, Any]] = []
    used_reviews: set[tuple[str, str, str]] = set()
    for path in all_paths:
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if any(question and question in source for question in questions):
            findings.append({"file": str(path.relative_to(root)), "kind": "exact_question"})
        if any(
            query_id and re.search(rf"(?<![A-Za-z0-9_-]){re.escape(query_id)}(?![A-Za-z0-9_-])", source)
            for query_id in ids
        ):
            findings.append({"file": str(path.relative_to(root)), "kind": "exact_query_id"})
        relative = path.relative_to(root).as_posix()
        overlap = sorted((_tokens(source) & set().union(*(_tokens(question) for question in questions))) - allowed)
        excused: list[str] = []
        for token in overlap:
            lines = _reviewed_lines(reviewed_map, relative, token, source)
            if lines is not None:
                excused.append(token)
                used_reviews.update((relative, _sha256(token), line) for line in lines)
        if excused:
            reviewed_matches.append({"file": relative, "token_count": len(excused)})
        overlap = [token for token in overlap if token not in excused]
        if overlap:
            findings.append({"file": str(path.relative_to(root)), "kind": "token_overlap", "tokens": overlap})
    return {
        "checked_files": [str(path.relative_to(root)) for path in all_paths],
        "checked_contract_roots": ["run_*.py", *_SUPPORTING_CODE_DIRS],
        "allowlist": {"data_dictionary": True, "generic_schema_vocabulary": sorted(_GENERIC)},
        "exact_question_matches": sum(item["kind"] == "exact_question" for item in findings),
        "exact_query_id_matches": sum(item["kind"] == "exact_query_id" for item in findings),
        "unallowlisted_token_matches": sum(item["kind"] == "token_overlap" for item in findings),
        "findings": findings,
        "reviewed_overlaps": reviewed_matches,
        # 등록됐지만 이번 검사에서 쓰이지 않은 예외(파일이 바뀌어 단어가 사라진 경우 등). 정리 대상
        "stale_reviewed_overlaps": _stale_reviews(reviewed_map, used_reviews),
        "passed": not findings,
    }
