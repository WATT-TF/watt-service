"""Validate explicitly configured test inputs before optional DB checks.

Relative paths use the process working directory. Only unset variables use
fallbacks; an empty value is a configuration error. Paths retain whitespace.
"""

import os
from pathlib import Path

# 기본값: 저장소 data/provided (제공 원본 두는 곳, gitignore). WATT_POC_INPUT 으로 바꾼다.
PROVIDED_DEFAULT = Path(__file__).resolve().parents[1] / "provided"
PROVIDED_FILES = (
    "00_설비마스터.csv",
    "01_보령태양광_발전량_일별.csv",
    "02_보령ASOS_일별집계.csv",
    "03_SMP_육지_일별집계_시간별포함.csv",
    "04_통합_설비일별_발전x기상xSMP.csv",
)
EVIDENCE_FILES = (
    "build_info.json",
    "alerts.json",
    "gen_evidence_daily.jsonl",
    "facility_crosswalk.csv",
    "capacity_history.csv",
)


def input_directory(variable, default, required):
    """Return (path, unavailable reason); explicit invalid input always raises."""
    explicit = variable in os.environ
    value = os.environ[variable] if explicit else str(default)
    if explicit and not value.strip():
        raise ValueError(f"{variable}: empty or whitespace-only directory setting")
    path = Path(value)
    problem = None
    if not path.is_dir():
        problem = f"{variable}: not a directory: {path.absolute()}"
    else:
        missing = [name for name in required if not (path / name).is_file()]
        if missing:
            problem = f"{variable}: missing required files in {path.absolute()}: {', '.join(missing)}"
    if explicit and problem:
        raise ValueError(problem)
    return path, f"unset variable; default input unavailable: {problem}" if problem else None
