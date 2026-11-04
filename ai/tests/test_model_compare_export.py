import json

from watt_ai.eval import model_compare_export as mce


def test_answer_files_keep_raw_text_and_skip_missing():
    report = {
        "items": [
            {"query_id": "Q1", "answer_file": {"raw": '{\n  "query_id": "Q1"\n}\n'}},
            {"query_id": "Q2", "answer_file": {"raw": None}},
            {"query_id": "Q3", "answer_file": None},
        ]
    }
    assert mce.answer_files(report) == {"Q1.json": '{\n  "query_id": "Q1"\n}\n'}


def test_from_blob_sha256_reads_every_from_line():
    a, b = "a" * 64, "b" * 64
    shown = f"# Modelfile\nFROM /usr/share/ollama/.ollama/models/blobs/sha256-{a}\nFROM /x/blobs/sha256-{b}\nPARAMETER x 1\n"
    assert mce.from_blob_sha256(shown) == [a, b]
    assert mce.from_blob_sha256("FROM ./model.gguf\n") == []


def test_export_run_writes_answers_log_and_report(tmp_path):
    report_path = tmp_path / "run-1.json"
    report_path.write_text(json.dumps({"items": [{"query_id": "Q1", "answer_file": {"raw": "{}"}}]}), "utf-8")
    report_path.with_suffix(".run.jsonl").write_text('{"query_id":"Q1"}\n', encoding="utf-8")
    dest = tmp_path / "out" / "run-1"
    assert mce.export_run(report_path, dest) == 1
    assert (dest / "Q1.json").read_text(encoding="utf-8") == "{}"
    assert (dest / "logs" / "run.jsonl").read_text(encoding="utf-8") == '{"query_id":"Q1"}\n'
    assert (dest / "report.json").exists()
