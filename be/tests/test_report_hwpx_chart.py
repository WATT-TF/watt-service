import io

from PIL import Image

from watt_be.report_hwpx_chart import DISPLAY_W, DOWN, DPI, HEIGHT, UP, WIDTH, bar_chart_png
from watt_be.report_hwpx_doc import TEXT_W
from watt_be.report_hwpx_fields import Bar


def image(bars):
    return Image.open(io.BytesIO(bar_chart_png(bars)))


def has_color(img, hex_color):
    rgb = tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return any(color == rgb for _, color in img.convert("RGB").getcolors(maxcolors=WIDTH * HEIGHT))


def test_png_size_dpi_and_fits_text_width():
    img = image([Bar("월간 발전량 · 전월", 4.1, "+4.10%")])
    assert img.size == (WIDTH, HEIGHT) and round(img.info["dpi"][0]) == DPI
    assert DISPLAY_W <= TEXT_W


def test_increase_red_decrease_blue():
    img = image([Bar("a", 4.1, "+4.10%"), Bar("b", -2.66, "−2.66%")])
    assert has_color(img, UP) and has_color(img, DOWN)
    assert not has_color(image([Bar("a", 4.1, "+4.10%")]), DOWN)


def test_negative_none_zero_and_empty_bars_draw_without_error():
    bars = [Bar("a", -7.7, "−7.70%"), Bar("b", None, "비교 불가"), Bar("c", 0.0, "0.00%"), Bar("d", 5.4, "+5.40%")]
    assert image(bars).size == (WIDTH, HEIGHT)
    assert image([]).size == (WIDTH, HEIGHT)
    assert image([Bar("x", None, "비교 불가")]).size == (WIDTH, HEIGHT)
    assert image([Bar("x", -3.0, "−3.00%")]).size == (WIDTH, HEIGHT)  # 모두 감소


def test_only_four_rows_fit():
    five = [Bar(str(i), float(i + 1), f"+{i + 1}%") for i in range(5)]
    assert image(five).size == (WIDTH, HEIGHT)
