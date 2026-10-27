"""제공 데이터 위치 해석과 바이트 일치 확인 (채점 경로).

제공 데이터는 저장소에 커밋하지 않는다. 찾는 순서:
  1. 환경변수 WATT_DATA_DIR (이전 이름 WATT_POC_INPUT 도 받는다)
  2. <저장소>/data/provided/
  3. <저장소>/data/            (평가자가 data/ 바로 아래에 둔 경우)

폴더 이름의 인코딩이 환경마다 달라질 수 있어, 파일은 이름 전체가 아니라 `00_`~`04_` 접두어로 찾는다.

  python -m watt_data.paths            # 찾은 위치와 파일 목록
  python -m watt_data.paths --verify   # SHA256SUMS 와 바이트 비교
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

ENV_VARS = ("WATT_DATA_DIR", "WATT_POC_INPUT")
PREFIXES = ("00", "01", "02", "03", "04")
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DIRS = (REPO_ROOT / "data" / "provided", REPO_ROOT / "data")
CHECKSUMS = REPO_ROOT / "data" / "provided" / "SHA256SUMS"


class ProvidedDataError(FileNotFoundError):
    """제공 데이터를 찾지 못했거나 파일 구성이 맞지 않음."""


def candidate_dirs() -> list[Path]:
    explicit = [Path(os.environ[name]).expanduser() for name in ENV_VARS if os.environ.get(name, "").strip()]
    return [*explicit, *DEFAULT_DIRS]


def find_data_dir() -> Path | None:
    """00~04 CSV가 모두 있는 첫 후보 폴더. 없으면 None (테스트 건너뛰기용)."""
    for directory in candidate_dirs():
        if directory.is_dir() and all(any(directory.glob(f"{prefix}_*.csv")) for prefix in PREFIXES):
            return directory
    return None


def data_dir() -> Path:
    found = find_data_dir()
    if found is None:
        tried = ", ".join(str(path) for path in candidate_dirs())
        raise ProvidedDataError(
            f"제공 데이터(00~04 CSV)를 찾을 수 없음. WATT_DATA_DIR 를 지정하거나 data/provided/ 에 두세요. 찾은 곳: {tried}"
        )
    return directory_checked(found)


def directory_checked(directory: Path) -> Path:
    """접두어마다 CSV가 정확히 하나인지 확인한다(중복을 조용히 고르지 않는다)."""
    provided_files(directory)
    return directory


def provided_files(directory: Path | None = None) -> dict[str, Path]:
    """{'00': 설비마스터, '01': 발전량, '02': ASOS, '03': SMP, '04': 통합} 경로."""
    root = directory if directory is not None else data_dir()
    if not root.is_dir():
        raise ProvidedDataError(f"제공 데이터 폴더가 없음: {root}")
    files: dict[str, Path] = {}
    errors: list[str] = []
    for prefix in PREFIXES:
        matches = sorted(root.glob(f"{prefix}_*.csv"))
        if len(matches) != 1:
            errors.append(f"{prefix}: {root} 에 CSV가 정확히 1개여야 함(찾은 수 {len(matches)})")
        else:
            files[prefix] = matches[0]
    if errors:
        raise ProvidedDataError("; ".join(errors))
    return files


def public_questions_path(directory: Path | None = None) -> Path:
    root = directory if directory is not None else data_dir()
    matches = sorted(root.glob("05_questions*.jsonl"))
    if len(matches) != 1:
        raise ProvidedDataError(f"공개 질문 파일(05_questions*.jsonl)을 {root} 에서 찾을 수 없음")
    return matches[0]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expected_checksums(path: Path = CHECKSUMS) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            result[name.strip().lstrip("*")] = digest
    return result


def verify(directory: Path | None = None) -> list[tuple[str, str]]:
    """(상대 경로, 결과) 목록. 결과는 'ok' | 'missing' | 'mismatch'."""
    root = directory if directory is not None else data_dir()
    report: list[tuple[str, str]] = []
    for name, digest in expected_checksums().items():
        path = root / name
        if not path.is_file():
            report.append((name, "missing"))
        else:
            report.append((name, "ok" if sha256(path) == digest else "mismatch"))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="제공 데이터 위치 확인")
    parser.add_argument("--verify", action="store_true", help="SHA256SUMS 와 바이트 비교")
    args = parser.parse_args(argv)
    try:
        root = data_dir()
    except ProvidedDataError as exc:
        print(f"DATA_NOT_FOUND: {exc}", file=sys.stderr)
        return 1
    print(f"data_dir: {root}")
    for prefix, path in provided_files(root).items():
        print(f"  {prefix}: {path.name}")
    if not args.verify:
        return 0
    report = verify(root)
    for name, result in report:
        print(f"  [{result}] {name}")
    bad = [name for name, result in report if result == "mismatch" or (result == "missing" and name[:2] in PREFIXES)]
    if bad:
        print("DATA_MISMATCH: 원본과 바이트가 다름 — 받은 파일을 그대로 다시 복사하세요", file=sys.stderr)
        return 1
    print("DATA_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
