"""계산 기간 안 등록 용량 변경 감지 — DEC-20261031-01 결정 7.

01 `설비용량_kW`는 날짜별 등록 용량이다. README_데이터사전은 "2026-04-01부터 5개 설비의 등록 용량이 소폭 바뀌었다"고만
적고 사유를 적지 않는다. 그래서 이 함수는 값이 바뀌었는지만 보고 원인(증설·재등록)은 판단하지 않는다.
기여 분석이 몫을 낸 답에서 요약에 주의 문장을 넣을지 정하는 재료다(문장은 요약 템플릿 담당, 숫자·설비 ID 없음).

- 참: 계산에 넣은 설비(`members.included`) 중 하나라도 실제 계산 기간(`usage.start~end`) 안 01 행의 용량 값이 둘 이상이다.
  - 기준값이 없다. 아주 작은 변경(예: 938 → 937.95 kW)도 바뀐 것이다.
  - 빈 용량 값과 행이 없는 날은 세지 않는다(결측은 caveat가 알린다).
- 거짓:
  - 기간 도중 데이터가 시작된 설비(합류). 첫날부터 용량이 같으면 변경이 아니다. 설비 구성 변화는 `compare.derivable`이 본다.
  - 설비를 받지 않는 도구(기상·SMP, `members` 없음)와 계산 기간이 없는 결과.
"""

from __future__ import annotations

from collections import defaultdict

from .common import ToolResult
from .csv_io import number
from .facility_days import select_rows
from .frames import COL_CAPACITY, COL_FACILITY_ID, Frames
from .selection import Period


def capacity_changed(result: ToolResult, frames: Frames) -> bool:
    """호출 하나의 계산 기간 안에서 넣은 설비의 등록 용량이 바뀌었는가."""
    usage = result.usage
    if result.members is None or usage.start is None or usage.end is None:
        return False
    window = Period(usage.start, usage.end)
    picked = select_rows(frames.generation, result.members.included, window, frames.facility_periods)
    seen: dict[str, set[float]] = defaultdict(set)
    for row in picked.rows:
        if (capacity := number(row, COL_CAPACITY)) is not None:
            seen[row[COL_FACILITY_ID]].add(capacity)
    return any(len(values) > 1 for values in seen.values())
