from watt_ai.eval import model_compare_items as mci


def _scored(numeric, caveats, ms, first_pass=True):
    return {
        "items": [
            {
                "query_id": "Q1",
                "expected_status": "partial",
                "actual_status": "partial",
                "answer_state": "usable",
                "numeric": {"verdict": numeric},
                "limit": {
                    "verdict": "pass" if caveats else "fail",
                    "reasons": [] if caveats else ["missing_caveat:X"],
                    "caveats": caveats,
                },
                "schema": {"first_pass": first_pass},
                "latency": {"ms": ms},
            }
        ]
    }


def test_item_rows_label_verdicts_and_seconds():
    row = mci.item_rows(_scored("review", ["X"], 12345))[0]
    assert row["numeric"] == "확인 필요"
    assert row["limit"] == "O"
    assert row["latency_s"] == 12.3


def test_render_items_merges_equal_runs_and_splits_different_ones():
    run1 = {"tag": "t", "items": mci.item_rows(_scored("pass", ["X"], 1000))}
    run2 = {"tag": "t", "items": mci.item_rows(_scored("fail", [], 2000, first_pass=False))}
    text = mci.render_items([run1, run2], {"t": {"role": "모델 T"}})
    assert "### Q1 (기대 status partial)" in text
    assert (
        "| `t` | 모델 T | 일치 / 불일치 | partial | X / 없음 | O / X (missing_caveat:X) | O / X | 1.0 / 2.0 |" in text
    )
