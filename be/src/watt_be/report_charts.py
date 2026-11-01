"""운영보고서 그래프 좌표(SVG). 입출력 없는 순수 함수만 둔다. 템플릿은 여기서 받은 좌표를 그리기만 한다.

시안(docs/guides/운영보고서_BE전달/design/render_sample.py bar_chart)과 같은 배치다. 값을 계산하지 않고
막대 높이만 value 에 비례시킨다. 값 라벨은 본문의 display 문자열을 그대로 쓴다.
A4 폭에서 9pt 라벨이 겹치지 않게, 묶음(이번·비교)이면 이번 값만 묶음 가운데 위에 단다(모든 값은 표에 있다).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

CURRENT, COMPARE = "#1466db", "#b7c0cd"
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


@dataclass(frozen=True)
class Chart:
    width: int
    height: int
    grid: list[tuple[float, float, str]] = field(default_factory=list)  # (y, 축 라벨 y, 눈금 글자)
    bars: list[Bar] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)
    legend: list[tuple[str, str]] = field(default_factory=list)  # (색, 이름)


def nice_top(x: float) -> float:
    """눈금 4칸이 깔끔한 수가 되도록 위 끝을 고른다(예: 0·300·600·900·1,200)."""
    step = x / 4
    p = 10 ** math.floor(math.log10(step))
    return 4 * next(m * p for m in (1, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * p >= step)


def tick(value: float) -> str:
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 else f"{value:,.1f}"


def bar_chart(
    labels: Sequence[str],
    current: Sequence[float | None],
    current_display: Sequence[str],
    compare: Sequence[float | None] | None = None,
    legend: Sequence[str] = (),
    width: int = 720,
    height: int = 150,
) -> Chart:
    """막대 그래프. compare 가 있으면 이번·비교 묶음, 값이 없는 날은 가운점(·)만 찍는다."""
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
            chart.bars.append(Bar(round(x, 1), round(TOP_PAD + plot_h - h, 1), round(bar_w, 1), round(h, 1),
                                  COMPARE if j == 1 else CURRENT))  # fmt: skip
        if current[i] is not None:
            y = TOP_PAD + plot_h - tallest - 4
            chart.texts.append(Text(round(LEFT + group_w * i + group_w / 2, 1), round(y, 1), current_display[i],
                                    current=True))  # fmt: skip
        chart.texts.append(Text(round(LEFT + group_w * i + group_w / 2, 1), height - 8, label))
    chart.legend.extend(zip((CURRENT, COMPARE), legend, strict=False))
    return chart
