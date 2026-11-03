"""공문형 HWPX 붙임 '01 주요 지표 증감률' 그림: 막대(Bar) → PNG. 양식 그림(980×222)과 같은 크기·배치.

- 막대 길이는 본문 change.value, 막대 끝 글자는 본문 display 그대로(값을 새로 만들지 않음).
- 0% 축은 막대 이름 바로 뒤에 둔다. 음수가 있으면 감소 막대 자리를 남기고 가운데 쪽으로 옮긴다(양식 예시처럼).
- 글꼴은 be 이미지의 나눔고딕(이름)·DejaVu Sans Bold(증감 값, 나눔에 − 가 없음). 없는 환경에서는 Pillow 기본 글꼴로 그린다.
- Pillow 는 weasyprint 의존성으로 들어온다(uv.lock 그대로).
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .report_hwpx_fields import Bar

WIDTH, HEIGHT = 980, 222
BG, INK, AXIS, MUTED = "#F4F7F8", "#1E2328", "#444B52", "#5B6670"
UP, DOWN = "#0B7468", "#A44F26"  # 양식 예시 그림의 증가·감소 색
NANUM = Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
DEJAVU_BOLD = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")  # 값 글자: 나눔에 없는 − ▲▼(PDF #93 과 같음)
ROW_TOP, ROW_GAP, BAR_H, ROWS = 24, 48, 20, 4  # 양식 그림 높이에 4줄
LEFT, LABEL_GAP, VALUE_ROOM, RIGHT = 26, 24, 90, 860  # 글자 시작·이름 뒤 여백·감소 값 글자 자리·막대 끝 한계


def _font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default(size)


def bar_chart_png(bars: Sequence[Bar]) -> bytes:
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(img)
    label_font, value_font, small = _font(NANUM, 19), _font(DEJAVU_BOLD, 17), _font(NANUM, 13)
    rows = list(bars[:ROWS])
    values = [b.value for b in rows if b.value is not None]
    negative = any(v < 0 for v in values)
    start = LEFT + max((d.textlength(b.label, font=label_font) for b in rows), default=0) + LABEL_GAP
    if negative:  # 축 왼쪽에 감소 막대와 그 글자 자리를 둔다
        x0 = (start + VALUE_ROOM + RIGHT) / 2
        span = min(x0 - start - VALUE_ROOM, RIGHT - x0)
    else:
        x0, span = start, RIGHT - start
    top = max((abs(v) for v in values), default=0) or 1
    for i, bar in enumerate(rows):
        mid = ROW_TOP + i * ROW_GAP + 13
        d.text((LEFT, mid), bar.label, font=label_font, fill=INK, anchor="lm")
        if bar.value is None:
            d.text((x0 + 10, mid), bar.display, font=label_font, fill=MUTED, anchor="lm")
            continue
        w = abs(bar.value) / top * span
        y0, y1 = mid - BAR_H / 2, mid + BAR_H / 2
        if bar.value >= 0:
            d.rectangle([x0, y0, x0 + w, y1], fill=UP)
            d.text((x0 + w + 10, mid), bar.display, font=value_font, fill=UP, anchor="lm")
        else:
            d.rectangle([x0 - w, y0, x0, y1], fill=DOWN)
            d.text((x0 - w - 10, mid), bar.display, font=value_font, fill=DOWN, anchor="rm")
    d.line([x0, 8, x0, 192], fill=AXIS, width=2)
    d.text((x0, 210), "0%", font=small, fill=MUTED, anchor="mm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
