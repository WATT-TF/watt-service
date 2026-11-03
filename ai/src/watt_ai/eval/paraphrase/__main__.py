"""패러프레이즈 세트 실행·비교.

python -m watt_ai.eval.paraphrase run --per-group 20 --out out/paraphrase.json
python -m watt_ai.eval.paraphrase compare out/paraphrase-a.json out/paraphrase-b.json --out out/paraphrase.md
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from watt_ai.eval.leakage_synthetic import too_close_filter
from watt_ai.ext.finetune.vocab import load_vocabulary
from watt_data.paths import ProvidedDataError, public_questions_path
from watt_data.query.frames import load_frames

from .items import DEFAULT_EVAL_SEED, build_items
from .report import build_report, compare_markdown, to_markdown
from .runner import ItemResult, run_items


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.eval.paraphrase")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="세트를 채점 경로로 실행하고 유형별 통과율 리포트를 쓴다")
    run.add_argument("--per-group", type=int, default=20)
    run.add_argument("--eval-seed", type=int, default=DEFAULT_EVAL_SEED)
    run.add_argument("--workers", type=int, default=1)
    run.add_argument("--groups", nargs="*", help="이 유형만 실행")
    run.add_argument("--out", type=Path, required=True, help="리포트 JSON(옆에 같은 이름 .md)")
    compare = sub.add_parser("compare", help="리포트 여러 개의 유형별 통과율 비교 표")
    compare.add_argument("reports", nargs="+", type=Path)
    compare.add_argument("--out", type=Path)
    return parser


def _commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "-"
    return out.stdout.strip()


def _reject():
    """공개 질문과 가까운 합성 문장을 버리는 판정. 공개 질문 파일이 없으면 걸러내지 않는다."""
    try:
        path = public_questions_path()
    except ProvidedDataError:
        return None
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return too_close_filter(records)


def _progress(result: ItemResult) -> None:
    mark = "O" if result.grade.passed else "X"
    fb = " fallback" if result.grade.fallback else ""
    print(f"{mark} {result.item.item_id} {result.item.group} {result.grade.reason}{fb}", file=sys.stderr, flush=True)


def _run(args: argparse.Namespace) -> int:
    frames = load_frames()
    items = build_items(load_vocabulary(frames), per_group=args.per_group, eval_seed=args.eval_seed, reject=_reject())
    if args.groups:
        items = [i for i in items if i.group in args.groups]
    results = run_items(items, frames, workers=args.workers, progress=_progress)
    meta = {"eval_seed": args.eval_seed, "per_group": args.per_group, "commit": _commit()}
    report = build_report([r.to_dict() for r in results], meta)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown = to_markdown(report)
    args.out.with_suffix(".md").write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


def _compare(args: argparse.Namespace) -> int:
    reports = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in args.reports]
    markdown = compare_markdown(reports)
    if args.out:
        args.out.write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return _run(args) if args.command == "run" else _compare(args)


if __name__ == "__main__":
    raise SystemExit(main())
