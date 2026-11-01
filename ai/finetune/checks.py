"""학습 전·중 점검: 학습 라이브러리 import, 템플릿 일치, 토큰 길이 → max_seq_length, 프롬프트 마스킹.

토크나이저·배치는 인자로 받는다(torch 없이 가짜 객체로 테스트). 어긋나면 예외로 학습을 멈춘다.
"""

from __future__ import annotations

import importlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

IGNORE_INDEX = -100


class CheckError(RuntimeError):
    """학습을 시작하면 안 되는 불일치."""


# ── 0. 학습 라이브러리 import ──────────────────────────────────────────
# 학습 단계에서 쓰는 import. --check-only도 이것을 먼저 확인한다(torch·torchvision 빌드 불일치는 peft import에서 드러난다).
TRAINING_IMPORTS: tuple[tuple[str, str | None], ...] = (
    ("torch", None),
    ("transformers", "PreTrainedModel"),
    ("peft", "LoraConfig"),
    ("trl", "SFTTrainer"),
    ("datasets", "Dataset"),
)
OPTIONAL_IMPORTS = ("torchvision",)  # 설치돼 있으면 transformers가 불러온다. torch와 같은 빌드여야 한다


def check_training_imports(importer: Callable[[str], Any] = importlib.import_module) -> dict[str, str]:
    """학습에 쓰는 모듈을 불러 보고 버전을 돌려준다. 실패하면 CheckError(원인 예외를 함께 적는다)."""
    versions: dict[str, str] = {}
    for name in OPTIONAL_IMPORTS:
        try:
            versions[name] = str(getattr(importer(name), "__version__", "?"))
        except ModuleNotFoundError:
            continue
        except Exception as error:  # noqa: BLE001 — 빌드 불일치는 RuntimeError 등 여러 형태로 나온다
            raise CheckError(
                f"{name} import 실패: {type(error).__name__}: {error} — torch와 같은 빌드인지 확인"
            ) from error
    for name, attribute in TRAINING_IMPORTS:
        try:
            module = importer(name)
            if attribute:
                getattr(module, attribute)  # transformers 등은 속성에 접근할 때 하위 모듈을 불러온다
        except Exception as error:  # noqa: BLE001
            target = f"{name}.{attribute}" if attribute else name
            raise CheckError(f"{target} import 실패: {type(error).__name__}: {error}") from error
        versions[name] = str(getattr(module, "__version__", "?"))
    return versions


# ── 1. 템플릿 일치 ────────────────────────────────────────────────────
def check_template(
    records: Sequence[Mapping[str, Any]],
    apply_chat_template: Callable[..., str],
    tools: Sequence[Mapping[str, Any]],
    *,
    template_kwargs: Mapping[str, Any],
    suffix: str = "\n",
    full: bool = True,
    limit: int = 50,
) -> int:
    """우리가 렌더링한 문자열이 토크나이저 채팅 템플릿과 같은지 앞 limit건 확인. 확인한 건수를 돌려준다.

    full: prompt + completion + suffix == 템플릿 전체(Qwen3은 completion이 `<|im_end|>`로 끝나고 템플릿이 줄바꿈을 더 붙인다).
    full이 아니면(템플릿이 assistant tool_calls를 렌더링하지 않는 모델) prompt == 템플릿(system·user, add_generation_prompt)만 본다.
    template_kwargs: 학습 데이터 summary.json `render.template_kwargs`(예: enable_thinking, date_string).
    """
    checked = 0
    for index, record in enumerate(records[:limit]):
        if full:
            messages, ours, generation = record["messages"], record["prompt"] + record["completion"] + suffix, False
        else:
            messages, ours, generation = record["messages"][:2], record["prompt"], True
        expected = apply_chat_template(
            messages, tools=list(tools), tokenize=False, add_generation_prompt=generation, **template_kwargs
        )
        if ours != expected:
            at = next(
                (i for i, (a, b) in enumerate(zip(ours, expected, strict=False)) if a != b),
                min(len(ours), len(expected)),
            )
            raise CheckError(
                f"템플릿 불일치(샘플 {index}, {at}번째 문자): ours={ours[at - 40 : at + 40]!r} "
                f"template={expected[at - 40 : at + 40]!r}"
            )
        checked += 1
    return checked


# ── 2. 토큰 길이 ──────────────────────────────────────────────────────
@dataclass(frozen=True)
class LengthReport:
    count: int
    prompt_max: int
    completion_max: int
    total_max: int
    total_mean: float
    total_p99: int
    max_seq_length: int


