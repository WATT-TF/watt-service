"""도구 계획 정확도 CLI: `run`(run 단위 JSON), `compare`(여러 run → 비교표 markdown)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from watt_ai.ext.config import ext_llm_settings
from watt_data.paths import public_questions_path

from .client import OpenAIToolClient
from .normalize import Normalizer
from .report import compare_markdown
from .runner import public_items, redact_endpoint, run, synthetic_items


def _cmd_run(args: argparse.Namespace) -> int:
    from watt_ai.ext.finetune.prompt import system_prompt
    from watt_ai.ext.finetune.vocab import load_vocabulary

    summary = json.loads((args.data / "summary.json").read_text(encoding="utf-8"))
    tools = json.loads((args.data / "tools.json").read_text(encoding="utf-8"))
    vocab = load_vocabulary()
    thinking = bool(summary["render"]["thinking"])
    if args.dataset == "synthetic":
        items = synthetic_items(args.data, args.split)
        dataset = {"name": f"synthetic_{args.split}", "path": str(args.data / f"{args.split}.jsonl")}
        prompt_version = summary["render"]["prompt_version"]
    else:
        prompt = system_prompt(vocab, summary["render"]["prompt_version"])
        records = [json.loads(x) for x in public_questions_path().read_text(encoding="utf-8").splitlines() if x]
        items = public_items(records, prompt.text)
        dataset = {"name": "public", "path": public_questions_path().name}
        prompt_version = prompt.version
    if args.limit:
        items = items[: args.limit]
    dataset["n"] = len(items)

    settings = ext_llm_settings()
    client = OpenAIToolClient(settings, thinking=thinking)
    meta = {
        "label": args.label,
        "model": settings.model,
        "endpoint": redact_endpoint(settings.base_url),
        "temperature": settings.temperature,
        "extra_body_keys": sorted(settings.extra_body),
        "thinking": thinking,  # summary.json render.thinking
        "chat_template_kwargs": client.chat_template_kwargs,  # 요청마다 보낸 값 그대로
        "prompt_version": prompt_version,
        "seed": summary["config"]["seed"],
        "dataset": {**dataset, "data_config": summary["config"]},
    }
    progress = lambda done, total: print(f"\r{done}/{total}", end="", file=sys.stderr, flush=True)
    result = run(items, client, tools, Normalizer(tools, vocab.facility_infos()), meta=meta, progress=progress)
    print(file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    head = {k: result[k] for k in ("label", "model", "prompt_version", "chat_template_kwargs")}
    overall = {name: metrics["overall"] for name, metrics in result["metrics"].items()}  # strict·lenient
    print(json.dumps(head | overall, ensure_ascii=False))
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    runs = [json.loads(path.read_text(encoding="utf-8")) for path in args.runs]
    markdown = compare_markdown(runs)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.eval.plan_accuracy")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="한 모델·한 평가 세트를 돌려 run JSON을 쓴다")
    r.add_argument("--dataset", choices=("synthetic", "public"), default="synthetic")
    r.add_argument(
        "--data", type=Path, default=Path("out/finetune"), help="생성기 출력 폴더(도구 선언·프롬프트 버전 출처)"
    )
    r.add_argument("--split", default="eval", help="synthetic일 때 eval(홀드아웃) 또는 train")
    r.add_argument("--label", required=True, help="비교표 열 이름(예: base-qwen3-8b)")
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--out", type=Path, required=True)
    r.set_defaults(func=_cmd_run)
    c = sub.add_parser("compare", help="run JSON 여러 개 → 비교표 markdown")
    c.add_argument("runs", type=Path, nargs="+")
    c.add_argument("--out", type=Path, default=None)
    c.set_defaults(func=_cmd_compare)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
