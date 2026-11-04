"""한글(HWPX) 보고서 그림: 월간 '주요 지표 증감률'(Bar) · 주간 '일별 발전량'(DayBar) → PNG(300 dpi, 본문 너비 170 mm).

- 막대 길이는 본문 change.value, 막대 끝 글자는 본문 display 그대로(값을 새로 만들지 않음). 눈금은 그림용 보조선이다.
- 증가 빨강 · 감소 파랑(표의 ▲▼ 글자색과 같음). 눈금 범위는 가장 작은 값~가장 큰 값을 눈금 간격으로 올림한 범위(0% 포함).
- 글꼴은 be 이미지의 나눔고딕(이름)·DejaVu Sans Bold(값·눈금, 나눔에 − 가 없음). 없는 환경에서는 Pillow 기본 글꼴로 그린다.
- PNG 해상도(DPI)를 넣어 한글이 읽는 원래 크기 = 문서 표시 크기(DISPLAY_W×DISPLAY_H HWPUNIT)가 되게 한다.
- 일별 발전량은 이번 주(진한 남색) · 전주 같은 요일(회색) 세로 막대 쌍이다. 눈금 간격은 증감률 그림과 같은 change_step,
  위 끝은 가장 큰 값을 그 간격으로 올림(nice_top 4칸은 40 → 80 처럼 위가 비어 막대가 납작해진다).
  막대 위 값은 이번 주만 적는다(두 값이 겹치지 않게, 전주 값은 바로 아래 일별 표에 있다).
"""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .report_charts import change_step as _step
from .report_charts import pct_tick as _tick
from .report_charts import tick as _num_tick
from .report_hwpx_fields import Bar
from .report_hwpx_weekly import DayBar

DPI = 300
WIDTH, HEIGHT = 2007, 500  # px. 2007 px ÷ 300 dpi = 170 mm
DISPLAY_W, DISPLAY_H = WIDTH * 7200 // DPI, HEIGHT * 7200 // DPI  # HWPUNIT(1/7200 in)
INK, MUTED, GRID, AXIS = "#1F2937", "#6B7280", "#E5E7EB", "#4B5563"
UP, DOWN = "#C8423A", "#2F62B8"
NANUM = Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
DEJAVU_BOLD = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
DEJAVU = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
ROWS, TOP, AXIS_H, BAR_H = 4, 12, 60, 50  # 줄 수 · 위 여백 · 아래 눈금 자리 · 막대 두께(px)
DAILY_H = 500  # 일별 그림 높이(px) ≈ 42 mm
DAILY_DISPLAY_H = DAILY_H * 7200 // DPI
CUR, PREV = "#1B3A5C", "#B8C2CE"  # 이번 주 · 전주 같은 요일


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default(size)


def bar_chart_png(bars: Sequence[Bar]) -> bytes:
    img = Image.new("RGB", (WIDTH, HEIGHT), "white")
    d = ImageDraw.Draw(img)
    label_font, value_font, tick_font = _font(NANUM, 40), _font(DEJAVU_BOLD, 38), _font(DEJAVU, 30)
    rows = list(bars[:ROWS])
    values = [b.value for b in rows if b.value is not None]
    negative = any(v < 0 for v in values)
    value_room = max((d.textlength(b.display, font=value_font) for b in rows), default=0) + 28
    left = 8 + max((d.textlength(b.label, font=label_font) for b in rows), default=0) + 48
    x_lo, x_hi = left + (value_room if negative else 0), WIDTH - value_room - 8
    hi_v, lo_v = max([0.0, *values]), min([0.0, *values])  # 0% 를 늘 넣는다
    step = _step(hi_v - lo_v or 4)  # 값이 없거나 모두 0 이면 눈금 1% 간격
    lo, top = math.floor(lo_v / step) * step, math.ceil(hi_v / step) * step
    if top == lo:
        top = step

    def x(v: float) -> float:
        return x_lo + (v - lo) / (top - lo) * (x_hi - x_lo)

    plot_bottom = HEIGHT - AXIS_H
    row_h = (plot_bottom - TOP) / ROWS
    for i in range(round((top - lo) / step) + 1):  # 눈금 보조선과 글자
        v = lo + i * step
        d.line([x(v), TOP, x(v), plot_bottom], fill=GRID, width=2)
        d.text((x(v), plot_bottom + 14), _tick(v), font=tick_font, fill=MUTED, anchor="mt")
    for i, bar in enumerate(rows):
        mid = TOP + row_h * (i + 0.5)
        d.text((8, mid), bar.label, font=label_font, fill=INK, anchor="lm")
        if bar.value is None:
            d.text((x(0) + 18, mid), bar.display, font=label_font, fill=MUTED, anchor="lm")
            continue
        y0, y1 = mid - BAR_H / 2, mid + BAR_H / 2
        if bar.value >= 0:
            if bar.value > 0:
                d.rectangle([x(0), y0, x(bar.value), y1], fill=UP)
            d.text((x(bar.value) + 16, mid), bar.display, font=value_font, fill=UP if bar.value else MUTED, anchor="lm")
        else:
            d.rectangle([x(bar.value), y0, x(0), y1], fill=DOWN)
            d.text((x(bar.value) - 16, mid), bar.display, font=value_font, fill=DOWN, anchor="rm")
    d.line([x(0), TOP, x(0), plot_bottom], fill=AXIS, width=3)
    d.line([x_lo, plot_bottom, x_hi, plot_bottom], fill=GRID, width=2)
    out = io.BytesIO()
    img.save(out, format="PNG", dpi=(DPI, DPI))
    return out.getvalue()


