"""Runtime question-to-plan parsing for the WATTT grounded-answer pipeline.

This module deliberately knows nothing about the public question set.  It uses
the equipment master for aliases and a small vocabulary of supported domain
concepts to produce a stable, inspectable plan for downstream calculations.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from watt_data.paths import provided_files

SUPPORTED_START = date(2023, 11, 1)
SUPPORTED_END = date(2026, 8, 31)


def _default_master_path() -> Path:
    # 파일 이름 인코딩이 환경마다 달라 00 접두어로 찾는다(watt_data.paths).
    return provided_files()["00"]


def _compact(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[\s\-_#·ㆍ,./()\[\]{}]+", "", value)


def _unique(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


@dataclass(frozen=True)
class QueryPlan:
    """A serializable query plan consumed by deterministic calculators."""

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

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        for key in ("facility_ids", "aliases"):
            result[key] = list(result[key])
        return result

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]


@dataclass
class QueryPlanner:
    master_path: Path | str | None = None
    aliases: Mapping[str, str] = field(init=False, repr=False)
    facility_names: Mapping[str, str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        path = Path(self.master_path) if self.master_path else _default_master_path()
        aliases: dict[str, str] = {}
        names: dict[str, str] = {}
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                facility_id = (row.get("설비ID") or "").strip()
                if not facility_id:
                    continue
                display = (row.get("사업현황_사업명") or row.get("발전설비명_원본") or facility_id).strip()
                names[facility_id] = display
                candidates = {
                    facility_id,
                    row.get("발전설비명_원본", ""),
                    row.get("사업현황_사업명", ""),
                    display.replace("태양광", ""),
                }
                for candidate in candidates:
                    key = _compact(candidate)
                    if key:
                        aliases[key] = facility_id
                # Human-friendly forms such as "보령 #3" and "3호기".
                match = re.search(r"#?\s*(\d+)", display)
                if match:
                    number = match.group(1)
                    for candidate in (f"보령{number}", f"보령{number}호기", f"보령#{number}"):
                        aliases[_compact(candidate)] = facility_id
        self.aliases = aliases
        self.facility_names = names

    def resolve_facilities(self, question: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        normalized = _compact(question)
        found: list[str] = []
        # Keep aliases canonical so equivalent spellings produce the same
        # semantic plan (the matched spelling is not an execution input).
        matched: list[str] = []
        # Longest aliases prevent a generic alias from masking a specific one.
        candidates = sorted(
            self.aliases,
            key=lambda alias: (normalized.find(alias) if normalized.find(alias) >= 0 else len(normalized), -len(alias)),
        )
        for alias in candidates:
            if alias and alias in normalized:
                facility_id = self.aliases[alias]
                if facility_id not in found:
                    found.append(facility_id)
                    matched.append(facility_id)
        return tuple(found), tuple(matched)

    @staticmethod
    def _dates(question: str) -> tuple[str | None, str | None, str | None]:
        text = unicodedata.normalize("NFKC", question)
        matches = re.findall(r"(20\d{2})\s*(?:년|[-/.])\s*(\d{1,2})\s*(?:월|[-/.])?\s*(\d{1,2})?\s*(?:일)?", text)
        parsed: list[date] = []
        for year, month, day in matches:
            try:
                parsed.append(date(int(year), int(month), int(day or 1)))
            except ValueError:
                return None, None, "invalid_date"
        if not parsed:
            years = re.findall(r"20\d{2}\s*년?", text)
            if len(years) == 1:
                year = int(re.search(r"20\d{2}", years[0]).group())
                return f"{year:04d}-01-01", f"{year:04d}-12-31", None
            return None, None, None
        start, end = min(parsed), max(parsed)

        # A month-only endpoint means the complete month, not its first day.
        def month_end(d: date) -> date:
            if d.month == 12:
                return date(d.year, 12, 31)
            return date(d.year, d.month + 1, 1).fromordinal(date(d.year, d.month + 1, 1).toordinal() - 1)

        if not matches[-1][2] and not re.search(r"\d{1,2}\s*일", text):
            end = month_end(end)
        return start.isoformat(), end.isoformat(), None

    def plan(self, question: str, query_id: str | None = None) -> QueryPlan:
        if not isinstance(question, str) or not question.strip():
            return QueryPlan(query_id, status="not_implemented", reason="empty_question")
        text = unicodedata.normalize("NFKC", question).strip()
        lowered = text.casefold()
        unsafe_tokens = (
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
        if any(token in lowered for token in unsafe_tokens):
            return QueryPlan(query_id, status="not_implemented", reason="unsafe_instruction")

        facilities, matched_aliases = self.resolve_facilities(text)
        start, end, date_error = self._dates(text)
        if date_error:
            return QueryPlan(
                query_id, facility_ids=facilities, aliases=matched_aliases, status="not_implemented", reason=date_error
            )

        if re.search(r"\bREC\b|재생에너지공급인증서|실제\s*정산|고장\s*이력", text, re.I):
            return QueryPlan(
                query_id,
                facility_ids=facilities,
                date_start=start,
                date_end=end,
                aliases=matched_aliases,
                status="out_of_scope",
                reason="OUT_OF_SCOPE",
            )

        metric: str | None = None
        metric_patterns = (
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
        for candidate, pattern in metric_patterns:
            if re.search(pattern, text, re.I):
                metric = candidate
                break
        if metric is None:
            return QueryPlan(
                query_id,
                facility_ids=facilities,
                date_start=start,
                date_end=end,
                aliases=matched_aliases,
                status="not_implemented",
                reason="unsupported_metric",
            )

        operation = (
            "average"
            if re.search(r"평균|평균값|평균적인", text)
            else "sum"
            if re.search(r"합계|총|얼마|누적", text)
            else "rank"
            if re.search(r"순위|최고|최저|상위|하위", text)
            else "compare"
            if re.search(r"비교|차이|대비", text)
            else "trend"
            if re.search(r"추이|변화|월별|일별", text)
            else "explain"
            if re.search(r"이유|원인|설명|왜", text)
            else "value"
        )
        grouping = (
            "month"
            if re.search(r"월별|월간|달별", text)
            else "week"
            if re.search(r"주간|주별", text)
            else "day"
            if re.search(r"일별|날짜별|그날", text)
            else "season"
            if re.search(r"계절|봄|여름|가을|겨울", text)
            else None
        )
        comparison = (
            "facility"
            if len(facilities) > 1 or re.search(r"설비|발전소|태양광.*비교", text)
            else "weather_condition"
            if re.search(r"조건|이상일|강수|일사량|기상", text)
            else None
        )
        explanation = bool(re.search(r"이유|원인|설명|왜|근거", text))

        if start and end and (end < SUPPORTED_START.isoformat() or start > SUPPORTED_END.isoformat()):
            return QueryPlan(
                query_id,
                facilities,
                start,
                end,
                metric,
                operation,
                grouping,
                comparison,
                explanation,
                "out_of_scope",
                "OUT_OF_SCOPE",
                matched_aliases,
            )
        if start and end:
            start = max(start, SUPPORTED_START.isoformat())
            end = min(end, SUPPORTED_END.isoformat())
        reason = "missing_facility" if not facilities and metric not in {"weather", "smp"} else None
        status = "not_implemented" if reason else "ready"
        return QueryPlan(
            query_id,
            facilities,
            start,
            end,
            metric,
            operation,
            grouping,
            comparison,
            explanation,
            status,
            reason,
            matched_aliases,
        )


def plan_query(question: str, query_id: str | None = None, master_path: Path | str | None = None) -> dict[str, Any]:
    """Return a JSON-ready plan; ``query_id`` is trace metadata only."""
    return QueryPlanner(master_path).plan(question, query_id).to_dict()
