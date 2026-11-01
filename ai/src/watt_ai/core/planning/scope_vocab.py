"""범위 밖 어휘 한 곳: 제공 데이터에 없는 항목(데이터사전 53행 "REC·실제 정산 실적·설비 고장 이력 등"의 일반 어휘).

규칙 해석기(`rules`, 예비 경로 거부), 인자 검증(`arg_check`, 힌트와 어긋난 refuse 판단), 학습 데이터 생성
(`ext.finetune.lexicon`, 미지원 항목 거부 샘플)이 같은 표를 쓴다. 공개 질문 문구가 아니라 도메인 일반 어휘다.

- `UNSUPPORTED_ITEMS`: 항목 문구. 질문과는 정규화(`hints.compact`: 공백·기호·대소문자 무시) 뒤 포함 여부로 비교한다.
  순서를 바꾸면 학습 데이터 바이트가 바뀐다(생성기가 이 순서로 고른다).
- `OUT_OF_SCOPE`: 문구 표로 다 적기 어려운 핵심어. `REC`는 영문 글자만 경계로 본다("REC가격"·"REC를"은 맞고
  "RECORD"는 안 맞는다 — 한글도 단어 문자라 `\\b`를 쓰지 않는다).
"""

from __future__ import annotations

import re

from ..hints import compact

UNSUPPORTED_ITEMS: tuple[str, ...] = (
    "인버터 효율",
    "인버터 고장 이력",
    "설비 고장 횟수",
    "패널 표면 온도",
    "모듈 오염도",
    "REC 가격",
    "REC 수익",
    "실제 정산 금액",
    "유지보수 비용",
    "송전 손실률",
    "탄소 감축량",
    "미세먼지 농도",
    "풍력 발전량",
    "제주 SMP",
    "전력 수요량",
    "출력 제한 횟수",
    "모듈 교체 일정",
    "운영 인력 현황",
)
OUT_OF_SCOPE = re.compile(
    r"(?<![A-Za-z])REC(?![A-Za-z])|재생에너지공급인증서|실제\s*정산|고장\s*이력|설비\s*고장"
    r"|(?:패널|모듈|인버터|셀|PCS)\s*(?:표면\s*)?(?:온도|가동률)",
    re.I,
)
_ITEM_KEYS = tuple(compact(item) for item in UNSUPPORTED_ITEMS)


def out_of_scope(text: str) -> bool:
    """질문에 제공 데이터 밖 항목 어휘가 있는지."""
    if OUT_OF_SCOPE.search(text):
        return True
    normalized = compact(text)
    return any(key in normalized for key in _ITEM_KEYS)
