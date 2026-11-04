import json

from watt_ai.eval import model_compare_table as mct

PS = (
    "NAME                     ID              SIZE     PROCESSOR          CONTEXT    UNTIL\n"
    "watt-x:tag               abc123          9.1 GB   31%/69% CPU/GPU    8192       4 minutes from now\n"
)


def test_vram_peak_skips_bad_rows():
    assert mct.vram_peak_mib("2026/11/04 10:00:00.000, 120\n2026/11/04 10:00:00.500, 7900\nx, [N/A]\n") == 7900
    assert mct.vram_peak_mib("") is None


def test_processor_split_takes_most_frequent_value_for_tag():
    other = {"ollama_ps": PS.replace("watt-x:tag", "watt-y:tag")}
    gpu_only = {"ollama_ps": PS.replace("31%/69% CPU/GPU", "100% GPU       ")}
    samples = [{"ollama_ps": PS}, {"ollama_ps": PS}, gpu_only, other]
    assert mct.processor_split(samples, "watt-x:tag") == "31%/69% CPU/GPU"
    assert mct.processor_split([other], "watt-x:tag") is None


def test_path_counts_only_counts_given_items():
    logs = [
        {"query_id": "Q1", "replans": 1, "plan_source": "llm", "llm_latency_ms": 3000},
        {
            "query_id": "Q2",
            "replans": 0,
            "plan_source": "rules",
            "fallback_reason": "empty_plan",
            "llm_latency_ms": 1000,
        },
        {"query_id": "Q9", "replans": 2, "plan_source": "rules", "llm_latency_ms": 9000},
    ]
    assert mct.path_counts(logs, {"Q1", "Q2"}) == {"logged": 2, "replanned": 1, "fallback": 1, "mean_llm_ms": 2000}


def _scored(path):
    metric = {"total": 2, "pass": 2, "review": 0, "fail": 0}
    return {
        "report": {"path": str(path)},
        "comparable": True,
        "issues": [],
        "environment": {"git_commit": "c0ffee", "recorded_models": {"by_model": {"watt-x:tag": 2}}},
        "metrics": {
            "numeric": metric,
            "limit": {"total": 1, "pass": 1, "fail": 0},
            "refusal": {"total": 1, "auto_ok_manual_pending": 1, "fail": 0, "over_refusals": []},
            "schema": {"total": 2, "first_pass": 2, "final_pass": 2},
            "latency": {"mean_ms": 12345.0, "aux": {"failed": 0}},
        },
        "items": [_item("Q1", "answered", 9000), _item("Q2", "refused", None)],
    }


def _item(query_id, status, ms):
    return {
        "query_id": query_id,
        "expected_status": status,
        "actual_status": status,
        "answer_state": "usable",
        "numeric": {"verdict": "pass"} if status == "answered" else None,
        "limit": {"verdict": "pass", "reasons": [], "caveats": ["SOME_CODE"] if ms else []},
        "schema": {"first_pass": True},
        "latency": {"ms": ms},
    }


def test_build_and_render_join_score_with_serving_files(tmp_path):
    report = tmp_path / "watt-x-tag" / "run-1.json"
    report.parent.mkdir()
    serving = {"tag": "watt-x:tag", "tag_id": "abc123", "idle_gpu_mib": 100, "ollama_ps_samples": [{"ollama_ps": PS}]}
    report.with_suffix(".serving.json").write_text(json.dumps(serving), encoding="utf-8")
    report.with_suffix(".vram.csv").write_text("t, 100\nt, 7100\n", encoding="utf-8")
    report.with_suffix(".run.jsonl").write_text(
        json.dumps({"query_id": "Q1", "replans": 0, "plan_source": "llm", "llm_latency_ms": 4000}) + "\n",
        encoding="utf-8",
    )
    rows = mct.build({"runs": [_scored(report)]})
    assert rows[0]["vram_mib"] == 7000
    assert rows[0]["processor"] == "31%/69% CPU/GPU"
    assert rows[0]["mean_latency_s"] == 12.3
    rows[0]["gpu"], rows[0]["ollama_version"] = "NVIDIA GeForce RTX 4060 Laptop GPU, 8188 MiB", "0.34.0"
    text = mct.render(rows, {"watt-x:tag": {"role": "기준선", "thinking": "끔", "quant": "Q4_K_M"}})
    assert (
        "| 1 | `watt-x:tag` | 기준선 | 계획=이 모델, 답변=템플릿 | RTX 4060 Laptop GPU 8GB · Ollama 0.34.0 · Q4_K_M "
        "| 끔 | 31%/69% CPU/GPU | 7000 | 2/2 | 1/1 | 1/1 | 2/2 | 12.3 | 4.0 | 0·0 | O |" in text
    )
    assert "| `watt-x:tag` | 기준선 | 일치 | answered | SOME_CODE | O | O | 9.0 |" in text
    assert "| `watt-x:tag` | 기준선 | - | refused | 없음 | O | O | - |" in text
