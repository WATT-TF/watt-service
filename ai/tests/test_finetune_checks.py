"""ai/finetune/checks.py·merge.py 점검 함수. torch 없이 가짜 토크나이저·배치로 확인한다."""

import importlib.util
import sys
from pathlib import Path

import pytest

FINETUNE = Path(__file__).resolve().parents[1] / "finetune"


def _load(name: str):
    sys.path.insert(0, str(FINETUNE))
    spec = importlib.util.spec_from_file_location(f"finetune_{name}", FINETUNE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass가 모듈을 찾을 수 있게
    spec.loader.exec_module(module)
    return module


checks = _load("checks")
merge = _load("merge")

RECORDS = [
    {"prompt": "P1 P2 P3", "completion": "C1 C2", "messages": ["m0"]},
    {"prompt": "P1 P2 P3 P4 P5", "completion": "C1 C2 C3", "messages": ["m1"]},
]


def _words(text: str) -> int:
    return len(text.split())


def test_template_match_and_mismatch():
    good = lambda messages, **_: {"m0": "P1 P2 P3C1 C2\n", "m1": "P1 P2 P3 P4 P5C1 C2 C3\n"}[messages[0]]
    assert checks.check_template(RECORDS, good, [], template_kwargs={"enable_thinking": False}) == 2
    bad = lambda messages, **_: "다른 문자열\n"
    with pytest.raises(checks.CheckError, match="템플릿 불일치"):
        checks.check_template(RECORDS, bad, [], template_kwargs={"enable_thinking": False})


def test_template_check_passes_tools_and_thinking_flag():
    seen = {}

    def spy(messages, **kwargs):
        seen.update(kwargs)
        return "P1 P2 P3C1 C2\n"

    checks.check_template(RECORDS[:1], spy, [{"t": 1}], template_kwargs={"enable_thinking": True})
    assert seen["tools"] == [{"t": 1}] and seen["enable_thinking"] is True and seen["tokenize"] is False


def test_template_check_other_profiles_suffix_and_prompt_only():
    """다른 모델 프로필: 끝 문자열이 없거나(Llama), 템플릿이 정답을 렌더링하지 않으면 프롬프트만 대조한다(Granite 등)."""
    records = [{"prompt": "P", "completion": "C", "messages": ["sys", "user", "assistant"]}]
    seen = []

    def template(messages, **kwargs):
        seen.append((list(messages), kwargs))
        return "P" if kwargs["add_generation_prompt"] else "PC"

    assert checks.check_template(records, template, [], template_kwargs={"date_string": "d"}, suffix="") == 1
    assert seen[-1] == (["sys", "user", "assistant"], {**seen[-1][1], "add_generation_prompt": False})
    assert seen[-1][1]["date_string"] == "d" and "enable_thinking" not in seen[-1][1]
    assert checks.check_template(records, template, [], template_kwargs={}, full=False) == 1
    assert seen[-1][0] == ["sys", "user"] and seen[-1][1]["add_generation_prompt"] is True
    with pytest.raises(checks.CheckError, match="템플릿 불일치"):
        checks.check_template(records, lambda m, **k: "다름", [], template_kwargs={}, full=False)


def test_lengths_choose_rounded_limit_without_truncation():
    report = checks.measure_lengths(RECORDS, _words, margin=2, multiple=4)
    assert (report.prompt_max, report.completion_max, report.total_max) == (5, 3, 8)
    assert report.max_seq_length == 12  # (8 + 2) → 4의 배수로 올림


def test_requested_length_shorter_than_longest_sample_stops():
    with pytest.raises(checks.CheckError, match="가장 긴 샘플"):
        checks.measure_lengths(RECORDS, _words, requested=7)
    with pytest.raises(checks.CheckError, match="모델 한도"):
        checks.measure_lengths(RECORDS, _words, model_limit=8)


def test_label_mask_accepts_completion_only_loss():
    ids = [[10, 11, 12, 20, 21, 0]]
    labels = [[-100, -100, -100, 20, 21, -100]]  # 프롬프트 3 + completion 2 + 패딩
    checks.check_label_mask(labels, ids, [2], [3])


@pytest.mark.parametrize(
    "labels",
    [
        [[10, 11, 12, 20, 21, -100]],  # 프롬프트에도 손실
        [[-100, -100, -100, 20, -100, -100]],  # completion 일부 누락
        [[-100, -100, -100, -100, -100, -100]],  # 손실 없음
        [[-100, -100, -100, 20, 99, -100]],  # 라벨 ≠ 입력
    ],
)
def test_label_mask_rejects_wrong_masks(labels):
    with pytest.raises(checks.CheckError):
        checks.check_label_mask(labels, [[10, 11, 12, 20, 21, 0]], [2], [3])


def test_merged_state_check():
    assert merge.check_merged_state({"a.weight": "torch.bfloat16"}) == []
    problems = merge.check_merged_state({"a.lora_A.weight": "torch.bfloat16", "b.weight": "torch.float32"})
    assert len(problems) == 2


def test_training_time_estimate_follows_the_formula():
    estimate = checks.estimate_training_hours(4000, 2, 4125, [2000, 4000])
    assert estimate["total_tokens"] == 33_000_000
    assert estimate["hours_by_tokens_per_s"] == {"2000": 4.58, "4000": 2.29}
    assert checks.estimate_training_hours(4000, 1, 4125, [2000])["hours_by_tokens_per_s"] == {"2000": 2.29}


class _Importer:
    """가짜 import: 이름 → 모듈(SimpleNamespace) 또는 예외."""

    def __init__(self, **modules):
        self.modules = modules

    def __call__(self, name):
        value = self.modules.get(name, ModuleNotFoundError(name))
        if isinstance(value, Exception):
            raise value
        return value


def _modules(**overrides):
    from types import SimpleNamespace as M

    base = {
        "torch": M(__version__="2.7.1"),
        "transformers": M(__version__="4.53.2", PreTrainedModel=object),
        "peft": M(__version__="0.16.0", LoraConfig=object),
        "trl": M(__version__="0.19.1", SFTTrainer=object),
        "datasets": M(__version__="3.6.0", Dataset=object),
    }
    return {**base, **overrides}


def test_training_imports_report_versions_and_skip_missing_optional():
    versions = checks.check_training_imports(_Importer(**_modules()))
    assert versions == {
        "torch": "2.7.1",
        "transformers": "4.53.2",
        "peft": "0.16.0",
        "trl": "0.19.1",
        "datasets": "3.6.0",
    }
    from types import SimpleNamespace as M

    with_tv = checks.check_training_imports(_Importer(**_modules(torchvision=M(__version__="0.22.1"))))
    assert with_tv["torchvision"] == "0.22.1"


def test_training_imports_fail_on_build_mismatch_or_missing_attribute():
    from types import SimpleNamespace as M

    mismatch = RuntimeError("operator torchvision::nms does not exist")
    with pytest.raises(checks.CheckError, match="torchvision import 실패: RuntimeError"):
        checks.check_training_imports(_Importer(**_modules(torchvision=mismatch)))
    with pytest.raises(checks.CheckError, match="peft.LoraConfig import 실패"):
        checks.check_training_imports(_Importer(**_modules(peft=mismatch)))
    with pytest.raises(checks.CheckError, match="trl.SFTTrainer import 실패: AttributeError"):
        checks.check_training_imports(_Importer(**_modules(trl=M(__version__="0.1"))))
    with pytest.raises(checks.CheckError, match="torch import 실패: ModuleNotFoundError"):
        modules = _modules()
        del modules["torch"]
        checks.check_training_imports(_Importer(**modules))


class _Tok:
    """BOS를 붙이는 토크나이저(Mistral 계열)와 안 붙이는 토크나이저(Qwen 계열)의 최소 모사."""

    def __init__(self, bos, adds_bos):
        self.bos_token, self.bos_token_id, self._adds = bos, (1 if bos else None), adds_bos

    def __call__(self, text):
        return {"input_ids": ([1] if self._adds else []) + [7]}


def test_trainer_prompt_drops_template_bos_only_when_the_tokenizer_adds_its_own():
    from checks import trainer_prompt

    assert trainer_prompt(_Tok("<s>", True), "<s>[AVAILABLE_TOOLS]") == "[AVAILABLE_TOOLS]"  # BOS 둘 방지
    assert trainer_prompt(_Tok("<s>", True), "[AVAILABLE_TOOLS]") == "[AVAILABLE_TOOLS]"  # 문자열에 BOS가 없으면 그대로
    assert trainer_prompt(_Tok("<s>", False), "<s>x") == "<s>x"  # 토크나이저가 BOS를 안 붙이면 문자열을 그대로 둔다
    assert trainer_prompt(_Tok(None, False), "<|im_start|>x") == "<|im_start|>x"  # BOS가 없는 모델(Qwen)
