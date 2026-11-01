"""합성 데이터 생성 CLI.

    uv run python -m watt_ai.ext.finetune --out out/finetune [--seed N] [--refuse-ratio 0.2] [--thinking]

출력(커밋 금지, `out/`은 gitignore): train.jsonl · eval.jsonl · tools.json · summary.json.
렌더링은 Qwen3 본 경로(프로필 `qwen3-8b`, 내장 렌더러)다. 다른 모델은 이 출력을 `rerender`로 다시 렌더링한다
(질문·정답 호출·분할·누출 검사는 그대로).
공개 질문(05)이 있으면 그와 비슷한 후보를 버리고(오염 제거), 결과 문장을 다시 대조해 겹치면 종료 코드 1로 끝낸다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import fields
from pathlib import Path

from watt_ai.eval.leakage_synthetic import audit_synthetic_questions, too_close_filter
from watt_data.paths import find_data_dir, public_questions_path

from .compose import build_datasets
from .count_eval import count_summary
from .dataset import summarize, to_record
from .generate import GenerationConfig
from .lexicon import check_lexicon
from .profile import DEFAULT_PROFILE, load_profile
from .prompt import system_prompt
from .templates import TEMPLATES
from .vocab import load_vocabulary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.ext.finetune", description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=Path("out/finetune"))
    for item in fields(GenerationConfig):
        flag = f"--{item.name.replace('_', '-')}"
        if isinstance(item.default, bool):
            parser.add_argument(flag, action="store_true", default=item.default)
        else:
            parser.add_argument(flag, type=type(item.default), default=item.default)
    parser.add_argument("--prompt-version", default=None, help="core/prompts 버전(기본: CURRENT_PLAN)")
    parser.add_argument("--thinking", action="store_true", help="학습·서빙 모두 enable_thinking=true일 때만")
    parser.add_argument(
        "--profile", default=DEFAULT_PROFILE, help="내장 렌더러 프로필(qwen3_builtin). 다른 모델은 rerender"
    )
    return parser


def _write_jsonl(path: Path, rows) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _public_records() -> list[dict]:
    """공개 질문(평가 전용). 생성 후보 걸러내기와 사후 검사에만 쓴다."""
    if find_data_dir() is None:
        return []
    return [json.loads(line) for line in public_questions_path().read_text(encoding="utf-8").splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    config = GenerationConfig(**{f.name: getattr(args, f.name) for f in fields(GenerationConfig)})
    profile = load_profile(args.profile)
    if profile.render.mode != "qwen3_builtin":
        print(
            f"{profile.name}: 생성기는 내장 렌더러 프로필만 받는다. 이 출력을 rerender로 다시 렌더링한다",
            file=sys.stderr,
        )
        return 2
    vocab = load_vocabulary()
    problems = check_lexicon(vocab)
    if problems:
        print(json.dumps({"error": "lexicon_enum_mismatch", "items": problems}, ensure_ascii=False), file=sys.stderr)
        return 2

    records = _public_records()
    close = too_close_filter(records) if records else None
    datasets = build_datasets(vocab, config, TEMPLATES, reject=close)
    result, eval_count, rejected_count = datasets.generated, datasets.eval_count, datasets.rejected_count
    train, eval_samples = result.train, result.eval
    prompt = system_prompt(vocab, args.prompt_version)
    system = prompt.text
    args.out.mkdir(parents=True, exist_ok=True)
    _write_jsonl(args.out / "train.jsonl", (to_record(s, system, vocab.tools, thinking=args.thinking) for s in train))
    _write_jsonl(
        args.out / "eval.jsonl", (to_record(s, system, vocab.tools, thinking=args.thinking) for s in eval_samples)
    )
    if eval_count:
        _write_jsonl(
            args.out / "eval_count.jsonl",
            (to_record(s, system, vocab.tools, thinking=args.thinking) for s in eval_count),
        )
    (args.out / "tools.json").write_text(json.dumps(list(vocab.tools), ensure_ascii=False, indent=2), encoding="utf-8")

    summary = summarize(
        result,
        config,
        thinking=args.thinking,
        prompt_version=prompt.version,
        tool_names=vocab.tool_names(),
        templates=TEMPLATES,
        profile=profile,
    )
    summary["train_composition"] = datasets.composition
    summary["count_expression"] = count_summary(vocab, config, train, eval_count, TEMPLATES, rejected_count)
    if records:
        summary["leakage"] = audit_synthetic_questions(
            (s.question for s in [*train, *eval_samples, *eval_count]), records
        )
    else:
        summary["leakage"] = {"passed": None, "reason": "공개 질문 파일 없음(미실행)"}
    names = ("train", "eval", "eval_count") if eval_count else ("train", "eval")
    summary["output_sha256"] = {
        name: hashlib.sha256((args.out / f"{name}.jsonl").read_bytes()).hexdigest() for name in names
    } | {"tools": hashlib.sha256((args.out / "tools.json").read_bytes()).hexdigest()}
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["leakage"].get("passed") is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
