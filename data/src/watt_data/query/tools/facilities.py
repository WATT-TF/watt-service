"""`list_facilities` — 설비 목록·본부·설치유형·용량·데이터 기간. 실행 함수는 도구 구현 task에서 붙인다."""

from __future__ import annotations

from .. import metrics as m
from ..declaration import Tool, ToolSpec, enum, frozen

SPEC = ToolSpec(
    name="list_facilities",
    description=(
        "설비의 ID·원본명·발전본부·설치유형(추정)·용량(기간별)·데이터 시작일·종료일을 조회한다. "
        "짧은 이력 설비 여부는 데이터 시작일로 판단한다."
    ),
    properties=frozen({"headquarters": enum(m.HEADQUARTERS, "발전본부로 묶어 조회. 생략하면 전체")}),
)
TOOL = Tool(SPEC)
