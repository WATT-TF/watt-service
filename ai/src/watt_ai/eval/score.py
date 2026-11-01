"""Score finished public-run reports against the team expected values (required-item scorer task).

    uv run python -m watt_ai.eval.score --reports out/public-a.json out/public-b.json --out out/score-a-b

Writes ``<out>.json`` (all judgements) and ``<out>.md`` (tables).  The agent is not
re-run.  Results are internal regression and diagnosis, not official scores.
Exit codes: 0 written, 2 input cannot be scored, 4 output already exists.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from watt_contracts import load_schema, schema_path

from .score_input import EXPECTED_PATH, POLICY, ScoreInputError, file_sha256, load_expected, load_run, local_data
from .score_markdown import render
from .score_report import build_result
from .score_spans import local_spans


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reports", nargs="+", required=True, type=Path, help="run_public 리포트(report_version 2)")
    parser.add_argument("--expected", type=Path, default=EXPECTED_PATH)
    parser.add_argument("--out", type=Path, required=True, help="출력 경로(확장자 없이). .json과 .md를 만든다")
    args = parser.parse_args(argv)
    try:
        expected = load_expected(args.expected)
        local = local_data()
        runs = [load_run(path, expected, local) for path in args.reports]
    except ScoreInputError as exc:
        print(json.dumps({"error_code": "invalid_input", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    result = build_result(expected, runs, load_schema(), file_sha256(schema_path()), POLICY, local_spans())
    json_path, md_path = Path(f"{args.out}.json"), Path(f"{args.out}.md")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        for path in (json_path, md_path):
            if path.exists():
                raise FileExistsError(path)
        with json_path.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        with md_path.open("x", encoding="utf-8") as handle:
            handle.write(render(result))
    except FileExistsError as exc:
        print(json.dumps({"error_code": "output_exists", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 4
    for run in result["runs"]:
        low, high = run["scores"]["auto_subtotal"]
        state = "비교 가능" if run["comparable"] else "비교 불가(" + ", ".join(run["issues"]) + ")"
        print(f"{Path(run['report']['path']).name}: 자동 소계 {low:.1f}~{high:.1f}점, {state}")
    print(f"→ {json_path} · {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
