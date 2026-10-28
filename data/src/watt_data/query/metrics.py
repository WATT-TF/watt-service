"""도구 인자 enum과 지표 표(원천 파일·열·06 단위). 지표·enum을 바꿀 때 이 파일만 고친다.

확정 스키마: docs/guides/도구_인자_스키마_초안.md. 이름·enum을 바꾸면 gemma 재학습이 필요하다.
단위는 06 스키마 단위 enum(`watt_contracts.UNITS`)에 있는 것만 쓴다. 06 단위로 낼 수 없는 지표는 조건 전용이다.
"""

from __future__ import annotations

from dataclasses import dataclass

from watt_contracts import UNITS

GENERATION, WEATHER, SMP, INTEGRATED, MASTER = "01", "02", "03", "04", "00"


@dataclass(frozen=True)
class Metric:
    """호출 인자로 쓰는 지표 하나.

    - `source`: 원천 파일 접두어(00~04). `column`: 그 파일의 열. 계산 지표는 `column` 대신 `formula`.
    - `unit`: 06 단위. None이면 답변 수치로 낼 수 없어 조건 지표로만 쓴다(쟁점 B).
    - `per_facility`: 설비별 값인지(발전량·이용률·추정정산액). 날짜당 1개 값이면 False(기상·SMP).
    """

    name: str
    source: str
    column: str | None
    unit: str | None
    per_facility: bool
    formula: str = ""

    def __post_init__(self) -> None:
        if self.unit is not None and self.unit not in UNITS:
            raise ValueError(f"{self.name}: 06 단위 enum에 없는 단위 {self.unit!r}")
        if self.column is None and not self.formula:
            raise ValueError(f"{self.name}: 열이나 계산식 중 하나가 필요하다")


FACILITY_METRICS = (
    Metric("발전량", GENERATION, "발전량_kWh", "kWh", True),
    # 이용률 % = 열(소수) 단순평균 × 100. 용량 가중 없음
    Metric("이용률", GENERATION, "이용률", "%", True),
    # 추정정산액 = 01 발전량 × 03 SMP_주간평균_07to18(같은 일자)의 합. 04 `추정정산액_원`은 이 값을 행마다 정수로 반올림한 열이라
    # 반올림 전 값을 쓰려고 01·03에서 직접 계산한다
    Metric("추정정산액", GENERATION, None, "원", True, formula="sum(일별 발전량_kWh × 같은 일자 SMP_주간평균_07to18)"),
)
# 일사량 열. 이 열을 쓰는 지표는 일사 관측 시작일 이전 기간에 값이 없다(caveat 판정 재료 `irradiance_requested`)
IRRADIANCE_COLUMN = "일사합_MJm2"
WEATHER_OUTPUT_METRICS = (
    Metric("일사량", WEATHER, IRRADIANCE_COLUMN, "MJ/m2", False),
    Metric("일조시간", WEATHER, "일조합_hr", "hr", False),
    Metric("강수량", WEATHER, "강수량_mm", "mm", False),
    Metric("평균기온", WEATHER, "평균기온_C", "°C", False),
    Metric("최고기온", WEATHER, "최고기온_C", "°C", False),
    Metric("최저기온", WEATHER, "최저기온_C", "°C", False),
    Metric("평균습도", WEATHER, "평균습도_pct", "%", False),
)
# 06 단위 enum에 m/s·전운량 단위가 없어 수치로 낼 수 없다. 날짜를 고르는 조건으로만 쓴다(쟁점 B).
WEATHER_CONDITION_ONLY = (
    Metric("평균풍속", WEATHER, "평균풍속_ms", None, False),
    Metric("평균전운량", WEATHER, "평균전운량", None, False),
)
SMP_METRIC = Metric("SMP", SMP, "SMP_주간평균_07to18", "원/kWh", False)
EFFICIENCY_METRICS = (
    Metric("kwh_per_mj", INTEGRATED, None, "kWh/MJ", True, formula="Σ발전량_kWh ÷ Σ일사합_MJm2"),
    Metric("kwh_per_kw_mj", INTEGRATED, None, "kWh/kW/MJ", True, formula="Σ발전량_kWh ÷ Σ(설비용량_kW × 일사합_MJm2)"),
)

OUTPUT_METRICS = (*FACILITY_METRICS, *WEATHER_OUTPUT_METRICS, SMP_METRIC)
CONDITION_METRICS = (*WEATHER_OUTPUT_METRICS, *WEATHER_CONDITION_ONLY, SMP_METRIC)
CAPACITY_METRICS = (FACILITY_METRICS[1], *EFFICIENCY_METRICS)
RANKING_METRICS = (*OUTPUT_METRICS, *EFFICIENCY_METRICS)

METRICS = {m.name: m for m in (*OUTPUT_METRICS, *WEATHER_CONDITION_ONLY, *EFFICIENCY_METRICS)}

# SMP 종류 → 03 열. 사용한 열 이름을 formula에 그대로 쓴다
SMP_KINDS = {
    "주간평균": "SMP_주간평균_07to18",
    "일가중평균": "SMP_일가중평균_KPX",
    "단순평균": "SMP_단순평균",
    "최대": "SMP_최대",
    "최소": "SMP_최소",
}
AGGREGATIONS = ("sum", "mean", "max", "min")
OPERATORS = (">=", ">", "<=", "<")
ORDERS = ("top", "bottom")
VALUE_BASES = ("보정", "원본")
HEADQUARTERS = ("보령발전본부", "신보령발전본부")
INSTALL_TYPES = ("지상형", "수상형", "건물형")
REFUSE_REASONS = ("item_not_in_data", "period_out_of_range")
RANKING_N_MIN, RANKING_N_MAX, RANKING_N_DEFAULT = 1, 31, 10


def uses_irradiance(metric: Metric) -> bool:
    return metric.column == IRRADIANCE_COLUMN


def names(metrics: tuple[Metric, ...]) -> list[str]:
    return [m.name for m in metrics]
