"""생성기 출력(Qwen3 본 경로)을 다른 모델의 chat template으로 다시 렌더링한다(학습용).

    uv run --with transformers==<버전> python -m watt_ai.ext.finetune.rerender \\
      --data out/finetune --profile llama31-8b [--tokenizer <HF id 또는 경로>] [--revision <커밋>] --out out/finetune_llama31-8b

- 질문·정답 도구 호출·`messages`·`meta`(홀드아웃·also_accept)는 그대로 두고 `prompt`·`completion`만 바꾼다.
  누출 검사·홀드아웃 분할은 원본 생성기 결과를 그대로 물려받는다(원본 summary의 leakage가 통과여야 한다).
- prompt = 토크나이저 chat template(system·user, add_generation_prompt), completion = 프로필 `call_format` 정답 + 턴 끝 토큰.
- 템플릿이 한 응답에 호출 여러 개를 표현하지 못하는 모델(`parallel_calls = false`)은 다중 호출 샘플을 빼고 건수를 남긴다.
- 평가(plan_accuracy)는 모델 중립인 원본 폴더(`out/finetune`)로 한다. 이 출력은 학습(train_lora.py) 입력이다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .callformat import CALL_FORMATS
from .profile import ModelProfile, load_profile
from .render import render_completion, render_prompt
from .templates import Call

ApplyChatTemplate = Callable[..., str]


def _calls(record: Mapping[str, Any]) -> list[Call]:
    assistant = record["messages"][2]
    return [Call(c["function"]["name"], dict(c["function"]["arguments"])) for c in assistant["tool_calls"]]


def rerender_record(
    record: Mapping[str, Any],
    tools: Sequence[Mapping[str, Any]],
    profile: ModelProfile,
    apply_chat_template: ApplyChatTemplate | None,
    *,
    thinking: bool,
) -> dict[str, Any] | None:
    """레코드 하나를 프로필 형식으로. 표현할 수 없는 샘플(다중 호출)은 None."""
    calls = _calls(record)
    if len(calls) > 1 and not profile.render.parallel_calls:
        return None
    system, user = record["messages"][0]["content"], record["messages"][1]["content"]
    if profile.render.mode == "qwen3_builtin":
        prompt = render_prompt(system, tools, user, thinking=thinking)
        completion = render_completion(calls, thinking=thinking)
    else:
        if apply_chat_template is None:
            raise ValueError(f"{profile.name}: chat_template 모드는 토크나이저가 필요하다")
        prompt = apply_chat_template(
            record["messages"][:2],
            tools=list(tools),
            tokenize=False,
            add_generation_prompt=True,
            **profile.chat_template_kwargs(thinking=thinking),
        )
        completion = CALL_FORMATS[profile.render.call_format].render(calls) + profile.render.end_of_turn
    return {**record, "prompt": prompt, "completion": completion}


def rerender_split(
    records: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    profile: ModelProfile,
    apply_chat_template: ApplyChatTemplate | None,
    *,
    thinking: bool,
) -> tuple[list[dict[str, Any]], int]:
    """(렌더링한 레코드, 뺀 건수)."""
    rendered = [rerender_record(r, tools, profile, apply_chat_template, thinking=thinking) for r in records]
    kept = [r for r in rendered if r is not None]
    return kept, len(rendered) - len(kept)


def rerender_summary(
    source: Mapping[str, Any], profile: ModelProfile, *, skipped: Mapping[str, int], source_hashes: Mapping[str, str]
) -> dict[str, Any]:
    """원본 summary에서 render만 바꾸고 출처(원본 해시·뺀 건수)를 남긴다. 분할·누출 결과는 원본 그대로."""
    render = source["render"]
    return {
        **source,
        "render": profile.summary_render(thinking=bool(render["thinking"]), prompt_version=render["prompt_version"]),
        "rerendered_from": {
            "render": render,
            "sha256": dict(source_hashes),
            "skipped_multi_call": dict(skipped),
            "unverified": list(profile.unverified),
        },
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.ext.finetune.rerender", description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=Path("out/finetune"), help="생성기 출력 폴더")
    parser.add_argument("--profile", required=True, help="ai/finetune/models/<이름>.toml 이름 또는 경로")
    parser.add_argument("--tokenizer", default=None, help="생략하면 프로필 hf_id")
    parser.add_argument("--revision", default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    profile = load_profile(args.profile)
    source = json.loads((args.data / "summary.json").read_text(encoding="utf-8"))
    if source.get("leakage", {}).get("passed") is not True:
        print(f"원본 누출 검사가 통과 상태가 아니다: {source.get('leakage')}", file=sys.stderr)
        return 1
    tools = json.loads((args.data / "tools.json").read_text(encoding="utf-8"))
    apply = None
    if profile.render.mode == "chat_template":
        from transformers import AutoTokenizer  # 학습·렌더링 환경에만 있다(uv run --with transformers)

        apply = AutoTokenizer.from_pretrained(
            args.tokenizer or profile.hf_id, revision=args.revision
        ).apply_chat_template
    thinking = bool(source["render"]["thinking"])
    args.out.mkdir(parents=True, exist_ok=True)
    skipped, hashes = {}, {}
    for split in ("train", "eval"):
        path = args.data / f"{split}.jsonl"
        hashes[split] = _sha256(path)
        rows, skipped[split] = rerender_split(_read_jsonl(path), tools, profile, apply, thinking=thinking)
        (args.out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
    (args.out / "tools.json").write_bytes((args.data / "tools.json").read_bytes())
    summary = rerender_summary(source, profile, skipped=skipped, source_hashes=hashes)
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "profile": profile.name,
                "render": summary["render"],
                **{k: v for k, v in summary["rerendered_from"].items() if k != "render"},
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
