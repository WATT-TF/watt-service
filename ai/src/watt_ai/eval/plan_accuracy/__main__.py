"""도구 계획 정확도 CLI.

- `run`: 한 모델·한 평가 세트 → run JSON
- `compare`: 여러 run → 비교표 markdown
- `rescore`: 저장된 run을 모델 재호출 없이 지금 정규화·채점 규칙(`--data`를 주면 지금 생성기 정답)으로 다시 채점
- `examples`: 한 도구의 불일치 문항 정답·예측 비교
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from watt_ai.ext.config import ext_llm_settings
from watt_data.paths import public_questions_path

from . import examples
from .client import OpenAIToolClient
from .normalize import Normalizer
from .report import compare_markdown
from .runner import public_items, redact_endpoint, rescore, run, synthetic_items


def _cmd_run(args: argparse.Namespace) -> int:
    from watt_ai.ext.finetune.profile import DEFAULT_PROFILE, load_profile
    from watt_ai.ext.finetune.prompt import system_prompt
    from watt_ai.ext.finetune.vocab import load_vocabulary

    summary = json.loads((args.data / "summary.json").read_text(encoding="utf-8"))
    # 평가 대상 모델의 프로필(파서·요청 옵션). 생략하면 데이터를 렌더링한 프로필, 이전 summary면 Qwen3 본 경로
    profile = load_profile(args.profile or summary["render"].get("profile", DEFAULT_PROFILE))
    tools = json.loads((args.data / "tools.json").read_text(encoding="utf-8"))
    vocab = load_vocabulary()
    thinking = bool(summary["render"]["thinking"])
    if args.dataset == "synthetic":
        items = synthetic_items(args.data, args.split)
        source = args.data / f"{args.split}.jsonl"
        dataset = {"name": f"synthetic_{args.split}", "path": str(source)}
        prompt_version = summary["render"]["prompt_version"]
    else:
        prompt = system_prompt(vocab, summary["render"]["prompt_version"])
        records = [json.loads(x) for x in public_questions_path().read_text(encoding="utf-8").splitlines() if x]
        items = public_items(records, prompt.text)
        source = public_questions_path()
        dataset = {"name": "public", "path": source.name}
        prompt_version = prompt.version
    if args.limit:
        items = items[: args.limit]
    dataset["n"] = len(items)
    # eval 버전: 문항 파일과 도구 목록(프롬프트에 들어간다) 해시. 같은 문항이라도 도구 목록이 다르면 다른 평가다
    dataset["sha256"] = _sha256(source)
    dataset["tools_sha256"] = _sha256(args.data / "tools.json")

    settings = ext_llm_settings()
    client = OpenAIToolClient(settings, thinking=thinking, profile=profile)
    meta = {
        "label": args.label,
        "profile": profile.name,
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
    _write_and_print(result, args.out)
    return 0


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_and_print(result: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    head = {k: result[k] for k in ("label", "model", "prompt_version", "chat_template_kwargs")}
    overall = {name: metrics["overall"] for name, metrics in result["metrics"].items()}  # strict·lenient
    print(json.dumps(head | overall, ensure_ascii=False))


def _cmd_rescore(args: argparse.Namespace) -> int:
    from watt_ai.ext.finetune.vocab import load_vocabulary

    previous = json.loads(args.run.read_text(encoding="utf-8"))
    tools = json.loads((args.data / "tools.json").read_text(encoding="utf-8"))
    relabel = None
    if args.relabel:
        if not previous["dataset"]["name"].startswith("synthetic_"):
            raise SystemExit("--relabel은 synthetic run에만 쓴다(공개 질문은 정답 호출이 없다)")
        relabel = synthetic_items(args.data, previous["dataset"]["name"].removeprefix("synthetic_"))
    result = rescore(previous, Normalizer(tools, load_vocabulary().facility_infos()), relabel)
    _write_and_print(result, args.out)
    return 0


def _cmd_examples(args: argparse.Namespace) -> int:
    result = json.loads(args.run.read_text(encoding="utf-8"))
    report = examples.mismatches(result, args.tool, args.n, args.criterion)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(examples.to_text(report))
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
    r.add_argument(
        "--profile",
        default=None,
        help="평가 대상 모델 프로필(ai/finetune/models/<이름>.toml). 생략하면 summary.json 값",
    )
    r.add_argument("--out", type=Path, required=True)
    r.set_defaults(func=_cmd_run)
    c = sub.add_parser("compare", help="run JSON 여러 개 → 비교표 markdown")
    c.add_argument("runs", type=Path, nargs="+")
    c.add_argument("--out", type=Path, default=None)
    c.set_defaults(func=_cmd_compare)
    s = sub.add_parser("rescore", help="저장된 run JSON을 모델 재호출 없이 다시 채점")
    s.add_argument("run", type=Path)
    s.add_argument("--data", type=Path, default=Path("out/finetune"), help="도구 선언(·--relabel 정답) 출처")
    s.add_argument("--relabel", action="store_true", help="--data의 지금 생성기 정답으로 바꿔 채점(질문 문장으로 맞춤)")
    s.add_argument("--out", type=Path, required=True)
    s.set_defaults(func=_cmd_rescore)
    e = sub.add_parser("examples", help="한 도구의 불일치 문항: 정답·예측 비교와 예측 인자 모양 집계")
    e.add_argument("run", type=Path)
    e.add_argument("--tool", required=True)
    e.add_argument("--n", type=int, default=5)
    e.add_argument("--criterion", choices=("strict", "lenient"), default="strict")
    e.add_argument("--out", type=Path, default=None)
    e.set_defaults(func=_cmd_examples)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
