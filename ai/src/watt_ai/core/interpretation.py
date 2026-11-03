"""원인 해석 문장(06 `interpretation`, "추정" 필수). 질문이 이유를 묻고 두 기간 비교에 기상 비교 호출이 붙었을 때만 쓴다.

계획 바로잡기(`planning.repair_reason`)가 더한 기상 호출과 비교한 두 호출의 대표 값(`compare.representative`)을 쓴다.
숫자를 계산하지 않는다. 값은 호출 결과를 표시 자릿수로 옮기고, 두 값의 크고 작음만 본다.
고온 효율 저하는 데이터 밖 일반 지식이라 "추정"으로 쓰고, 제공 데이터만으로 원인을 판정하지 않는다고 밝힌다.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from datetime import date

from watt_data.query.common import ToolResult, ValueRow
from watt_data.query.compare import representative
from watt_data.query.metrics import EFFICIENCY_METRICS

from .execution import ExecutedCall
from .planning.repair_months import _span
from .planning.repair_reason import ASKS_REASON, REASON_WEATHER, WEATHER, compared_spans
from .summary_format import korean_period, quantity

MAX_CHARS = 400  # 06 스키마 interpretation 상한
TEMPERATURE = "평균기온"
_EFFICIENCY = frozenset(m.name for m in EFFICIENCY_METRICS)
_MORE, _LESS = (
    {"평균전운량": "구름이 많았고", "강수량": "비가 많았고"},
    {"평균전운량": "구름이 적었고", "강수량": "비가 적었고"},
)
_HEAT = "기온이 높으면 태양광 모듈의 변환 성능이 떨어지는 경향이 있어 이것이 한 원인일 수 있습니다."
_NOT_HEAT = "평균기온이 더 높지 않아 고온 효율 저하로는 설명되지 않습니다."
_LIMIT = "제공 데이터만으로 원인을 판정할 수는 없습니다."

Span = tuple[date, date]


def interpret(question: str, executed: Sequence[ExecutedCall]) -> str | None:
    if not ASKS_REASON.search(unicodedata.normalize("NFKC", question)):
        return None
    ok = [e for e in executed if isinstance(e.result, ToolResult)]
    spans = compared_spans([e.call for e in ok])
    if not spans:
        return None
    compared = [_representative(ok, span) for span in spans]
    weather = {metric: [_weather(ok, metric, span) for span in spans] for metric, _ in REASON_WEATHER}
    if None in compared or None in weather[TEMPERATURE]:
        return None
    (a, b), (ta, tb) = compared, weather[TEMPERATURE]
    if a.value == b.value:
        return None
    low, high = (1, 0) if b.value < a.value else (0, 1)
    periods = [korean_period(*span) for span in spans]
    temps = (ta, tb)
    name = _metric_name(ok, spans[low])
    head = f"추정: {periods[low]}의 {name}이 {periods[high]}보다 낮았습니다."
    temperature = (
        f"같은 기간 {TEMPERATURE}은 {quantity(temps[low].value, temps[low].unit)}로 "
        f"{periods[high]}의 {quantity(temps[high].value, temps[high].unit)}보다 "
    )
    if temps[low].value > temps[high].value:
        reason = f"{temperature}높았습니다. {_HEAT}"
    else:
        reason = f"{temperature}높지 않았습니다. {_NOT_HEAT}"
    weather_line = _other_weather(weather, low, high, periods[low])
    # 넘치면 문장 단위로 줄인다(글자로 자르면 숫자가 끊긴다). 그래도 넘치면 해석을 내지 않는다
    for parts in ((head, reason, weather_line, _LIMIT), (head, reason, _LIMIT)):
        text = " ".join(part for part in parts if part)
        if len(text) <= MAX_CHARS:
            return text
    return None


def reason_calls(question: str, executed: Sequence[ExecutedCall]) -> frozenset[int]:
    """해석 근거로 쓴 기상 호출의 `executed` 위치. 해석을 쓰지 않으면 비어 있다(요약이 넘칠 때 먼저 미룬다)."""
    if interpret(question, executed) is None:
        return frozenset()
    ok = [e for e in executed if isinstance(e.result, ToolResult)]
    spans = set(compared_spans([e.call for e in ok]))
    metrics = {metric for metric, _ in REASON_WEATHER}
    return frozenset(
        i
        for i, item in enumerate(executed)
        if item.call.tool == WEATHER and item.call.args.get("metric") in metrics and _span(item.call) in spans
    )


def _representative(executed: Sequence[ExecutedCall], span: Span) -> ValueRow | None:
    for item in executed:
        if item.call.tool != WEATHER and _span(item.call) == span and isinstance(item.result, ToolResult):
            row = representative(item.result)
            if row is not None and row.value is not None:
                return row
    return None


def _weather(executed: Sequence[ExecutedCall], metric: str, span: Span) -> ValueRow | None:
    for item in executed:
        if item.call.tool == WEATHER and item.call.args.get("metric") == metric and _span(item.call) == span:
            rows = [r for r in item.result.values if r.value is not None] if isinstance(item.result, ToolResult) else []
            return rows[0] if rows else None
    return None


def _metric_name(executed: Sequence[ExecutedCall], span: Span) -> str:
    for item in executed:
        if item.call.tool != WEATHER and _span(item.call) == span and isinstance(item.result, ToolResult):
            metrics = item.result.usage.metrics
            if metrics and metrics[0] in _EFFICIENCY:
                return "일사량 대비 발전 효율"
            if metrics:
                return metrics[0]
    return "값"


def _other_weather(weather: dict[str, list[ValueRow | None]], low: int, high: int, period: str) -> str:
    """기온 밖 항목의 차이(크고 작음만). 값이 없거나 같으면 쓰지 않는다."""
    parts = []
    for metric in _MORE:
        pair = weather.get(metric) or []
        if len(pair) == 2 and pair[low] is not None and pair[high] is not None and pair[low].value != pair[high].value:
            parts.append(_MORE[metric] if pair[low].value > pair[high].value else _LESS[metric])
    if not parts:
        return ""
    return f"{period}은 {' '.join(parts).removesuffix('고')}습니다."
