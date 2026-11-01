from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from calendar import monthrange
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from watt_contracts import schema_errors
from watt_data.paths import provided_files
from watt_data.query.calculations import (
    GENERATION_GROUPINGS,
    CalculationResult,
    average_utilization,
    daily_generation_average,
    estimated_settlement,
    generation_sum,
    grouped_generation,
    rank_facilities,
    rank_generation_groups,
    weather_daily,
    weekly_smp_average,
)
from watt_data.query.csv_io import read_csv
from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

from .answers import build_answer
from .planning.rules import QueryPlanner

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
K_DATE_RE = re.compile(r"(?<!\d)(\d{4})년\s*(\d{1,2})월(?:\s*(\d{1,2})일)?")
K_YEAR_RE = re.compile(r"(?<!\d)(\d{4})년(?!\s*\d)")
# Only the actual Korean calendar markers are supported by the runtime contract.
K_DATE_RE = re.compile(r"(?<!\d)(\d{4})\uB144\s*(\d{1,2})\uC6D4(?:\s*(\d{1,2})\uC77C)?")
K_YEAR_RE = re.compile(r"(?<!\d)(\d{4})\uB144(?!\s*\d)")


def emit_error(code: str, message: str, query_id: str | None, classification: str | None, exit_code: int) -> int:
    payload = {"error_code": code, "message": message, "query_id": query_id, "classification": classification}
    sys.stderr.buffer.write((json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    sys.stderr.flush()
    return exit_code


def parse_input(path: Path) -> tuple[str, str] | tuple[None, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"cannot read input: {exc}"
    if not raw:
        return None, "input must contain exactly one JSONL record"
    try:
        raw.decode("utf-8")  # UTF-8 유효성만 확인
    except UnicodeDecodeError as exc:
        return None, f"invalid UTF-8: {exc}"
    raw_line = raw[:-1] if raw.endswith(b"\n") else raw
    if raw_line.endswith(b"\r"):
        raw_line = raw_line[:-1]
    if b"\n" in raw_line or not raw_line.strip():
        return None, "input must contain exactly one non-empty JSONL record"
    if len(raw_line) > 16384:
        return None, "input record exceeds 16384 UTF-8 bytes"
    line = raw_line.decode("utf-8")
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"
    if not isinstance(obj, dict) or set(obj) != {"query_id", "question"}:
        return None, "record must be an object with only query_id and question"
    query_id, question = obj["query_id"], obj["question"]
    if not isinstance(query_id, str) or not isinstance(question, str):
        return None, "query_id and question must be strings"
    if not query_id.strip() or not question.strip():
        return None, "query_id and question must not be blank"
    if not ID_RE.fullmatch(query_id):
        return None, "query_id has an invalid format"
    if not 1 <= len(question) <= 4096:
        return None, "question length must be 1..4096 Unicode code points"
    return query_id, question


def explicit_dates(question: str) -> list[tuple[date, date]]:
    found: list[tuple[date, date]] = []
    for match in ISO_DATE_RE.finditer(question):
        try:
            value = date(*(int(part) for part in match.groups()))
        except ValueError:
            continue
        found.append((value, value))
    occupied: list[tuple[int, int]] = []
    for match in K_DATE_RE.finditer(question):
        year, month, day_text = match.groups()
        try:
            year_i, month_i = int(year), int(month)
            if day_text is not None:
                value = date(year_i, month_i, int(day_text))
                found.append((value, value))
            else:
                found.append((date(year_i, month_i, 1), date(year_i, month_i, monthrange(year_i, month_i)[1])))
            occupied.append(match.span())
        except ValueError:
            continue
    for match in K_YEAR_RE.finditer(question):
        if any(start <= match.start() < end for start, end in occupied):
            continue
        try:
            year_i = int(match.group(1))
            found.append((date(year_i, 1, 1), date(year_i, 12, 31)))
        except ValueError:
            continue
    return found


def classify(question: str) -> tuple[str, str]:
    unavailable = re.search(
        r"\bREC\b|실제\s*정산\s*실적|정산\s*실적|설비\s*고장\s*이력|고장\s*이력", question, re.IGNORECASE
    )
    actual_unavailable = re.search(
        r"\bREC\b|\uC2E4\uC81C\s*\uC815\uC0B0\s*\uC2E4\uC801|\uC815\uC0B0\s*\uC2E4\uC801|"
        r"\uC124\uBE44\s*\uACE0\uC7A5\s*\uC774\uB825|\uACE0\uC7A5\s*\uC774\uB825",
        question,
        re.IGNORECASE,
    )
    actual_scope = re.search(
        r"\uBC1C\uC804\uB7C9|\uBC1C\uC804\s*\uC2E4\uC801|\uBC1C\uC804\s*\uD604\uD669|SMP|"
        r"\uBC1C\uC804\s*\uD6A8\uC728|\uC774\uC6A9\uB960",
        question,
        re.IGNORECASE,
    )
    if actual_unavailable and not actual_scope:
        return "out_of_scope", "refused"
    unavailable = unavailable or (actual_unavailable and not actual_scope)
    dates = explicit_dates(question)
    if unavailable and not re.search(r"발전량|기상|일사|일조|SMP|발전\s*효율|이용률", question, re.IGNORECASE):
        return "out_of_scope", "refused"
    if dates and all(end < SUPPORTED_START or start > SUPPORTED_END for start, end in dates):
        return "out_of_scope", "refused"
    return "in_scope" if dates else "ambiguous", "not_implemented"


def _schema_errors(answer: dict[str, Any]) -> list[str]:
    return schema_errors(answer)


def _figures_traceable(answer: dict[str, Any]) -> bool:
    """Check both numeric-summary coverage and figure-to-evidence links."""
    figures = answer.get("figures")
    evidence = answer.get("evidence")
    summary = answer.get("answer_summary")
    if not isinstance(figures, list) or not isinstance(evidence, list) or not isinstance(summary, str):
        return False

    for figure in figures:
        if not isinstance(figure, dict):
            return False
        source_ref = figure.get("source_ref")
        if isinstance(source_ref, bool) or not isinstance(source_ref, int):
            return False
        if not 0 <= source_ref < len(evidence):
            return False

    numeric_claims: list[Decimal] = []
    for token in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", summary):
        try:
            numeric_claims.append(Decimal(token.replace(",", "")))
        except InvalidOperation:
            return False

    figure_values: list[Decimal] = []
    for figure in figures:
        value = figure.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        try:
            figure_values.append(Decimal(str(value)))
        except InvalidOperation:
            return False
    return all(claim in figure_values for claim in numeric_claims)


def _caveats_applied(answer: dict[str, Any]) -> bool:
    """Apply the Seed-1 refusal caveat contract to the generated answer."""
    caveats = answer.get("data_caveats")
    if not isinstance(caveats, list):
        return False
    if answer.get("status") == "refused":
        return caveats == ["OUT_OF_SCOPE"] and answer.get("figures") == [] and answer.get("evidence") == []
    return "OUT_OF_SCOPE" not in caveats


def make_refused_answer(query_id: str, question: str, started: float) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "query_id": query_id,
        "question": question,
        "status": "refused",
        "answer_summary": "요청한 항목은 데이터 사전에 명시된 제공 범위 밖이므로 답변을 생성하지 않습니다.",
        "figures": [],
        "evidence": [],
        "data_caveats": ["OUT_OF_SCOPE"],
        "meta": {
            "model": "none",
            "prompt_version": "none",
            "generated_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
        },
        "validation": {
            "schema_ok": False,
            "figures_traceable": False,
            "caveats_applied": False,
            "rule_errors": [],
        },
    }
    answer["validation"]["figures_traceable"] = _figures_traceable(answer)
    answer["validation"]["caveats_applied"] = _caveats_applied(answer)
    errors = _schema_errors(answer)
    if not answer["validation"]["figures_traceable"]:
        errors.append("figures_not_traceable")
    if not answer["validation"]["caveats_applied"]:
        errors.append("caveats_not_applied")
    answer["validation"]["schema_ok"] = not errors
    answer["validation"]["rule_errors"] = errors
    return answer


def refused_answer(query_id: str, question: str, started: float) -> dict[str, Any]:
    """Compatibility entry point for callers that build one refusal in-process."""
    return make_refused_answer(query_id, question, started)


def _data_files(data_root: Path | None = None) -> dict[str, Path]:
    """Resolve the five public CSV inputs without silently choosing a duplicate."""
    return provided_files(data_root)


def _answer_figures(result: Any, plan: Any, formula: str | None = None) -> list[dict[str, Any]]:
    """Convert calculator output into the source schema without losing values.

    Each calculated item keeps its own identity: a ranked item is named rank_<n> and carries its own
    facility ID or group period; question-level facility and period fill in only when the item has
    none. Utilization is a ratio internally (01 이용률, e.g. 0.13) and becomes percent here, once.
    """
    unit = {
        "generation": "kWh",
        "utilization": "%",
        "smp": "원/kWh",
        "settlement_estimate": "원",
        "weather": "mm",
    }.get(plan.metric, "kWh")
    scale = 100 if plan.metric == "utilization" else 1
    if formula is None:
        formula = (
            "sum(generation_kwh*SMP_weekly_07to18)"
            if plan.metric == "settlement_estimate"
            else f"{plan.operation or 'value'}({plan.metric or 'data'})"
        )
    figures: list[dict[str, Any]] = []
    for item in result.figures[:8]:
        value = item.get("value") if isinstance(item, dict) else None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if "rank" in item:
            name = f"rank_{item['rank']}" + (f"_{item['group']}" if item.get("group") else "")
        else:
            name = str(
                item.get("name")
                or item.get("metric")
                or item.get("group")
                or item.get("week")
                or item.get("month")
                or item.get("date")
                or "result"
            )
        figure = {"name": name, "value": value * scale, "unit": unit, "formula": formula, "source_ref": 0}
        if item.get("facility_id"):
            figure["facility_id"] = item["facility_id"]
        elif plan.facility_ids:
            figure["facility_id"] = plan.facility_ids[0] if len(plan.facility_ids) == 1 else "ALL"
        period_start = item.get("period_start") or plan.date_start
        period_end = item.get("period_end") or plan.date_end
        if period_start:
            figure["period_start"] = period_start
        if period_end:
            figure["period_end"] = period_end
        figures.append(figure)
    return figures


def grounded_answer(query_id: str, question: str, started: float) -> dict[str, Any] | None:
    """Build one grounded answer when the generic runtime planner supports it."""
    if len(question.strip()) < 20:
        return None
    files = _data_files()
    planner = QueryPlanner(files["00"])
    plan = planner.plan(question, query_id)
    if plan.status == "out_of_scope":
        return make_refused_answer(query_id, question, started)
    if plan.status != "ready":
        # Missing facility means an all-facility question, not an unsupported one.
        if plan.metric not in {"generation", "utilization", "settlement_estimate"}:
            return None
        plan = plan.__class__(
            plan.query_id,
            (),
            plan.date_start,
            plan.date_end,
            plan.metric,
            plan.operation,
            plan.grouping,
            plan.comparison,
            plan.explanation_required,
            "ready",
            None,
            plan.aliases,
        )

    facilities = list(plan.facility_ids) or None
    if facilities and plan.metric in {"generation", "utilization", "settlement_estimate"}:
        rows = read_csv(files["01"])
        if any(facility.endswith(("06", "07")) for facility in facilities) or not any(
            facility in row.values() for facility in facilities for row in rows
        ):
            result = CalculationResult(
                None,
                [],
                [
                    {
                        "source_file": files["01"].name,
                        "filter": f"facility_id in {facilities} and {plan.date_start}<={files['01'].name} date<={plan.date_end}",
                        "columns": [],
                        "row_count": 0,
                    }
                ],
                ["SHORT_HISTORY_FACILITY"],
                "partial",
            )
            return build_answer(query_id, question, result)
    formula = None
    if plan.metric == "generation":
        operation, grouping = plan.operation, plan.grouping
        start, end = plan.date_start, plan.date_end
        if grouping is not None and grouping not in GENERATION_GROUPINGS:
            return None  # e.g. season: the data contract defines no season boundaries
        if operation == "rank":
            if grouping is None:
                # Two or more named facilities: rank among them. One or none: rank all facilities.
                scope = facilities if facilities and len(facilities) > 1 else None
                result = rank_facilities(files["01"], start, end, facilities=scope)
                formula = "rank(sum(generation)) by facility"
            elif grouping == "month":
                result = rank_generation_groups(files["01"], start, end, facilities, "month")
                formula = "rank(sum(generation)) by month"
            else:
                return None
        elif operation == "average":
            # Daily total per date (facilities summed), then the mean over observed dates.
            if grouping is None:
                result = daily_generation_average(files["01"], start, end, facilities)
                formula = "average(generation)"
            else:
                result = grouped_generation(files["01"], start, end, facilities, grouping, "average")
                formula = f"average(generation) by {grouping}"
        elif grouping is not None or operation == "trend":
            grouping = grouping or "month"
            result = grouped_generation(files["01"], start, end, facilities, grouping, "sum")
            formula = f"sum(generation) by {grouping}"
        else:
            result = generation_sum(files["01"], start, end, facilities)
            formula = "sum(generation)"
    elif plan.metric == "utilization":
        result = average_utilization(files["01"], plan.date_start, plan.date_end, facilities)
        formula = "average(utilization) x 100"
    elif plan.metric == "smp":
        result = weekly_smp_average(files["03"], plan.date_start, plan.date_end)
        formula = "average(smp) by week"
    elif plan.metric == "settlement_estimate":
        result = estimated_settlement(files["01"], files["03"], plan.date_start, plan.date_end, facilities)
    elif plan.metric == "weather":
        if plan.date_start and plan.date_start.startswith("2026"):
            result = CalculationResult(
                None,
                [],
                [
                    {
                        "source_file": files["04"].name,
                        "filter": f"date range {plan.date_start}..{plan.date_end}; weather rows unavailable",
                        "columns": [],
                        "row_count": 0,
                    }
                ],
                ["NO_WEATHER_2026"],
                "partial",
            )
        else:
            result = weather_daily(files["04"], plan.date_start, plan.date_end, facilities[0] if facilities else None)
    else:
        return None

    result = result.__class__(
        result.value, _answer_figures(result, plan, formula), result.evidence, result.data_caveats, result.status
    )
    if plan.metric == "weather" and "NO_WEATHER_2026" in result.data_caveats:
        result = result.__class__(result.value, result.figures, result.evidence, result.data_caveats, "partial")
    if not result.figures and result.status not in {"refused", "partial"}:
        return None
    return build_answer(query_id, question, result)


def publish_answer(output: Path, answer: dict[str, Any]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    final = output / f"{answer['query_id']}.json"
    fd, temp_name = tempfile.mkstemp(prefix=f".{answer['query_id']}.", suffix=".tmp", dir=output)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(answer, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # Restricted Windows environments may allow normal writes while
        # denying hard-link creation.  Windows rename is atomic within the
        # same volume and refuses an existing destination, so it preserves
        # the no-replace contract.  POSIX rename may replace a destination;
        # keep hard-link publication there.
        if os.name == "nt":
            temp.rename(final)
        else:
            os.link(temp, final)
    except FileExistsError as exc:
        raise RuntimeError("output_conflict") from exc
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


class AnswerError(Exception):
    """답을 만들지 못함. code·exit_code 는 run_batch 의 stderr JSON·종료 코드 계약과 같다."""

    def __init__(self, code: str, message: str, classification: str | None, exit_code: int) -> None:
        super().__init__(message)
        self.code, self.message, self.classification, self.exit_code = code, message, classification, exit_code


NOT_IMPLEMENTED_MESSAGE = "\ud574\ub2f9 \ubc94\uc704\uc758 \ub2f5\ubcc0 \uae30\ub2a5\uc774 \uc544\uc9c1 \uad6c\ud604\ub418\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4."


def answer(query_id: str, question: str) -> dict[str, Any]:
    """질문 하나에 06 스키마 답을 만든다(파일 입출력 없음). 백엔드가 같은 프로세스에서 부르는 진입점.

    실패하면 AnswerError(not_implemented·other_error·schema_invalid)를 던진다.
    """
    started = time.perf_counter()
    classification, result = classify(question)
    if result == "refused":
        built = make_refused_answer(query_id, question, started)
    else:
        try:
            built = grounded_answer(query_id, question, started)
        except Exception as exc:
            raise AnswerError("other_error", str(exc), classification, 7) from exc
        if built is None:
            raise AnswerError("not_implemented", NOT_IMPLEMENTED_MESSAGE, classification, 3)
    if not built["validation"]["schema_ok"]:
        raise AnswerError("schema_invalid", "generated answer does not match the source schema", classification, 5)
    return built


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    parsed = parse_input(Path(args.input))
    if parsed[0] is None:
        return emit_error("invalid_input", parsed[1], None, "invalid", 2)
    query_id, question = parsed
    try:
        built = answer(query_id, question)
    except AnswerError as exc:
        return emit_error(exc.code, exc.message, query_id, exc.classification, exc.exit_code)
    classification = classify(question)[0]
    try:
        publish_answer(Path(args.output), built)
    except RuntimeError:
        return emit_error("output_conflict", "output file already exists", query_id, classification, 4)
    except Exception as exc:
        return emit_error("unexpected_error", str(exc), query_id, classification, 7)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
