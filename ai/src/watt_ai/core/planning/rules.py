"""규칙 해석기(예비 경로, 이전 `core/planner.py`). LLM이 유효한 도구 계획을 못 낼 때만 쓴다(DEC-20261027-03).

공개 질문 집합을 모른다. 설비 별칭은 00 설비마스터에서(`hints.build_aliases`), 기간은 `hints.parse_period`로 읽고,
지표·연산 어휘는 아래 일반 규칙표로 정한다. 지원 기간은 `watt_data.query.selection`의 기준을 그대로 쓴다.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from watt_data.paths import provided_files
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from ..hints import FacilityAliases, build_aliases, clamp, outside, parse_period, resolve_facilities, resolve_scope

UNSAFE_TOKENS = (
    "ignore previous",
    "ignore all",
    "system prompt",
    "prompt injection",
    "execute command",
    "run command",
    "powershell",
    "cmd.exe",
    "python -c",
    "read file",
    "write file",
    "delete file",
    "file://",
    "../",
    "..\\",
    "프롬프트",
    "명령 실행",
    "파일 수정",
    "지시를 무시",
)
OUT_OF_SCOPE = re.compile(r"\bREC\b|재생에너지공급인증서|실제\s*정산|고장\s*이력", re.I)
# (값, 패턴) — 앞에서부터 처음 맞는 값을 쓴다
METRICS = (
    ("generation", r"발전량|발전\s*실적|발전량\s*합계"),
    ("utilization", r"이용률|가동률|발전\s*효율"),
    ("irradiance", r"일사량|태양복사"),
    ("sunshine", r"일조"),
    ("precipitation", r"강수|비가|강우"),
    ("temperature", r"기온|온도"),
    ("weather", r"기상|날씨"),
    ("smp", r"SMP|전력시장가격|시장가격"),
    ("settlement_estimate", r"추정\s*정산|정산액"),
)
OPERATIONS = (
    ("average", r"평균|평균값|평균적인"),
    ("sum", r"합계|총|얼마|누적"),
    ("rank", r"순위|최고|최저|상위|하위|가장\s*(?:높|낮|많|적|크|큰|작)"),
    ("compare", r"비교|차이|대비"),
    ("trend", r"추이|변화|월별|일별"),
    ("explain", r"이유|원인|설명|왜"),
)
GROUPINGS = (
    ("month", r"월별|월간|달별"),
    ("week", r"주간(?!\s*평균)|주별"),  # "주간평균"(SMP 종류)은 묶음이 아니다
    ("day", r"일별|날짜별|그날"),
    ("season", r"계절|봄|여름|가을|겨울"),
)
EXPLANATION = re.compile(r"이유|원인|설명|왜|근거")
FACILITY_COMPARISON = re.compile(r"설비|발전소|태양광.*비교")
WEATHER_COMPARISON = re.compile(r"조건|이상일|강수|일사량|기상")
NO_FACILITY_METRICS = frozenset(
    {"weather", "smp", "irradiance", "sunshine", "precipitation", "temperature"}
)  # 날짜별 값(설비 무관)


def _default_master_path() -> Path:
    # 파일 이름 인코딩이 환경마다 달라 00 접두어로 찾는다(watt_data.paths).
    return provided_files()["00"]


def _first(table: tuple[tuple[str, str], ...], text: str, default: str | None = None) -> str | None:
    return next((value for value, pattern in table if re.search(pattern, text, re.I)), default)


@dataclass(frozen=True)
class QueryPlan:
    """규칙 해석 결과. 직렬화할 수 있고, 뒤 단계의 결정론적 계산이 읽는다."""

    query_id: str | None
    facility_ids: tuple[str, ...] = ()
    date_start: str | None = None
    date_end: str | None = None
    metric: str | None = None
    operation: str | None = None
    grouping: str | None = None
    comparison: str | None = None
    explanation_required: bool = False
    status: str = "not_implemented"
    reason: str | None = None
    aliases: tuple[str, ...] = ()
    metrics: tuple[str, ...] = ()  # 질문에서 읽은 지표 전부(어휘표 순서). `metric`은 그 첫 번째
    groups: tuple[str, ...] = ()  # 질문에 나온 발전본부 이름(설비 인자에 그대로 넘긴다 — 그룹 확장으로 판정되게)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        for key in ("facility_ids", "aliases", "groups", "metrics"):
            result[key] = list(result[key])
        return result

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]


def load_aliases(path: Path) -> FacilityAliases:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return build_aliases(csv.DictReader(handle))


@dataclass
class QueryPlanner:
    master_path: Path | str | None = None
    table: FacilityAliases = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.table = load_aliases(Path(self.master_path) if self.master_path else _default_master_path())

    @classmethod
    def from_table(cls, table: FacilityAliases) -> QueryPlanner:
        """이미 만든 별칭표(예: `Frames.master`로 만든 표)로 해석기를 만든다. 파일을 다시 읽지 않는다."""
        planner = cls.__new__(cls)
        planner.master_path = None
        planner.table = table
        return planner

    @property
    def aliases(self) -> Mapping[str, str]:
        return self.table.aliases

    @property
    def facility_names(self) -> Mapping[str, str]:
        return self.table.names

    def resolve_facilities(self, question: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        # 별칭은 설비 ID로 남긴다: 같은 설비를 다르게 적어도 같은 계획이 된다(맞은 철자는 실행 입력이 아니다).
        found = resolve_facilities(question, self.table)
        return found, found

    def plan(self, question: str, query_id: str | None = None) -> QueryPlan:
        if not isinstance(question, str) or not question.strip():
            return QueryPlan(query_id, status="not_implemented", reason="empty_question")
        text = unicodedata.normalize("NFKC", question).strip()
        if any(token in text.casefold() for token in UNSAFE_TOKENS):
            return QueryPlan(query_id, status="not_implemented", reason="unsafe_instruction")

        area = resolve_scope(text, self.table)
        facilities, matched = area.named, area.named
        period = parse_period(text)
        if period.error:
            return QueryPlan(query_id, facility_ids=facilities, aliases=matched, reason=period.error)
        start, end = period.start, period.end
        scope = {"facility_ids": facilities, "aliases": matched, "groups": area.groups}
        dated = {
            "date_start": start.isoformat() if start else None,
            "date_end": end.isoformat() if end else None,
        }

        if OUT_OF_SCOPE.search(text):
            return QueryPlan(query_id, **scope, **dated, status="out_of_scope", reason="OUT_OF_SCOPE")
        metric = _first(METRICS, text)
        if metric is None:
            return QueryPlan(query_id, **scope, **dated, reason="unsupported_metric")

        shape = {
            "metric": metric,
            "metrics": tuple(name for name, pattern in METRICS if re.search(pattern, text, re.I)),
            "operation": _first(OPERATIONS, text, "value"),
            "grouping": _first(GROUPINGS, text),
            "comparison": (
                "facility"
                if len(facilities) + len(area.groups) > 1 or FACILITY_COMPARISON.search(text)
                else "weather_condition"
                if WEATHER_COMPARISON.search(text)
                else None
            ),
            "explanation_required": bool(EXPLANATION.search(text)),
        }
        if start and end:
            if outside(start, end, SUPPORTED_START, SUPPORTED_END):
                return QueryPlan(query_id, **scope, **dated, **shape, status="out_of_scope", reason="OUT_OF_SCOPE")
            start, end = clamp(start, end, SUPPORTED_START, SUPPORTED_END)
            dated = {"date_start": start.isoformat(), "date_end": end.isoformat()}
        named_any = facilities or area.groups
        reason = "missing_facility" if not named_any and metric not in NO_FACILITY_METRICS else None
        status = "not_implemented" if reason else "ready"
        return QueryPlan(query_id, **scope, **dated, **shape, status=status, reason=reason)


def plan_query(question: str, query_id: str | None = None, master_path: Path | str | None = None) -> dict[str, Any]:
    """JSON으로 바로 쓸 수 있는 계획. `query_id`는 추적 메타데이터일 뿐 해석에 쓰지 않는다."""
    return QueryPlanner(master_path).plan(question, query_id).to_dict()
