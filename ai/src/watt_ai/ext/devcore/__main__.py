"""개발용 core CLI. 접속정보는 `EXT_LLM_*`로만 받는다(채점 경로 `LLM_*`와 분리).

uv run python -m watt_ai.ext.devcore ask "질문"                       # 1건, 답과 진단을 표준 출력
uv run python -m watt_ai.ext.devcore public --out out/devcore.json    # 공개 질문 전체(--limit N)
uv run python -m watt_ai.ext.devcore compare out/devcore.json out/public-<시각>.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from watt_data.paths import public_questions_path
from watt_data.query.frames import load_frames

from ..config import ext_llm_settings
from .run import ask, build_planner, build_report, compare_markdown, run_all


def _commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _cmd_ask(args: argparse.Namespace) -> int:
    frames = load_frames()
    item = ask("DEV", args.question, build_planner(frames, ext_llm_settings()), frames)
    print(json.dumps(item, ensure_ascii=False, indent=2))
    return 0 if item["status"] else 1


def _cmd_public(args: argparse.Namespace) -> int:
    settings, frames = ext_llm_settings(), load_frames()
    planner = build_planner(frames, settings)
    lines = public_questions_path().read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines if line.strip()][: args.limit or None]
    progress = lambda n, outcome: print(f"{n}/{len(records)} {outcome}", file=sys.stderr, flush=True)  # noqa: E731
    report = build_report(run_all(records, planner, frames, progress), settings, _commit(), planner.prompt_version)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    head = ("model", "prompt_version", "counts", "reply_sources", "max_reasoning_chars", "latency_ms")
    print(json.dumps({key: report[key] for key in head}, ensure_ascii=False))
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    dev, base = (json.loads(path.read_text(encoding="utf-8")) for path in (args.dev, args.base))
    sys.stdout.write(compare_markdown(dev, base))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="watt_ai.ext.devcore", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("ask", help="질문 1건")
    one.add_argument("question")
    one.set_defaults(func=_cmd_ask)
    public = sub.add_parser("public", help="공개 질문 전체")
    public.add_argument("--out", type=Path, required=True)
    public.add_argument("--limit", type=int, default=0)
    public.set_defaults(func=_cmd_public)
    compare = sub.add_parser("compare", help="dev 리포트와 기준 리포트 문항별 비교(markdown)")
    compare.add_argument("dev", type=Path)
    compare.add_argument("base", type=Path)
    compare.set_defaults(func=_cmd_compare)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as error:  # 설정 누락(EXT_LLM_*) 등
        print(f"오류: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
