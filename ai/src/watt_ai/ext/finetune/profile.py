"""모델 프로필: 모델마다 다른 렌더링·도구 호출 형식·thinking 키·서빙 파서·FP8 기준 모델을 한 파일에 둔다.

프로필 파일은 `ai/finetune/models/<이름>.toml`(표준 라이브러리 tomllib로 읽는다, 새 의존성 없음).
질의·정답 도구 호출·홀드아웃 분할·누출 검사는 모델과 무관하게 공통이고, 프로필은 문자열 렌더링과 서빙·요청 옵션만 정한다.

- `render.mode = "qwen3_builtin"`: 생성기 내장 렌더러(`render.py`). Qwen3 본 경로 — 바뀌면 학습 데이터 해시가 바뀐다
- `render.mode = "chat_template"`: 프롬프트는 모델 토크나이저의 chat template으로, 정답은 `call_format`으로 렌더링(`rerender.py`)
- `unverified`: 공식 문서·모델 카드로 확인하지 못한 값의 키 목록. 실행 전에 확인하고 지운다
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .callformat import CALL_FORMATS

PROFILE_DIR = Path(__file__).resolve().parents[4] / "finetune" / "models"
DEFAULT_PROFILE = "qwen3-8b"
MODES = ("qwen3_builtin", "chat_template")


class ProfileError(ValueError):
    """프로필 파일이 없거나 값이 맞지 않음."""


@dataclass(frozen=True)
class RenderSpec:
    mode: str
    call_format: str
    end_of_turn: str
    template_suffix: str  # 템플릿 전체 렌더링에서 정답(end_of_turn) 뒤에 붙는 문자열
    parallel_calls: bool  # 한 응답에 도구 호출 여러 개를 템플릿이 표현할 수 있는가
    template_renders_tool_calls: bool  # 템플릿이 assistant tool_calls를 렌더링하는가(아니면 프롬프트만 대조)
    thinking_kwarg: str  # 비우면 thinking 키를 보내지 않는다
    template_kwargs: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ServeSpec:
    tool_call_parser: str
    reasoning_parser: str = ""
    chat_template: str = ""
    extra_args: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelProfile:
    name: str
    hf_id: str
    render: RenderSpec
    serve: ServeSpec
    fp8_reference: str = ""
    unverified: tuple[str, ...] = ()

    def chat_template_kwargs(self, *, thinking: bool) -> dict[str, Any]:
        """학습 렌더링과 평가 요청에 같은 값을 쓴다."""
        if not self.render.thinking_kwarg:
            if thinking:
                raise ProfileError(f"{self.name}: thinking 키가 없는 모델에 thinking=true를 요구했다")
            return dict(self.render.template_kwargs)
        return {**self.render.template_kwargs, self.render.thinking_kwarg: thinking}

    def summary_render(self, *, thinking: bool, prompt_version: str) -> dict[str, Any]:
        """summary.json `render`. 학습 스크립트(train_lora.py)는 watt_ai를 import하지 않고 이 값만 읽는다."""
        fmt = "qwen3_chat_template_tools" if self.render.mode == "qwen3_builtin" else "chat_template"
        return {
            "format": fmt,
            "thinking": thinking,
            "prompt_version": prompt_version,
            "profile": self.name,
            "call_format": self.render.call_format,
            "template_kwargs": self.chat_template_kwargs(thinking=thinking),
            "template_suffix": self.render.template_suffix,
            "template_renders_tool_calls": self.render.template_renders_tool_calls,
        }


def _require(table: dict[str, Any], key: str, kind: type, where: str) -> Any:
    if key not in table:
        raise ProfileError(f"{where}: {key} 없음")
    if not isinstance(table[key], kind):
        raise ProfileError(f"{where}: {key}는 {kind.__name__}여야 한다")
    return table[key]


def parse_profile(data: dict[str, Any], where: str = "profile") -> ModelProfile:
    r = _require(data, "render", dict, where)
    s = _require(data, "serve", dict, where)
    render = RenderSpec(
        mode=_require(r, "mode", str, where),
        call_format=_require(r, "call_format", str, where),
        end_of_turn=_require(r, "end_of_turn", str, where),
        template_suffix=_require(r, "template_suffix", str, where),
        parallel_calls=_require(r, "parallel_calls", bool, where),
        template_renders_tool_calls=_require(r, "template_renders_tool_calls", bool, where),
        thinking_kwarg=_require(r, "thinking_kwarg", str, where),
        template_kwargs=dict(r.get("template_kwargs", {})),
    )
    if render.mode not in MODES:
        raise ProfileError(f"{where}: render.mode {render.mode!r}는 {MODES} 중 하나")
    if render.call_format not in CALL_FORMATS:
        raise ProfileError(
            f"{where}: render.call_format {render.call_format!r}가 등록돼 있지 않다({sorted(CALL_FORMATS)})"
        )
    if render.mode == "qwen3_builtin" and render.call_format != "hermes":
        raise ProfileError(f"{where}: qwen3_builtin은 hermes 형식만 렌더링한다")
    serve = ServeSpec(
        tool_call_parser=_require(s, "tool_call_parser", str, where),
        reasoning_parser=s.get("reasoning_parser", ""),
        chat_template=s.get("chat_template", ""),
        extra_args=tuple(s.get("extra_args", ())),
    )
    return ModelProfile(
        name=_require(data, "name", str, where),
        hf_id=_require(data, "hf_id", str, where),
        render=render,
        serve=serve,
        fp8_reference=data.get("fp8_reference", ""),
        unverified=tuple(data.get("unverified", ())),
    )


def profile_names(directory: Path = PROFILE_DIR) -> list[str]:
    return sorted(path.stem for path in directory.glob("*.toml"))


def load_profile(name_or_path: str | Path = DEFAULT_PROFILE, directory: Path = PROFILE_DIR) -> ModelProfile:
    """이름(`qwen3-8b`)이면 `ai/finetune/models/<이름>.toml`, 경로면 그 파일."""
    path = Path(name_or_path)
    if path.suffix != ".toml":
        path = directory / f"{name_or_path}.toml"
    if not path.is_file():
        raise ProfileError(f"프로필 없음: {path} (있는 것: {profile_names(directory)})")
    profile = parse_profile(tomllib.loads(path.read_text(encoding="utf-8")), str(path))
    if path.stem != profile.name:
        raise ProfileError(f"{path}: 파일 이름과 name {profile.name!r}이 다르다")
    return profile
