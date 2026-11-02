from watt_be.report_charts import COMPARE, CURRENT, bar_chart, nice_top, tick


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
