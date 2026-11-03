"""LLM 서술의 숫자 가림·복원. 순수 함수만 둔다(LLM 호출은 `composer`).

템플릿 요약의 수량(부호·숫자·배수·단위를 한 덩어리로)·날짜 조각·설비 ID를 `[[n]]` 자리표시자로 가려 LLM에 넘기고,
LLM이 다시 쓴 문장에 원래 문자열을 되돌려 넣는다. 숫자와 그 단위는 템플릿(코드)에서만 온다(과제 규칙 1).
공백·`~`로만 이어진 조각(`2025년 1월 BR-PV01`, `2025-01-01~2025-01-31`)은 자리표시자 하나로 묶는다.
자리표시자는 템플릿과 같은 순서로 한 번씩만 쓴다(설비·수치 짝, 기간 시작·끝이 바뀌지 않게).
넘기는 것은 요청 결과 문장(`SummaryParts.head`)뿐이다. 계산 기준·결론·데이터 한계는 코드가 그대로 붙인다(`composer`).
다음이면 서술을 버리고 템플릿을 쓴다.

    stray_digit          자리표시자 밖에 숫자 문자(유니코드 숫자 계열 전체)가 있다
    stray_symbol         한글·영문·공백·마침표·쉼표 밖의 문자가 템플릿에 없던 것이다(`−`·`±`·`▲`·`％`·한자 수사)
    number_word          템플릿에 없던 수사·배수어("두 배", "절반", "%")가 생겼다
    claim_word           비교·순위·증감·인과·예측 어휘("가장", "증가", "영향", "예측")가 템플릿과 다르게 생기거나 빠졌다
    unknown_placeholder  넘기지 않은 번호의 자리표시자가 있다
    dropped_placeholder  넘긴 자리표시자가 빠졌다(수치·기간을 잃는다)
    reordered            자리표시자 순서가 템플릿과 다르거나 같은 자리표시자를 두 번 썼다
    glued                자리표시자를 띄우지 않고 붙여 썼다(새 숫자처럼 읽힌다)
    relabeled            자리표시자 사이 구간의 항목 이름이 템플릿과 다르다(빠짐·다른 구간으로 밀림·새 이름·
                         순서 바뀜·조사·어미 목록 밖 꼬리·`각각`·`모두`·`도` 같은 새 말), 쉼표·마침표·기호의 자리나
                         수가 다르다(짝이 흐려지거나 문장이 나뉜다), 또는 값 바로 뒤에 `에서`·`로`가 새로 붙었다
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
_SPAN = rf"(?:(?<![A-Za-z0-9]){FACILITY_SHAPE}(?![A-Za-z0-9])|{_QUANTITY})"
# 공백·`~`로만 이어진 조각(날짜·설비 ID·기간)은 한 자리표시자로 가린다. LLM이 그 사이를 빼거나 풀어 쓰지 못하게
_RUN = re.compile(rf"{_SPAN}(?:[ \t]*~?[ \t]*{_SPAN})*")
_PLACEHOLDER = re.compile(r"\[\[(\d+)\]\]")
# 붙여 쓴 자리표시자 쌍. 템플릿에 있던 쌍만 허용한다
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
# 서술에 늘 써도 되는 문자. 나머지 기호는 템플릿에 있던 것만 쓴다(부호·배수·방향을 기호로 들이지 않게)
_PLAIN = re.compile(r"[가-힣A-Za-z\s.,]")
# 구간에 새로 써도 되는 연결 어미·조사(항목 이름이 아닌 말). 나머지 새 단어는 항목 이름으로 보고 버린다.
# `각각`·`모두`·`및`·`도`처럼 수량·범위 뜻이 있는 말은 넣지 않는다(템플릿에 있으면 항목 이름처럼 그대로 둔다)
_ENDINGS = "이며 이고 이었고 이었으며 였고 였으며 입니다 이었습니다 였습니다"
_PARTICLES = "은 는 이 가 의 을 를 와 과 로 으로 에 에서"
_CONNECTIVES = frozenset(f"{_ENDINGS} {_PARTICLES}".split())
# 항목 이름 뒤에 붙여 써도 되는 꼬리. 목록 밖(`이상`, `두배는`)은 항목 이름을 바꾼 것으로 본다
_TAILS = frozenset(["", *_ENDINGS.split(), *_PARTICLES.split()])
# 자리표시자 바로 뒤에 새로 붙이면 값의 출발·도착(증감)처럼 읽히는 조사
_MOTION = frozenset("에서 로 으로".split())
_TOKEN = re.compile(r"[가-힣A-Za-z]+|[^\s가-힣A-Za-z]")
# 숫자 없이도 뜻을 바꾸는 주장 어휘(일반어). 템플릿과 어휘별 횟수가 같아야 한다
_CLAIM_WORD = re.compile(
    "가장|최고|최저|최대|최소|높았|높은|높습|높게|낮았|낮은|낮습|낮게|증가|감소|늘었|늘어|줄었|줄어|상승|하락|"
    "영향|때문|원인|기여|예측|전망|추세|추정|대비|보다|비해|크게|많았|적었|순위|이상|이하|초과|미만"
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

    return Masked(_RUN.sub(replace, sentence.strip()), tuple(spans))


def restore(reply: str, masked: Masked, room: int) -> Restored:
    """`room`: 되돌린 문장에 허용하는 길이(06 상한에서 코드가 붙일 뒷부분을 뺀 값)."""
    text = " ".join(_THINK.sub("", reply).split())
    if not text:
        return Restored(None, "empty")
    bare = _PLACEHOLDER.sub(" ", text)
    if any(unicodedata.category(c).startswith("N") for c in bare):
        return Restored(None, "stray_digit")
    template = _PLACEHOLDER.sub(" ", masked.text)
    if any(not _PLAIN.match(c) and c not in template for c in bare):
        return Restored(None, "stray_symbol")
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
    """자리표시자 사이 구간마다: 템플릿 단어가 같은 순서로 한 번씩 조사·어미만 붙어 남고(`A 대비 B`를 뒤집지 않게),
    새 단어는 연결 어미·조사뿐이며, 쉼표·마침표·기호가 항목 이름 앞뒤 같은 자리에 같은 수만큼 있다.
    문장 끝 마침표만은 있어도 없어도 된다."""
    last = len(template) - 1
    for i, (before, after) in enumerate(zip(template, reply, strict=True)):
        if i == last:
            before, after = before.rstrip(" ."), after.rstrip(" .")
        if _shape(before) != _shape(after):
            return False
        kept = [k for k in _WORD.findall(before) if k not in _CONNECTIVES]  # 템플릿의 어미(`입니다`)는 바꿔도 된다
        labels = [_label_of(w, kept) for w in _WORD.findall(after) if w not in _CONNECTIVES]
        if labels != kept:
            return False
        if i > 0 and _attached(after) in _MOTION and _attached(after) != _attached(before):
            return False
    return True


def _attached(segment: str) -> str:
    """자리표시자 바로 뒤에 띄우지 않고 붙은 단어. 없으면 빈 문자열."""
    match = _WORD.match(segment)
    return match.group(0) if match else ""


def _label_of(word: str, kept: list[str]) -> str | None:
    """`word`가 조사·어미만 붙인 항목 이름(가장 긴 것). 없으면 None."""
    labels = [k for k in kept if word.startswith(k) and word[len(k) :] in _TAILS]
    return max(labels, key=len, default=None)


def _shape(segment: str) -> tuple[str, ...]:
    """구간의 모양: 항목 이름 덩어리(`W`)와 문장부호·기호 하나하나의 순서. 연결 어미·조사는 뺀다."""
    shape: list[str] = []
    for token in _TOKEN.findall(segment):
        mark = "W" if _WORD.fullmatch(token) else token
        if token in _CONNECTIVES or (mark == "W" and shape and shape[-1] == "W"):
            continue
        shape.append(mark)
    return tuple(shape)
