"""결과 기반 후속 호출의 연결 검사 — DEC-20261031-01 결정 3.

1단계 순위(`get_daily_ranking`) 결과에서 넘긴 값(경계값 또는 날짜)을 후속 호출이 제대로 이어받았는지 판정한다.
비교를 코드가 해서 LLM이 맡지 않게 한다. 어떤 호출을 검사할지(결과 기반 후속 계획에서 나온 호출), 순위 호출이 여럿일 때
어느 것과 짝지을지, 실패하면 어떻게 할지(결정 4)는 흐름 제어가 정한다. 입력은 판정기와 같은 `CallRecord`다.

- 형태는 후속 호출 모양으로 정한다. 조건 인자(`condition_metric`)가 있으면 경계값형, 계산 기간이 하루면 날짜형,
  둘 다 아니면 `not_linked`.
- 경계값형: 다음이 모두 맞으면 2단계 `usage.day_counts`의 `matched`를 1단계 **순위 행 수**와 비교한다.
  - 순위 호출에 조건이 없다(있으면 경계값 하나로 같은 날짜 집합을 만들 수 없다).
  - 조건 지표 = 순위 지표, 두 호출의 실제 계산 기간이 같다.
  - 연산자 방향: top ↔ `>=`, bottom ↔ `<=`. `>`·`<`는 경계 날을 빼므로 맞지 않는다.
  - `threshold` == 마지막 순위 행 값(반올림 없이 같은 값).
  - `matched` == 순위 행 수 → `ok`, 크다 → `tie`(경계값과 같은 날이 순위 밖에 있다, 요약에 숫자 없는 문구), 작다 → `mismatch`.
  - `n`과 비교하지 않는다. 계산할 수 있는 날이 n보다 적으면 순위 행이 준다(예: 일사 제공 시작 전후 기간).
- 날짜형: 후속 호출의 실제 계산 기간(하루)이 순위 행 날짜 중 하나면 `ok`. 동률은 감지할 수 없다(순위 도구는 동률이어도
  n행만 준다, DEC 알려진 한계).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from . import metrics as m
from .common import ToolResult, ValueRow
from .judgement import CallRecord
from .tools.ranking import SPEC as RANKING

Kind = Literal["threshold", "date"]
Status = Literal["ok", "tie", "mismatch"]
# 불일치 사유
REASONS: tuple[str, ...] = (
    "not_linked",  # 조건 인자도 없고 하루 기간도 아님
    "no_rank_rows",  # 순위 결과에 행이 없음
    "rank_condition",  # 순위 호출에 조건이 있음(경계값형)
    "metric",  # 조건 지표 ≠ 순위 지표
    "period",  # 실제 계산 기간이 다름
    "operator",  # 연산자 방향이 순서와 맞지 않음
    "threshold",  # 경계값 ≠ 마지막 순위 행 값
    "no_matched",  # 후속 결과에 조건 만족 일수가 없음
    "fewer_days",  # 조건 만족 일수 < 순위 행 수
    "date",  # 하루 기간이 순위 날짜가 아님
)
OPERATOR_FOR = {"top": ">=", "bottom": "<="}
CONDITION_ARGS = ("condition_metric", "operator", "threshold")


@dataclass(frozen=True)
class LinkCheck:
    """연결 검사 결과. `reason`은 `mismatch`일 때만 있다. `matched`는 경계값형에서 읽은 2단계 조건 만족 일수."""

    kind: Kind | None
    status: Status
    rank_rows: int
    reason: str | None = None
    matched: int | None = None

    def __post_init__(self) -> None:
        if (self.status == "mismatch") != (self.reason is not None):
            raise ValueError("reason은 mismatch일 때만 있다")
        if self.reason is not None and self.reason not in REASONS:
            raise ValueError(f"알 수 없는 연결 검사 사유: {self.reason}")


def check_link(rank: CallRecord, follow: CallRecord) -> LinkCheck:
    """1단계 순위 호출 `rank`와 후속 호출 `follow`의 연결. 도구 오류 결과는 흐름 제어가 먼저 처리한다(`ValueError`)."""
    ranked, result = _result(rank), _result(follow)
    if rank.tool != RANKING.name:
        raise ValueError(f"1단계가 {RANKING.name}가 아니다: {rank.tool}")
    rows = [row for row in ranked.values if row.rank is not None]
    if follow.args.get("condition_metric") is not None:
        return _threshold(rank, ranked, rows, follow, result)
    start, end = result.usage.start, result.usage.end
    if start is None or start != end:
        return LinkCheck(None, "mismatch", len(rows), "not_linked")
    if not rows:
        return LinkCheck("date", "mismatch", 0, "no_rank_rows")
    if start not in {row.period_start for row in rows}:
        return LinkCheck("date", "mismatch", len(rows), "date")
    return LinkCheck("date", "ok", len(rows))


def _threshold(
    rank: CallRecord, ranked: ToolResult, rows: list[ValueRow], follow: CallRecord, result: ToolResult
) -> LinkCheck:
    count = len(rows)

    def fail(reason: str, matched: int | None = None) -> LinkCheck:
        return LinkCheck("threshold", "mismatch", count, reason, matched)

    if not rows:
        return fail("no_rank_rows")
    if any(rank.args.get(name) is not None for name in CONDITION_ARGS):
        return fail("rank_condition")
    if follow.args.get("condition_metric") != rank.args.get("metric"):
        return fail("metric")
    if (ranked.usage.start, ranked.usage.end) != (result.usage.start, result.usage.end):
        return fail("period")
    if follow.args.get("operator") != OPERATOR_FOR[rank.args.get("order") or m.ORDERS[0]]:
        return fail("operator")
    if not _same_value(follow.args.get("threshold"), rows[-1].value):
        return fail("threshold")
    matched = next((c.value for c in result.usage.day_counts if c.key == "matched"), None)
    if matched is None:
        return fail("no_matched")
    if matched < count:
        return fail("fewer_days", matched)
    return LinkCheck("threshold", "tie" if matched > count else "ok", count, None, matched)


def _same_value(given: object, value: float | None) -> bool:
    if value is None or isinstance(given, bool) or not isinstance(given, int | float):
        return False
    return float(given) == value


def _result(record: CallRecord) -> ToolResult:
    if not isinstance(record.result, ToolResult):
        raise ValueError(f"도구 오류 결과는 연결 검사 대상이 아니다: {record.tool}")
    return record.result