def measure_lengths(
    records: Sequence[Mapping[str, Any]],
    count_tokens: Callable[[str], int],
    *,
    requested: int | None = None,
    margin: int = 32,
    multiple: int = 64,
    model_limit: int | None = None,
) -> LengthReport:
    """prompt·completion을 따로 센다(TRL도 따로 토큰화해 이어 붙인다). 잘리는 샘플이 하나도 없게 max_seq_length를 정한다.

    requested가 있으면 그 값을 쓰되 가장 긴 샘플보다 짧으면 멈춘다(조용히 자르지 않는다).
    """
    if not records:
        raise CheckError("측정할 샘플이 없다")
    prompts = [count_tokens(r["prompt"]) for r in records]
    completions = [count_tokens(r["completion"]) for r in records]
    totals = sorted(p + c for p, c in zip(prompts, completions, strict=True))
    longest = totals[-1]
    if requested is not None:
        if requested < longest:
            raise CheckError(f"max_seq_length {requested} < 가장 긴 샘플 {longest} 토큰")
        chosen = requested
    else:
        chosen = math.ceil((longest + margin) / multiple) * multiple
    if model_limit is not None and chosen > model_limit:
        raise CheckError(f"max_seq_length {chosen} > 모델 한도 {model_limit}")
    return LengthReport(
        count=len(records),
        prompt_max=max(prompts),
        completion_max=max(completions),
        total_max=longest,
        total_mean=round(sum(totals) / len(totals), 1),
        total_p99=totals[min(len(totals) - 1, math.ceil(0.99 * len(totals)) - 1)],
        max_seq_length=chosen,
    )


def trainer_prompt(tokenizer: Any, prompt: str) -> str:
    """학습기에 넣을 프롬프트. 템플릿이 BOS 문자열을 이미 넣었는데 토크나이저도 BOS를 붙이면 BOS가 둘이 된다
    (서빙은 템플릿 결과를 특수 토큰 없이 토큰화해 하나다). 그런 경우만 문자열 쪽 BOS를 뺀다. BOS가 없는 모델(Qwen)은 그대로."""
    bos = getattr(tokenizer, "bos_token", None)
    bos_id = getattr(tokenizer, "bos_token_id", None)
    if not bos or bos_id is None or not prompt.startswith(bos):
        return prompt
    added = tokenizer("a")["input_ids"]
    return prompt[len(bos) :] if added and added[0] == bos_id else prompt


# ── 3. 프롬프트 마스킹 ────────────────────────────────────────────────
def check_label_mask(
    labels: Sequence[Sequence[int]],
    input_ids: Sequence[Sequence[int]],
    completion_token_counts: Sequence[int],
    prompt_token_counts: Sequence[int],
) -> None:
    """손실이 assistant 응답(completion) 토큰에만 걸리는지: 라벨이 살아 있는 위치가
    프롬프트 바로 뒤에서 시작해 completion 토큰 수만큼만 이어지고, 그 값이 입력 토큰과 같아야 한다."""
    for row, (row_labels, row_ids, n_completion, n_prompt) in enumerate(
        zip(labels, input_ids, completion_token_counts, prompt_token_counts, strict=True)
    ):
        live = [i for i, label in enumerate(row_labels) if label != IGNORE_INDEX]
        if not live:
            raise CheckError(f"행 {row}: 손실이 걸린 토큰이 없다")
        if live[0] != n_prompt or len(live) != n_completion or live != list(range(n_prompt, n_prompt + n_completion)):
            raise CheckError(
                f"행 {row}: 손실 위치 {live[0]}~{live[-1]}({len(live)}개), "
                f"기대 {n_prompt}~{n_prompt + n_completion - 1}({n_completion}개) — 프롬프트 마스킹이 맞지 않는다"
            )
        if any(row_labels[i] != row_ids[i] for i in live):
            raise CheckError(f"행 {row}: 라벨이 입력 토큰과 다르다")


# ── 4. 학습 시간 추정 ─────────────────────────────────────────────────
def estimate_training_hours(
    samples: int, epochs: float, mean_tokens: float, tokens_per_s: Sequence[float]
) -> dict[str, Any]:
    """학습 토큰 수 = 샘플 수 × epoch × 샘플당 평균 토큰, 시간 = 학습 토큰 수 ÷ 처리량(토큰/초) ÷ 3600.

    처리량은 가정값이다(실측 아님). 패딩·평가·체크포인트 저장 시간은 넣지 않는다.
    """
    total = samples * epochs * mean_tokens
    return {
        "formula": "학습 샘플 수 × epoch × 샘플당 평균 토큰 ÷ 처리량(토큰/초) ÷ 3600",
        "samples": samples,
        "epochs": epochs,
        "mean_tokens": mean_tokens,
        "total_tokens": round(total),
        "hours_by_tokens_per_s": {str(int(t)): round(total / t / 3600, 2) for t in tokens_per_s},
        "excludes": "패딩·평가·체크포인트 저장 시간",
    }
