"""LLM 서술의 숫자 가림·복원. 순수 함수만 둔다(LLM 호출은 `composer`).

템플릿 요약의 수량(부호·숫자·배수·단위를 한 덩어리로)·날짜 조각·설비 ID를 `[[n]]` 자리표시자로 가려 LLM에 넘기고,
LLM이 다시 쓴 문장에 원래 문자열을 되돌려 넣는다. 숫자와 그 단위는 템플릿(코드)에서만 온다(과제 규칙 1).
자리표시자는 템플릿과 같은 순서로 한 번씩만 쓴다(설비·수치 짝, 기간 시작·끝이 바뀌지 않게).
넘기는 것은 요청 결과 문장(`SummaryParts.head`)뿐이다. 계산 기준·결론·데이터 한계는 코드가 그대로 붙인다(`composer`).
다음이면 서술을 버리고 템플릿을 쓴다.

    stray_digit          자리표시자 밖에 숫자 문자(유니코드 숫자 계열 전체)가 있다
    number_word          템플릿에 없던 수사·배수어("두 배", "절반", "%")가 생겼다
    claim_word           비교·순위·증감·인과·예측 어휘("가장", "증가", "영향", "예측")가 템플릿과 다르게 생기거나 빠졌다
    unknown_placeholder  넘기지 않은 번호의 자리표시자가 있다
    dropped_placeholder  넘긴 자리표시자가 빠졌다(수치·기간을 잃는다)
    reordered            자리표시자 순서가 템플릿과 다르거나 같은 자리표시자를 두 번 썼다
    glued                자리표시자를 띄우지 않고 붙여 썼다(새 숫자처럼 읽힌다)
    relabeled            자리표시자 사이 구간의 항목 이름이 템플릿과 다르다(빠짐·다른 구간으로 밀림·새 이름),
                         또는 쉼표가 있던 구간에서 빠지거나 없던 구간에 생겼다(설비·항목과 값의 짝이 흐려진다)
    too_long             되돌린 문장이 남은 길이(`room`)를 넘는다
    empty                서술이 비었다
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from watt_contracts import UNITS

from .trace import FACILITY_SHAPE

_UNIT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
# 단위는 영문자로 이어지지 않을 때만 붙인다(`kW`가 `kWh`의 앞부분을 먹지 않게, 긴 단위 먼저)
_QUANTITY = rf"(?<![\w.,-])-?\d+(?:[.,:-]\d+)*(?:만|억)?(?:\s?(?:{_UNIT})(?![A-Za-z]))?(?:[년월일위])?"
_SPAN = re.compile(rf"(?<![A-Za-z0-9]){FACILITY_SHAPE}(?![A-Za-z0-9])|{_QUANTITY}")
_PLACEHOLDER = re.compile(r"\[\[(\d+)\]\]")
# 붙여 쓴 자리표시자 쌍(`[[3]]~[[4]]`). 템플릿에 있던 쌍만 허용한다
_GLUED = re.compile(r"\[\[(\d+)\]\]([^\s\[\]]?)(?=\[\[(\d+)\]\])")
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_NATIVE = "한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무|스물|서른|마흔|쉰|수십|수백|수천|몇"
_COUNTER = "배|곳|개|기|번|차례|달|해|날|주|시간|가지|군데|분의|퍼센트|할"
_SINO = "[일이삼사오육칠팔구]?[십백천만억]+|[일이삼사오육칠팔구](?=\\s*(?:배|퍼센트|분의|할))"
# 수사·배수어. 오탐(예: "열기")은 템플릿으로 되돌릴 뿐이라 넓게 잡는다
_NUMBER_WORD = re.compile(
    rf"(?<![가-힣])(?:{_NATIVE})\s*(?:{_COUNTER})|(?<![가-힣])(?:{_SINO})|절반|퍼센트|%|(?<![가-힣])배(?![가-힣])"
)
_WORD = re.compile(r"[가-힣A-Za-z]+")
# 구간에 새로 써도 되는 연결 어미·조사(항목 이름이 아닌 말). 나머지 새 단어는 항목 이름으로 보고 버린다
_CONNECTIVES = frozenset(
    "이며 이고 이었고 이었으며 였고 였으며 입니다 이었습니다 였습니다 와 과 및 그리고 각각 모두 또한 "
    "은 는 이 가 의 로 으로 에 에서".split()
)
_PARTICLE_TAIL = re.compile(r"[가-힣]{0,3}")
# 숫자 없이도 뜻을 바꾸는 주장 어휘(일반어). 템플릿과 어휘별 횟수가 같아야 한다
_CLAIM_WORD = re.compile(
    "가장|최고|최저|최대|최소|높았|높은|높습|높게|낮았|낮은|낮습|낮게|증가|감소|늘었|늘어|줄었|줄어|상승|하락|"
    "영향|때문|원인|기여|예측|전망|추세|추정|대비|보다|비해|크게|많았|적었|순위"
)


@dataclass(frozen=True)
class Masked:
    """`text`: LLM에 넘길 가린 문장."""

    text: str
    spans: tuple[str, ...]  # 자리표시자 n(1부터)의 원래 문자열


@dataclass(frozen=True)
class Restored:
    """`text`가 None이면 서술을 버린다. `reason`은 위 표의 코드."""

    text: str | None
    reason: str | None = None


def mask(sentence: str) -> Masked:
    spans: list[str] = []

    def replace(match: re.Match[str]) -> str:
        spans.append(match.group(0))
        return f"[[{len(spans)}]]"

    return Masked(_SPAN.sub(replace, sentence.strip()), tuple(spans))


def restore(reply: str, masked: Masked, room: int) -> Restored:
    """`room`: 되돌린 문장에 허용하는 길이(06 상한에서 코드가 붙일 뒷부분을 뺀 값)."""
    text = " ".join(_THINK.sub("", reply).split())
    if not text:
        return Restored(None, "empty")
    bare = _PLACEHOLDER.sub(" ", text)
    if any(unicodedata.category(c).startswith("N") for c in bare):
        return Restored(None, "stray_digit")
    template = _PLACEHOLDER.sub(" ", masked.text)
    if len(_NUMBER_WORD.findall(bare)) > len(_NUMBER_WORD.findall(template)):
        return Restored(None, "number_word")
    if Counter(_CLAIM_WORD.findall(bare)) != Counter(_CLAIM_WORD.findall(template)):
        return Restored(None, "claim_word")
    used = [int(n) for n in _PLACEHOLDER.findall(text)]
    if any(n < 1 or n > len(masked.spans) for n in used):
        return Restored(None, "unknown_placeholder")
    if set(used) != set(range(1, len(masked.spans) + 1)):
        return Restored(None, "dropped_placeholder")
    if used != sorted(set(used)):
        return Restored(None, "reordered")
    if not set(_GLUED.findall(text)) <= set(_GLUED.findall(masked.text)):
        return Restored(None, "glued")
    if not _same_labels(_PLACEHOLDER.split(masked.text)[::2], _PLACEHOLDER.split(text)[::2]):
        return Restored(None, "relabeled")
    restored = _PLACEHOLDER.sub(lambda m: masked.spans[int(m.group(1)) - 1], text)
    if len(restored) > room:
        return Restored(None, "too_long")
    return Restored(restored)


def _same_labels(template: list[str], reply: list[str]) -> bool:
    """자리표시자 사이 구간마다: 템플릿 단어는 조사만 붙어 남고, 새 단어는 연결 어미·조사뿐이며,
    쉼표가 항목 이름 앞뒤 같은 자리에 있다(연결 어미는 자리 비교에서 뺀다)."""
    for before, after in zip(template, reply, strict=True):
        if _shape(before) != _shape(after):
            return False
        kept, words = _WORD.findall(before), _WORD.findall(after)
        if not all(any(_extends(w, k) for w in words) for k in kept):
            return False
        if not all(w in _CONNECTIVES or any(_extends(w, k) for k in kept) for w in words):
            return False
    return True


def _extends(word: str, label: str) -> bool:
    """`word`가 `label`에 조사·어미(한글 3자 이내)만 붙인 말인지."""
    return word.startswith(label) and bool(_PARTICLE_TAIL.fullmatch(word[len(label) :]))


def _shape(segment: str) -> tuple[str, ...]:
    """구간의 모양: 항목 이름 덩어리(`W`)와 쉼표의 순서. 연결 어미·조사는 뺀다."""
    shape: list[str] = []
    for token in re.findall(r"[가-힣A-Za-z]+|,", segment):
        mark = token if token == "," else ("" if token in _CONNECTIVES else "W")
        if mark and (not shape or shape[-1] != mark):
            shape.append(mark)
    return tuple(shape)
