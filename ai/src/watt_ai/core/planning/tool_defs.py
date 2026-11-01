"""LLM에 넘길 도구 정의(OpenAI 호환 `tools`, JSON Schema 인자).

도구 정의는 여기서 새로 쓰지 않고 확정 스키마(P1-X01)를 구현한 `watt_data.query.registry.declarations()`에서
만든다. 그래서 LLM이 보는 인자 스키마와 registry가 실제로 검사하는 스키마가 한 벌이다(gemma v4.1 학습도 같은 선언).

- 실행 함수가 없는 도구(`run is None`)는 빼서 LLM이 계획에 넣지 못하게 한다(`not_implemented`는 바로 차단, DEC-20261027-03).
- 돌려주는 값은 깊은 복사본이다 — 요청 본문을 고쳐도 registry 선언이 바뀌지 않는다.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

from watt_data.query import registry


def implemented_tool_names() -> tuple[str, ...]:
    """LLM에 보여 줄 도구 이름(registry 등록 순서)."""
    return tuple(tool.spec.name for tool in registry.TOOLS if tool.run is not None)


def tool_definitions(names: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """도구 정의 목록. `names`를 주면 그 도구만(registry 등록 순서 유지), 없는 이름은 `KeyError`."""
    available = implemented_tool_names()
    wanted = available if names is None else tuple(names)
    unknown = sorted(set(wanted) - set(available))
    if unknown:
        raise KeyError(f"정의할 수 없는 도구: {', '.join(unknown)}")
    chosen = set(wanted)
    return [
        copy.deepcopy(declaration)
        for declaration in registry.declarations()
        if declaration["function"]["name"] in chosen
    ]
