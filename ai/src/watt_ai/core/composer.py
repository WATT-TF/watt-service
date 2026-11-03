"""LLM 서술: 템플릿 요약을 LLM이 다시 쓰고, 숫자 가림·검증을 통과할 때만 그 문장을 쓴다.

`LLM_COMPOSER_MODEL`을 지정했을 때만 켠다(`service.composer_for`). 채점용 구성은 비워 두어 템플릿이고,
확장용 구성이 서술을 켠다(DEC-20261103-02).
LLM에는 요청 결과 문장(`SummaryParts.head`)을 숫자를 가려(`narration.mask`) 넘긴다. 계산 기준·결론·데이터 한계
(`tail`)는 넘기지 않고 그대로 붙인다. figures·caveat는 바꾸지 않는다. 다음이면 템플릿을 쓴다.

    connection·timeout·bad_response   LLM 호출 실패(`LLMError.reason`)
    narration 코드                    자리표시자 규칙 위반(`narration.restore`)
    skipped                           answered가 아닌 답(부분·거부 사유 문장은 템플릿 그대로 둔다)
    rejected                          되돌린 답이 06 스키마·숫자 추적·caveat 검증을 못 넘음

결과는 `Narration.outcome`으로 남긴다: `llm` 또는 `template:<사유>`. 추적 로그 `narration`에 들어간다.
프롬프트 파일은 system 본문과 `---user---` 아래 user 틀로 나뉜다. 틀의 `{question}`·`{status}`·`{draft}`를 채운다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, Protocol

from .llm import ChatClient, LLMError
from .narration import Masked, mask, restore
from .summary import MAX_SUMMARY_CHARS, SummaryParts

CURRENT_COMPOSE = "compose_v2"
_USER_SPLIT = "\n---user---\n"
LLM_OUTCOME = "llm"
REJECTED = "rejected"
SKIPPED = "skipped"
COMPOSED_STATUSES = frozenset({"answered"})


class Composer(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def compose(self, question: str, status: str, draft: Masked) -> str:
        """가린 초안 → 다시 쓴 문장(자리표시자 포함). 실패는 `LLMError`."""
        ...


@dataclass(frozen=True)
class Narration:
    summary: str
    outcome: str


def compose_prompt(version: str = CURRENT_COMPOSE) -> tuple[str, str]:
    """(system 본문, user 틀)."""
    text = files("watt_ai.core.prompts").joinpath(f"{version}.md").read_text(encoding="utf-8")
    system, user = text.split(_USER_SPLIT, 1)
    return system.strip(), user.strip()


@dataclass(frozen=True)
class LLMComposer:
    client: ChatClient
    system: str
    user: str
    prompt_version: str = CURRENT_COMPOSE

    @classmethod
    def from_client(cls, client: ChatClient, version: str = CURRENT_COMPOSE) -> LLMComposer:
        return cls(client, *compose_prompt(version), version)

    @property
    def model(self) -> str:
        return self.client.model

    def compose(self, question: str, status: str, draft: Masked) -> str:
        values = {"{question}": question, "{status}": status, "{draft}": draft.text}
        user = self.user
        for placeholder, value in values.items():
            user = user.replace(placeholder, value)
        messages = [{"role": "system", "content": self.system}, {"role": "user", "content": user}]
        return self.client.complete(messages, ()).content


def narrate(
    answer: Mapping[str, Any], parts: SummaryParts, composer: Composer, accepts: Callable[[dict[str, Any]], bool]
) -> Narration:
    """`parts`: 답 요약의 조각(`head`만 다시 쓴다). `accepts`: 요약만 바꾼 답이 검증을 넘는지(06·추적·caveat)."""
    template = answer["answer_summary"]
    if answer["status"] not in COMPOSED_STATUSES:
        return Narration(template, f"template:{SKIPPED}")
    draft = mask(parts.head)
    if not draft.text:
        return Narration(template, f"template:{SKIPPED}")
    try:
        reply = composer.compose(answer["question"], answer["status"], draft)
    except LLMError as error:
        return Narration(template, f"template:{error.reason}")
    restored = restore(reply, draft, MAX_SUMMARY_CHARS - len(parts.tail) - 1)
    if restored.text is None:
        return Narration(template, f"template:{restored.reason}")
    summary = SummaryParts(restored.text, parts.tail).text
    if not accepts({**answer, "answer_summary": summary}):
        return Narration(template, f"template:{REJECTED}")
    return Narration(summary, LLM_OUTCOME)


def apply_narration(answer: dict[str, Any], narration: Narration, composer: Composer) -> str:
    """요약을 바꾸고 결과 코드를 돌려준다. meta에는 문항 결과와 관계없이 서술 구성(모델·프롬프트 판)을 덧붙인다 —
    같은 실행 안에서 `meta.model`·`prompt_version`이 문항마다 갈리지 않게. 문항별 채택 여부는 추적 로그 `narration`."""
    answer["answer_summary"] = narration.summary
    meta = answer["meta"]
    if composer.model != meta["model"]:
        meta["model"] = f"{meta['model']}+{composer.model}"
    meta["prompt_version"] = f"{meta['prompt_version']}+{composer.prompt_version}"
    return narration.outcome
