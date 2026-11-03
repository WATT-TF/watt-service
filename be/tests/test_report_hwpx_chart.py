import io

from PIL import Image

from watt_be.report_hwpx_chart import HEIGHT, UP, WIDTH, bar_chart_png
from watt_be.report_hwpx_fields import Bar


def image(bars):
    return Image.open(io.BytesIO(bar_chart_png(bars))).convert("RGB")


def has_color(img, hex_color):
    rgb = tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return any(color == rgb for _, color in img.getcolors(maxcolors=WIDTH * HEIGHT))


def test_png_has_template_picture_size():
    img = image([Bar("월간 발전량 (전월)", 4.1, "+4.10%")])
    assert img.size == (WIDTH, HEIGHT) and has_color(img, UP)


def test_negative_none_and_empty_bars_draw_without_error():
    bars = [Bar("a", -7.7, "−7.70%"), Bar("b", None, "비교 불가"), Bar("c", 0.0, "0.00%"), Bar("d", 5.4, "+5.40%")]
    assert image(bars).size == (WIDTH, HEIGHT)
    assert image([]).size == (WIDTH, HEIGHT)
    assert image([Bar("x", None, "비교 불가")]).size == (WIDTH, HEIGHT)


def test_only_four_rows_fit():
    five = [Bar(str(i), float(i + 1), f"+{i + 1}%") for i in range(5)]
    assert image(five).size == (WIDTH, HEIGHT)
