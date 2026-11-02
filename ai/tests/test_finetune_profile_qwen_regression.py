"""Qwen3 본 경로 회귀: 모델 프로필 분리 전후로 학습 데이터 바이트가 같아야 한다.

기준 해시는 합성 데이터 e3(`feat/ai-p3-a01-e3-count` ee73494, N기 개수 표현 추가)에서 같은 명령
(`python -m watt_ai.ext.finetune`, 기본 시드)으로 만든 train.jsonl·eval.jsonl 값이다(RUNBOOK 3-E3 표).
e3 당시 기본 프롬프트 판은 `plan_v0`이었다. 기본 판이 `plan_v2`로 바뀐 뒤(d86af81)에도 같은 바이트를 확인하도록
`--prompt-version`을 e3 값으로 고정한다(기본 판이 바뀌면 system 프롬프트만 달라져 해시가 바뀐다).
GPU Pod 학습 데이터와 같은 값이어야 RNGD·재학습 비교가 같은 데이터를 쓴다.
이전 기준은 e2(749181d, train 314a08ed…, eval 같음)와 e1(b77dfce, train 24ef0233…).
생성기 규칙(템플릿·정답·분할)을 일부러 바꿨거나 제공 데이터(00 설비마스터, 05 공개 질문 — 오염 제거에 쓴다)가
바뀌었다면 이 값을 새 해시로 바꾸고 PR 본문에 이유를 적는다.
렌더링 문자열 자체(데이터 없이)는 test_finetune_render.py의 고정 문자열이 확인한다.
"""

import hashlib

import pytest

from watt_ai.ext.finetune import rerender
from watt_ai.ext.finetune.__main__ import main
from watt_data.paths import find_data_dir

E3_PROMPT_VERSION = "plan_v0"  # e3 생성 당시 CURRENT_PLAN

BASELINE_SHA256 = {
    "train.jsonl": "1839070cda781b59f702fa8dd01f661b0ca37bb25f9748d2d7c2938cf6dc91cd",
    "eval.jsonl": "f31c37404168695537b49e646acf3e979b1fd41c5f5667d1b108ed359e6f8f81",
}


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_generator_and_qwen_rerender_keep_training_bytes(tmp_path, capsys):
    data = tmp_path / "finetune"
    assert main(["--out", str(data), "--prompt-version", E3_PROMPT_VERSION]) == 0
    assert (
        main(["--out", str(tmp_path / "explicit"), "--prompt-version", E3_PROMPT_VERSION, "--profile", "qwen3-8b"]) == 0
    )
    again = tmp_path / "rerendered"
    assert rerender.main(["--data", str(data), "--profile", "qwen3-8b", "--out", str(again)]) == 0
    capsys.readouterr()
    for name, expected in BASELINE_SHA256.items():
        assert _sha(data / name) == expected, name
        assert _sha(tmp_path / "explicit" / name) == expected, name
        assert _sha(again / name) == expected, name


def test_generator_refuses_chat_template_profiles(tmp_path, capsys):
    assert main(["--out", str(tmp_path), "--profile", "llama31-8b"]) == 2
    assert "rerender" in capsys.readouterr().err
