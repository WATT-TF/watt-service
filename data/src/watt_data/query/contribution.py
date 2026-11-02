"""기여 분석 — DEC-20261031-01 결정 4~7. 월 정산액이 가장 큰 달에서 발전량과 SMP 중 어느 쪽 몫이 큰가.

입력은 같은 기간의 `get_monthly_series` 결과 세 개(추정정산액·발전량·SMP)다. 정산액·발전량은 같은 설비다.
어떤 세 호출을 고를지(발동 조건)와 figure 조립은 답 조립이 한다. 이 모듈은 값 계산과 "기여를 나눌 수 있는가"만 정한다.

- 대상 달 = 정산액 시계열의 `최고 월`(같은 값이면 가장 이른 달, 도구 규칙). 기준 = 같은 기간의 월평균(달 값의 단순평균).
- 정산액 비 = 그 달 정산액 ÷ 월평균 정산액, 발전량 비 = 그 달 발전량 ÷ 월평균 발전량.
- 발전량 가중 SMP 비 = (그 달 정산액 ÷ 그 달 발전량) ÷ (기간 정산액 합 ÷ 기간 발전량 합).
  가중 SMP를 정산액 ÷ 발전량으로 정의했으므로 정산액 비 = 발전량 비 × 가중 SMP 비는 정의상 성립한다(데이터 검증이 아님).
- 몫(로그 분해, %) = ln(발전량 비) ÷ ln(정산액 비) × 100, ln(가중 SMP 비) ÷ ln(정산액 비) × 100. 두 몫의 합은 100이다.
  한쪽 비가 1보다 작으면 그 몫은 음수이고 다른 몫은 100을 넘는다.
- 비교에 쓴 값도 낸다(사측 회신 2026-11-02 "비교에 쓴 발전량·SMP 값은 모두 figures에"): 추정정산액 월평균·발전량 월평균,
  발전량 가중 SMP(그 달·기간, 원/kWh). 그 달 정산액·발전량은 시계열의 달 행이 이미 figure다.
- 표시용 SMP(그 달·기간의 날짜 단순평균)는 SMP 시계열의 도구 값 그대로라 여기서 내지 않는다. 가중 SMP는 분해에만 쓴다.

못 나누는 경우(`reason`, 답 조립이 status를 answered → partial로 낮추는 재료, 결정 6):
- `not_derivable`: 세 호출 중 실제 계산 기간이 요청 기간보다 짧은 호출이 있다(`compare.derivable`: 지원 범위 잘림, 기간 도중
  설비 합류, 지표 제공 기간). 값을 내지 않는다.
- `months_differ`: 세 시리즈의 달 집합이 다르거나 비었다. 값을 내지 않는다.
- `invalid_value`: 그 달 또는 기간의 정산액·발전량이 0 이하라 나눗셈·로그를 할 수 없다. 값을 내지 않는다.
- `no_change`: 정산액 비가 1이다(모든 달 정산액이 같거나 한 달뿐, ln 0). 비교 값 4개와 비 3개만 내고 몫은 내지 않는다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from . import metrics as m
from .capacity_change import capacity_changed
from .common import ToolResult, ValueRow
from .compare import RATIO_UNIT, derivable
from .frames import Frames
from .tools.monthly import LABEL_HIGH, LABEL_LOW, PERIOD_LABELS
from .tools.monthly import SPEC as MONTHLY

Reason = Literal["not_derivable", "months_differ", "invalid_value", "no_change"]
REASONS: tuple[str, ...] = ("not_derivable", "months_differ", "invalid_value", "no_change")
SHARE_UNIT = "%"
GENERATION, _, SETTLEMENT = m.FACILITY_METRICS
BASIS = "기준 = 같은 기간의 월평균(달 값의 단순평균)"


@dataclass(frozen=True)
class Contribution:
    """기여 분석 결과.

    `values`: figure 재료. 순서는 비교에 쓴 값 4개(추정정산액 월평균·발전량 월평균·발전량 가중 SMP 그 달·기간),
    비 3개(정산액 비·발전량 비·발전량 가중 SMP 비), 몫 2개(발전량 몫·SMP 몫)다(`no_change`면 몫 없이 7개).
    설비·기간은 None이고(그 달과 기간 전체에 걸친 값), `evidence`는 **정산액 호출**의 근거 줄 인덱스다.
    `reason`: 몫(또는 전부)을 내지 않은 이유, 다 냈으면 None. `capacity_changed`: 정산액·발전량 호출의 계산 기간 안
    등록 용량 변경 여부(결정 7, `reason`과 무관하게 채운다).
    """

    month: str | None
    values: tuple[ValueRow, ...]
    reason: Reason | None
    capacity_changed: bool

    def __post_init__(self) -> None:
        if self.reason is not None and self.reason not in REASONS:
            raise ValueError(f"알 수 없는 기여 분석 사유: {self.reason}")


def contribution(settlement: ToolResult, generation: ToolResult, smp: ToolResult, frames: Frames) -> Contribution:
    """세 월별 시계열로 기여 분석을 한다. 입력이 같은 기간의 세 시계열이 아니면 `ValueError`(답 조립의 짝 선택 오류)."""
    _check_inputs(settlement, generation, smp)
    changed = capacity_changed(settlement, frames) or capacity_changed(generation, frames)
    if not all(derivable(result, frames) for result in (settlement, generation, smp)):
        return Contribution(None, (), "not_derivable", changed)
    settled, generated, prices = _months(settlement), _months(generation), _months(smp)
    if not settled or settled.keys() != generated.keys() or settled.keys() != prices.keys():
        return Contribution(None, (), "months_differ", changed)
    top = next(row for row in settlement.values if row.label == LABEL_HIGH)
    month = top.period_start.isoformat()[:7] if top.period_start else ""
    s_month, g_month = settled.get(month, 0.0), generated.get(month, 0.0)
    s_total, g_total, count = sum(settled.values()), sum(generated.values()), len(settled)
    if min(s_month, g_month, s_total, g_total) <= 0:
        return Contribution(month, (), "invalid_value", changed)
    s_mean, g_mean = s_total / count, g_total / count
    p_month, p_total = s_month / g_month, s_total / g_total
    settle, gen, price = s_month / s_mean, g_month / g_mean, p_month / p_total
    weighted = "발전량 가중 SMP(정산액 ÷ 발전량, 날짜 단순평균 SMP와 다름)"
    inputs = (
        _row(
            f"{SETTLEMENT.name} 월평균({count}개월)",
            s_mean,
            SETTLEMENT.unit,
            f"기간 {SETTLEMENT.name} 합 ÷ {count}개월, {BASIS}",
            top,
        ),
        _row(
            f"{GENERATION.name} 월평균({count}개월)",
            g_mean,
            GENERATION.unit,
            f"기간 {GENERATION.name} 합 ÷ {count}개월, {BASIS}",
            top,
        ),
        _row(
            f"발전량 가중 SMP({month})",
            p_month,
            m.SMP_METRIC.unit,
            f"그 달 {SETTLEMENT.name} ÷ 그 달 {GENERATION.name}, {weighted}",
            top,
        ),
        _row(
            "발전량 가중 SMP(기간)",
            p_total,
            m.SMP_METRIC.unit,
            f"기간 {SETTLEMENT.name} 합 ÷ 기간 {GENERATION.name} 합, {weighted}",
            top,
        ),
    )
    ratios = (
        _row(
            f"정산액 비({month} ÷ 월평균)",
            settle,
            RATIO_UNIT,
            f"그 달 {SETTLEMENT.name} ÷ 월평균({count}개월), {BASIS}",
            top,
        ),
        _row(
            f"발전량 비({month} ÷ 월평균)",
            gen,
            RATIO_UNIT,
            f"그 달 {GENERATION.name} ÷ 월평균({count}개월), {BASIS}",
            top,
        ),
        _row(
            f"발전량 가중 SMP 비({month} ÷ 기간)",
            price,
            RATIO_UNIT,
            f"(그 달 {SETTLEMENT.name} ÷ 그 달 {GENERATION.name}) ÷ (기간 {SETTLEMENT.name} 합 ÷ 기간 {GENERATION.name} 합)",
            top,
        ),
    )
    if math.isclose(settle, 1.0, rel_tol=1e-9):
        return Contribution(month, (*inputs, *ratios), "no_change", changed)
    how = f"로그 분해(정산액 비 = 발전량 비 × 발전량 가중 SMP 비), {BASIS}"
    shares = (
        _row(
            f"발전량 몫({month})",
            math.log(gen) / math.log(settle) * 100,
            SHARE_UNIT,
            f"ln(발전량 비) ÷ ln(정산액 비) × 100, {how}",
            top,
        ),
        _row(
            f"SMP 몫({month})",
            math.log(price) / math.log(settle) * 100,
            SHARE_UNIT,
            f"ln(발전량 가중 SMP 비) ÷ ln(정산액 비) × 100, {how}",
            top,
        ),
    )
    return Contribution(month, (*inputs, *ratios, *shares), None, changed)


def _check_inputs(settlement: ToolResult, generation: ToolResult, smp: ToolResult) -> None:
    expected = ((settlement, SETTLEMENT.name), (generation, GENERATION.name), (smp, m.SMP_METRIC.name))
    for result, metric in expected:
        if result.tool != MONTHLY.name or result.usage.metrics != (metric,):
            raise ValueError(f"{MONTHLY.name}({metric}) 결과가 아니다: {result.tool} {result.usage.metrics}")
    spans = {(r.usage.start, r.usage.end) for r in (settlement, generation, smp)}
    if len(spans) != 1:
        raise ValueError(f"세 호출의 계산 기간이 다르다: {sorted(spans, key=str)}")
    if settlement.members != generation.members:
        raise ValueError("정산액·발전량 호출의 설비가 다르다")


def _months(result: ToolResult) -> Mapping[str, float]:
    """달 행(`YYYY-MM`)의 값. 최고·최저 월 행, 기간 전체 행과 값이 없는 행은 뺀다."""
    return {
        row.label: row.value
        for row in result.values
        if row.label not in (LABEL_HIGH, LABEL_LOW, *PERIOD_LABELS.values()) and row.value is not None
    }


def _row(label: str, value: float, unit: str, formula: str, top: ValueRow) -> ValueRow:
    return ValueRow(label, value, unit, formula, evidence=top.evidence)
