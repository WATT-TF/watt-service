import pytest

from watt_be.report_charts import (
    COMPARE,
    CURRENT,
    DOWN,
    LIGHT,
    MUTED,
    UP,
    bar_chart,
    change_chart,
    line_chart,
    nice_top,
    tick,
)


def test_nice_top_and_tick():
    assert nice_top(1000) == 1000  # 눈금 250 단위
    assert nice_top(1100) == 1200  # 눈금 300 단위
    assert nice_top(35) == 40
    assert (tick(1200), tick(2.5)) == ("1,200", "2.5")


def test_grouped_bars_label_only_current_and_mark_missing():
    chart = bar_chart(["a", "b"], [10.0, None], ["10.000", "—"], [5.0, 8.0], legend=("이번", "비교"))
    assert [b.color for b in chart.bars] == [CURRENT, COMPARE, COMPARE]  # b 의 이번 값은 없음
    assert [t.text for t in chart.texts if t.current] == ["10.000"]  # 값 라벨은 이번 값만, display 그대로
    assert "·" in [t.text for t in chart.texts]  # 값 없는 날은 가운점
    assert chart.legend == [(CURRENT, "이번"), (COMPARE, "비교")]
    assert len(chart.grid) == 5
    tallest = max(chart.bars, key=lambda b: b.h)
    assert tallest.h < chart.height  # 위 끝 여유(1.12배 뒤 깔끔한 수)


def test_all_missing_does_not_divide_by_zero():
    chart = bar_chart(["a"], [None], ["—"])
    assert chart.bars == [] and chart.grid[0][2] == "1"


def test_bar_labels_only_at_given_positions():
    chart = bar_chart(["a", "b", "c"], [1.0, 2.0, 3.0], ["1", "2", "3"], label_at={0, 2})
    assert [t.text for t in chart.texts if t.current] == ["1", "3"]


def test_line_breaks_at_missing_and_aligns_with_bars():
    labels, values = ["a", "b", "c", "d"], [None, 2.0, None, 4.0]
    chart = line_chart(labels, values, ["—", "2", "—", "4"], label_at={3})
    assert len(chart.lines) == 2 and [len(run) for run in chart.lines] == [1, 1]  # 빈 칸에서 끊는다(0으로 잇지 않음)
    assert len(chart.dots) == 2 and [t.text for t in chart.texts if t.current] == ["4"]
    assert chart.texts[-1].anchor == "end"  # 마지막 값 라벨은 오른쪽 끝 안쪽으로
    bars = bar_chart(labels, values, ["—", "2", "—", "4"])
    assert [b.x + b.w / 2 for b in bars.bars] == pytest.approx([x for x, _ in chart.dots], abs=0.2)
    assert len(chart.grid) == 4  # 눈금 3칸


def test_line_all_missing_does_not_divide_by_zero():
    chart = line_chart(["a", "b"], [None, None], ["—", "—"])
    assert chart.lines == [] and chart.dots == [] and chart.grid[0][2] == "1"


@pytest.mark.parametrize("peak", [6398.3, 12315.3, 13314.6, 13095.5, 0.4, 99.0])  # 실제 13개월 최댓값(만 원) 포함
def test_line_points_stay_under_top_grid_line(peak):
    chart = line_chart(["a", "b", "c"], [peak / 2, peak, None], ["", "", ""])
    top_line_y = chart.grid[0][0]  # 맨 위 눈금선
    assert all(y >= top_line_y for _, y in chart.dots)
    assert nice_top(peak * 1.15, steps=3) >= peak * 1.15


def test_highlight_colors_only_given_bars():
    chart = bar_chart(["a", "b", "c"], [1.0, 2.0, 3.0], ["1", "2", "3"], highlight={0: COMPARE, 2: CURRENT})
    assert [b.color for b in chart.bars] == [COMPARE, LIGHT, CURRENT]  # 13개월: 전년 동월·당월만 진하게


def test_line_end_label_goes_below_when_neighbor_is_higher():
    chart = line_chart(["a", "b", "c"], [5.0, 9.0, 4.0], ["5", "9", "4"], label_at={0, 2})
    first, last = [t for t in chart.texts if t.current]
    (x0, y0), _, (x2, y2) = chart.dots
    assert first.y > y0 and last.y > y2  # 이웃 점(9)이 더 높아 선이 위로 지나간다 → 글자는 점 아래


def test_change_chart_bars_grow_from_zero_with_display_text():
    chart = change_chart([("늘어남", 3.22, "+3.22%"), ("줄어듦", -2.87, "−2.87%"), ("비교 불가", None, "비교 불가")])
    up, down = chart.bars
    assert up.x == chart.zero and up.color == UP  # 증가는 0% 오른쪽 빨강
    assert down.x + down.w == pytest.approx(chart.zero) and down.color == DOWN  # 감소는 0% 왼쪽 파랑
    assert [v.text for v in chart.values] == ["+3.22%", "−2.87%", "비교 불가"]  # 끝 글자 = display 그대로
    assert chart.values[2].color == MUTED and [t for _, t in chart.ticks][0].startswith("−")
    assert len(chart.labels) == 3 and chart.labels[0].anchor == "start"
