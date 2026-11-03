"""운영보고서 그래프 좌표(SVG). 입출력 없는 순수 함수만 둔다. 템플릿은 여기서 받은 좌표를 그리기만 한다.

시안(docs/guides/운영보고서_BE전달/design/render_sample.py bar_chart·line_chart)과 같은 배치다. 값을 계산하지 않고
막대 높이만 value 에 비례시킨다. 값 라벨은 본문의 display 문자열을 그대로 쓴다.
A4 폭에서 9pt 라벨이 겹치지 않게, 묶음(이번·비교)이면 이번 값만 묶음 가운데 위에 단다(모든 값은 표에 있다).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

CURRENT, COMPARE, LINE, LIGHT = "#1466db", "#b7c0cd", "#0052eb", "#a9cdf5"
COMPARE_STRONG = "#8592a6"  # 13개월 전년 동월 막대(옅은 달 막대와 구별)
UP, DOWN, MUTED = "#c8423a", "#2f62b8", "#64748b"  # 증감 그림: 증가 빨강 · 감소 파랑(한글 보고서 그림과 같음)
TOP_PAD, BOTTOM_PAD, LEFT = 16, 26, 60


@dataclass(frozen=True)
class Bar:
    x: float
    y: float
    w: float
    h: float
    color: str


@dataclass(frozen=True)
class Text:
    x: float
    y: float
    text: str
    anchor: str = "middle"
    current: bool = False  # 이번 값 라벨(굵게)
    color: str | None = None  # 글자색(없으면 템플릿 기본색)


@dataclass(frozen=True)
class Chart:
    width: int
    height: int
    grid: list[tuple[float, float, str]] = field(default_factory=list)  # (y, 축 라벨 y, 눈금 글자)
    bars: list[Bar] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)
    legend: list[tuple[str, str]] = field(default_factory=list)  # (색, 이름)
    lines: list[list[tuple[float, float]]] = field(default_factory=list)  # 꺾은선 구간(자료 없는 달에서 끊긴다)
    dots: list[tuple[float, float]] = field(default_factory=list)  # 꺾은선 점


def nice_top(x: float, steps: int = 4) -> float:
    """눈금 steps 칸이 깔끔한 수가 되도록 위 끝을 고른다(예: 4칸 0·300·600·900·1,200). 늘 x 이상.
    칸 크기를 먼저 고르고 steps 배 한다(위 끝을 고른 뒤 줄이면 x 보다 작아질 수 있다)."""
    step = x / steps
    p = 10 ** math.floor(math.log10(step))
    return steps * next(m * p for m in (1, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * p >= step)


def tick(value: float) -> str:
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 else f"{value:,.1f}"


def bar_chart(
    labels: Sequence[str],
    current: Sequence[float | None],
    current_display: Sequence[str],
    compare: Sequence[float | None] | None = None,
    legend: Sequence[str] = (),
    width: int = 695,
    height: int = 150,
    label_at: Collection[int] | None = None,
    highlight: Mapping[int, str] | None = None,
) -> Chart:
    """막대 그래프. compare 가 있으면 이번·비교 묶음, 값이 없는 날은 가운점(·)만 찍는다.
    label_at 이 있으면 그 위치에만 값 라벨을 단다(13개월처럼 막대가 좁을 때. 모든 값은 표에 있다).
    highlight 가 있으면 그 위치 막대만 그 색으로, 나머지는 옅은 색으로 그린다(13개월: 당월·전년 동월만 진하게)."""
    values = [v for v in [*current, *(compare or [])] if v is not None and v > 0]
    top = nice_top(max(values) * 1.12) if values else 1.0
    plot_h = height - BOTTOM_PAD - TOP_PAD
    n = len(labels)
    group_w = (width - LEFT - 6) / n
    bar_w = group_w * (0.34 if compare else 0.56)
    chart = Chart(width, height)
    for k in range(5):
        y = TOP_PAD + plot_h * k / 4
        chart.grid.append((round(y, 1), round(y + 3, 1), tick(top * (1 - k / 4))))
    for i, label in enumerate(labels):
        x0 = LEFT + group_w * i + (group_w - (bar_w * 2 + 3 if compare else bar_w)) / 2
        tallest = 0.0
        for j, series in enumerate((current, compare)):
            if series is None:
                continue
            x = x0 + j * (bar_w + 3)
            value = series[i]
            if value is None:
                chart.texts.append(Text(round(x + bar_w / 2, 1), round(TOP_PAD + plot_h - 3, 1), "·"))
                continue
            h = plot_h * max(value, 0) / top
            tallest = max(tallest, h)
            color = COMPARE if j == 1 else CURRENT if highlight is None else highlight.get(i, LIGHT)
            chart.bars.append(Bar(round(x, 1), round(TOP_PAD + plot_h - h, 1), round(bar_w, 1), round(h, 1), color))
        if current[i] is not None and (label_at is None or i in label_at):
            y = TOP_PAD + plot_h - tallest - 4
            chart.texts.append(Text(round(LEFT + group_w * i + group_w / 2, 1), round(y, 1), current_display[i],
                                    current=True))  # fmt: skip
        chart.texts.append(Text(round(LEFT + group_w * i + group_w / 2, 1), height - 8, label))
    chart.legend.extend(zip((CURRENT, COMPARE), legend, strict=False))
    return chart


def line_chart(
    labels: Sequence[str],
    values: Sequence[float | None],
    displays: Sequence[str],
    label_at: Collection[int] | None = None,
    width: int = 695,
    height: int = 150,
) -> Chart:
    """꺾은선 그래프. 값이 없는 칸(None)은 점을 찍지 않고 선을 끊는다(0으로 잇지 않음). 눈금은 3칸."""
    present = [v for v in values if v is not None]
    top = nice_top(max(present) * 1.15, steps=3) if present and max(present) > 0 else 1.0
    plot_h = height - BOTTOM_PAD - 24
    n = len(labels)
    group_w = (width - LEFT - 6) / n  # 막대 그래프와 같은 칸 가운데(위아래 그래프의 달이 같은 세로줄)
    chart = Chart(width, height)
    for k in range(4):
        y = 24 + plot_h * k / 3
        chart.grid.append((round(y, 1), round(y + 3, 1), tick(top * (1 - k / 3))))
    run: list[tuple[float, float]] = []
    for i, (label, value) in enumerate(zip(labels, values, strict=True)):
        x = LEFT + group_w * (i + 0.5)
        chart.texts.append(Text(round(x, 1), height - 6, label))
        if value is None:
            if run:
                chart.lines.append(run)
            run = []
            continue
        point = (round(x, 1), round(24 + plot_h * (1 - value / top), 1))
        run.append(point)
        chart.dots.append(point)
        if label_at is None or i in label_at:
            anchor, dx = ("start", 4) if i == 0 else ("end", -4) if i == n - 1 else ("middle", 0)
            # 양 끝 값 글자: 이웃 점이 더 높으면 선이 글자 자리를 지나가므로 점 아래에 둔다(아래 축과 겹치면 위)
            near = values[1] if i == 0 and n > 1 else values[i - 1] if i == n - 1 and n > 1 else None
            y = point[1] + 15 if near is not None and near > value else point[1] - 7
            if y > height - BOTTOM_PAD - 2:
                y = point[1] - 7
            chart.texts.append(Text(round(x + dx, 1), round(y, 1), displays[i], anchor, current=True))
    if run:
        chart.lines.append(run)
    return chart


@dataclass(frozen=True)
class ChangeChart:
    """가로 막대 증감률 그림. 0% 세로선 왼쪽은 감소, 오른쪽은 증가."""

    width: int
    height: int
    plot: tuple[float, float]  # 막대 영역 위·아래 y
    zero: float  # 0% 세로선 x
    ticks: list[tuple[float, str]] = field(default_factory=list)  # (x, 눈금 글자) 세로 보조선
    labels: list[Text] = field(default_factory=list)  # 막대 이름(왼쪽 칸)
    bars: list[Bar] = field(default_factory=list)
    values: list[Text] = field(default_factory=list)  # 막대 끝 값(display 그대로)


def change_step(span: float) -> float:
    """증감률 눈금 간격: 1·2·2.5·5 × 10ⁿ 중 범위를 4칸 안에 담는 가장 작은 값(한글 그림과 같음)."""
    raw = max(span, 1e-9) / 4
    base = 10 ** math.floor(math.log10(raw))
    return next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= raw)


def pct_tick(v: float) -> str:
    text = f"{abs(v):g}%"
    return "0%" if v == 0 else f"+{text}" if v > 0 else f"−{text}"


def change_chart(
    rows: Sequence[tuple[str, float | None, str]],
    width: int = 695,
    label_w: int = 210,
    row_h: int = 25,
) -> ChangeChart:
    """(이름, 증감 값, 표시 글자) → 가로 막대 좌표. 막대 길이는 값에 비례, 끝 글자는 표시 글자 그대로.
    값이 없으면(비교 불가) 막대 없이 0% 옆에 글자만 둔다. 눈금은 가장 작은 값~가장 큰 값(0% 포함)을 간격으로 올림."""
    values = [v for _, v, _ in rows if v is not None]
    negative = any(v < 0 for v in values)
    room = 62  # 막대 끝 값 글자 자리(9pt "+12.86%")
    x_lo, x_hi = label_w + (room if negative else 8), width - room
    hi_v, lo_v = max([0.0, *values]), min([0.0, *values])
    step = change_step(hi_v - lo_v or 4)
    lo, top = math.floor(lo_v / step) * step, math.ceil(hi_v / step) * step
    if top == lo:
        top = step

    def x(v: float) -> float:
        return round(x_lo + (v - lo) / (top - lo) * (x_hi - x_lo), 1)

    plot_top, plot_bottom = 4, 4 + row_h * len(rows)
    chart = ChangeChart(width, plot_bottom + 20, (plot_top, plot_bottom), x(0))
    for i in range(round((top - lo) / step) + 1):
        v = lo + i * step
        chart.ticks.append((x(v), pct_tick(v)))
    for i, (label, value, display) in enumerate(rows):
        mid = plot_top + row_h * (i + 0.5)
        chart.labels.append(Text(0, round(mid + 4, 1), label, "start"))
        if value is None:
            chart.values.append(Text(round(x(0) + 8, 1), round(mid + 4, 1), display, "start", color=MUTED))
            continue
        color = UP if value > 0 else DOWN if value < 0 else MUTED
        x0, x1 = sorted((x(0), x(value)))
        chart.bars.append(Bar(x0, round(mid - 7, 1), round(x1 - x0, 1), 14, color))
        end, anchor = (x1 + 6, "start") if value >= 0 else (x0 - 6, "end")
        chart.values.append(Text(round(end, 1), round(mid + 4, 1), display, anchor, current=True, color=color))
    return chart
