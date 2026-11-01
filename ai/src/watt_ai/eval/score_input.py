"""Scorer inputs: finished run reports, team expected values and the scoring policy.

The scorer never re-runs the agent.  Before any judgement it checks that a report
can be read (supported version, no duplicate questions) and whether it can be
compared with the expected values (report hash, single version, same data and
schema).  A report that fails the comparison checks is still scored for diagnosis
but is not presented as a comparable result.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from watt_contracts import schema_path
from watt_data.paths import ProvidedDataError, provided_files

ROOT = Path(__file__).resolve().parents[4]
EXPECTED_PATH = ROOT / "ai" / "eval_expected" / "required13.json"
SUPPORTED_REPORT_VERSIONS = (2,)
# 기대값 원천 이름 → 제공 파일 번호(run_public의 _files 키)
SOURCE_FILES = {"generation": "01", "weather": "02", "smp": "03"}

# 팀 내부 판정 정책. 바꾸면 version을 올린다. 명세 07에 산식이 있는 값과 팀이 정한 값을 나눠 적는다.
POLICY: dict[str, Any] = {
    "version": "internal-2026-10-30.1",
    "label": "내부 회귀·진단 결과(팀 기대값 기준, 공식 채점 아님)",
    "spec": {"time_limit_s": 120, "latency_target_s": 30, "retry_count_missing_as": 0},
    "internal": {
        "zero_abs_tolerance": 1e-6,
        "meaning": "값·단위가 맞고 설비·기간을 figure 또는 연결된 evidence로 확인하면 매칭, 명시적으로 다르면 실패, "
        "확인할 수 없으면 확인 필요",
        "not_scored_files": "시간 초과·종료 코드≠0 실행이 남긴 결과 파일은 진단용으로만 읽는다",
        "proportional_scores": "산식이 명세에 없는 지표(한계·거부·스키마)의 점수는 비례 가정",
        "trace": "요약 숫자는 figures·evidence(기간·설비 번호·비교 조건)로만 추적하고 질문에만 있는 숫자는 추적하지 않는다. "
        "figure의 설비·기간이 참조 evidence의 단순 조건 범위를 벗어나면 충돌, 조건을 해석할 수 없으면 확인 필요",
        "trace_data_period": "요약 날짜는 그 답의 figure 기간·evidence 날짜 외에 데이터 기간 경계로도 추적한다"
        "(DEC-20261028-04 보완 7): 공통 지원 기간 경계는 항상, 설비별 데이터 기간 경계는 evidence filter에 나온 설비만, "
        "지표 제공 기간 경계는 evidence columns에 그 열이 있을 때만. 경계는 제공 파일에서 계산하고(희소 열 제외) "
        '바깥 이웃 날짜도 같은 경계로 본다(명세 07 도전 문항 검증 포인트 "2024-03-06 이전")',
    },
    "pass_lines": {"numeric": 9 / 11, "limit": 0.9, "refusal": 1.0, "schema_first": 0.9, "evidence": 1.0},
    "points": {"numeric": 20, "evidence": 20, "limit": 20, "refusal": 10, "schema": 10, "latency": 5},
}


class ScoreInputError(Exception):
    """The input cannot be scored at all (unreadable, unsupported or ambiguous)."""


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ScoreInputError(f"{what}을(를) 읽을 수 없음: {path}: {exc}") from exc


@dataclass(frozen=True)
class Expected:
    path: Path
    sha256: str
    data: dict[str, Any]

    @property
    def items(self) -> list[dict[str, Any]]:
        return self.data["items"]

    @property
    def tolerance(self) -> float:
        return float(self.data["tolerance"])


def load_expected(path: Path = EXPECTED_PATH) -> Expected:
    data = _read_json(path, "기대값")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ScoreInputError(f"기대값 형식이 아님: {path}")
    ids = [item.get("query_id") for item in data["items"]]
    if len(set(ids)) != len(ids):
        raise ScoreInputError(f"기대값 문항 중복: {sorted({i for i in ids if ids.count(i) > 1})}")
    return Expected(path=path, sha256=file_sha256(path), data=data)


def local_data() -> dict[str, Any] | None:
    """Hashes of the provided files on this machine; None when they are not available."""
    try:
        files = provided_files()
    except ProvidedDataError:
        return None
    per_file = {key: file_sha256(path) for key, path in sorted(files.items())}
    combined = hashlib.sha256(b"".join(digest.encode() for digest in per_file.values())).hexdigest()
    return {"files": per_file, "combined": combined}


@dataclass(frozen=True)
class Run:
    path: Path
    file_sha256: str
    report: dict[str, Any]
    items: dict[str, dict[str, Any]]
    missing: list[str]
    checks: dict[str, bool | None]

    @property
    def comparable(self) -> bool:
        return all(value is True for value in self.checks.values())

    @property
    def issues(self) -> list[str]:
        return [key for key, value in self.checks.items() if value is not True]


def _checks(report: dict[str, Any], expected: Expected, local: dict[str, Any] | None) -> dict[str, bool | None]:
    """True = 확인됨, False = 다름, None = 확인할 수 없음. 모두 True여야 비교 가능."""
    unsigned = {key: value for key, value in report.items() if key != "report_sha256"}
    try:
        hash_ok: bool | None = hashlib.sha256(canonical(unsigned)).hexdigest() == report.get("report_sha256")
    except ValueError:
        hash_ok = False
    env = report.get("run_environment") if isinstance(report.get("run_environment"), dict) else {}
    sources = expected.data.get("sources") or {}
    expected_data = None
    if local is not None:
        expected_data = all(local["files"].get(key) == sources.get(name) for name, key in SOURCE_FILES.items())
    return {
        "report_hash": hash_ok,
        "single_version": env.get("single_version") if isinstance(env.get("single_version"), bool) else None,
        "schema_run_vs_expected": env.get("schema_sha256") == sources.get("schema")
        if env.get("schema_sha256")
        else None,
        "schema_local_vs_expected": file_sha256(schema_path()) == sources.get("schema"),
        "data_local_vs_expected": expected_data,
        "data_run_vs_local": None if local is None else report.get("data_sha256") == local["combined"],
    }


def load_run(path: Path, expected: Expected, local: dict[str, Any] | None) -> Run:
    report = _read_json(path, "실행 리포트")
    if not isinstance(report, dict) or report.get("report_version") not in SUPPORTED_REPORT_VERSIONS:
        version = report.get("report_version") if isinstance(report, dict) else None
        raise ScoreInputError(f"지원하지 않는 report_version {version!r}: {path} (지원: {SUPPORTED_REPORT_VERSIONS})")
    items = report.get("items")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ScoreInputError(f"items 형식이 아님: {path}")
    ids = [item.get("query_id") for item in items]
    invalid = [index for index, qid in enumerate(ids) if not isinstance(qid, str) or not qid.strip()]
    if invalid:
        raise ScoreInputError(f"query_id가 비었거나 문자열이 아닌 항목(위치 {invalid}): {path}")
    duplicated = sorted({str(i) for i in ids if ids.count(i) > 1})
    if duplicated:
        # 어느 것을 채점할지 임의로 고르지 않는다
        raise ScoreInputError(f"같은 문항이 두 번 이상 있음: {duplicated} ({path})")
    by_id = {item["query_id"]: item for item in items}
    missing = [item["query_id"] for item in expected.items if item["query_id"] not in by_id]
    return Run(
        path=path,
        file_sha256=file_sha256(path),
        report=report,
        items=by_id,
        missing=missing,
        checks=_checks(report, expected, local),
    )