def daily_chart_png(days: Sequence[DayBar]) -> bytes:
    img = Image.new("RGB", (WIDTH, DAILY_H), "white")
    d = ImageDraw.Draw(img)
    label_font, legend_font = _font(NANUM, 34), _font(NANUM, 32)
    cur_font, tick_font = _font(DEJAVU_BOLD, 28), _font(DEJAVU, 28)
    na_font = _font(NANUM, 24)  # '기록 없음' 같은 한글 표시(DejaVu 에 한글이 없다)
    values = [v for day in days for v in (day.current, day.prev) if v is not None]
    step = _step(max(values, default=0.0) or 4.0)
    top = math.ceil(max(values, default=0.0) / step) * step or step
    legend_y, plot_top, plot_bottom = 26, 96, DAILY_H - 64
    ticks = [i * step for i in range(round(top / step) + 1)]
    left = 12 + max(d.textlength(_num_tick(v), font=tick_font) for v in ticks) + 20
    right = WIDTH - 12

    def y(v: float) -> float:
        return plot_bottom - v / top * (plot_bottom - plot_top)

    x = right  # 범례(오른쪽 위): ■ 이번 주  ■ 전주 같은 요일
    for color, text in reversed(((CUR, "이번 주"), (PREV, "전주 같은 요일"))):
        x -= d.textlength(text, font=legend_font)
        d.text((x, legend_y), text, font=legend_font, fill=INK, anchor="lm")
        d.rectangle([x - 44, legend_y - 14, x - 16, legend_y + 14], fill=color)
        x -= 90
    for v in ticks:  # 눈금 보조선과 글자(MWh)
        d.line([left, y(v), right, y(v)], fill=GRID, width=2)
        d.text((left - 14, y(v)), _num_tick(v), font=tick_font, fill=MUTED, anchor="rm")
    slot = (right - left) / max(len(days), 1)
    bar_w = slot * 0.3
    labels = []  # 막대를 다 그린 뒤 위에 적는다(값 글자가 막대보다 넓어 옆 막대에 가리지 않게)
    for i, day in enumerate(days):
        mid = left + slot * (i + 0.5)
        d.text((mid, plot_bottom + 16), day.label, font=label_font, fill=INK, anchor="mt")
        for x0, value, display, color, label in (
            (mid - bar_w - 4, day.current, day.current_display, CUR, True),
            (mid + 4, day.prev, day.prev_display, PREV, False),
        ):
            if value is None:  # 기록 없음 · 비교 불가: 막대 없이 글자만
                d.text((x0 + bar_w / 2, plot_bottom - 8), display, font=na_font, fill=MUTED, anchor="mb")
                continue
            if value > 0:
                d.rectangle([x0, y(value), x0 + bar_w, plot_bottom], fill=color)
            if label:
                labels.append(((x0 + bar_w / 2, y(value) - 8), display))
    for xy, display in labels:
        d.text(xy, display, font=cur_font, fill=CUR, anchor="mb", stroke_width=5, stroke_fill="white")
    d.line([left, plot_bottom, right, plot_bottom], fill=AXIS, width=3)
    out = io.BytesIO()
    img.save(out, format="PNG", dpi=(DPI, DPI))
    return out.getvalue()
