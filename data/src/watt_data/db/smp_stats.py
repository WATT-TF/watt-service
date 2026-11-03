"""SMP 현황 계산 — 일별 값 목록으로 기간 요약·월별·상하위·전년 비교를 만든다(순수 함수, DB를 모른다).

- 입력은 `smp_kind`로 고른 열의 일별 값이다. 값이 빈 날은 이미 빠져 있고 0으로 채우지 않는다.
- 기간 평균은 날짜 단순평균(`get_smp`와 같은 관례). 최고·최저는 동률이면 가장 이른 날이고 `tie`로 알린다.
- 월별 최고·최저도 같은 일별 값에서 고른다(03 `SMP_최대`·`SMP_최소` 열이 아니다).
- 월별 전월 대비는 두 달이 모두 조회 기간 안에 한 달 전체로 들어올 때만 낸다(며칠짜리 달과 비교하지 않는다).
- 값은 반올림하지 않는다(표시 반올림은 화면).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

TOP_N = 5


@dataclass(frozen=True)
class Day:
    day: date
    value: Decimal


def span_days(start: date, end: date) -> int:
    """기간 양끝을 포함한 일수."""
    return (end - start).days + 1


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values)


def _pct(current: Decimal, base: Decimal) -> float | None:
    return None if base == 0 else float((current - base) / base * 100)


def _extreme(days: Sequence[Day], pick) -> dict:
    target = pick(d.value for d in days)
    hits = [d.day for d in days if d.value == target]  # 날짜 순 입력이라 첫 번째가 가장 이른 날
    return {"value": float(target), "date": hits[0].isoformat(), "tie": len(hits) > 1}


def summary(days: Sequence[Day], start: date, end: date) -> dict | None:
    """기간 평균·최고일·최저일. 값이 하나도 없으면 None."""
    if not days:
        return None
    return {
        "mean": float(_mean([d.value for d in days])),
        "high": _extreme(days, max),
        "low": _extreme(days, min),
        "observed_days": len(days),
        "missing_days": span_days(start, end) - len(days),
    }


def daily(days: Sequence[Day]) -> list[dict]:
    return [{"date": d.day.isoformat(), "value": float(d.value)} for d in days]


def ranked(days: Sequence[Day], *, high: bool) -> list[dict]:
    """상위(high) 또는 하위 TOP_N일. 같은 값이면 이른 날이 앞이다."""
    key = (lambda d: (-d.value, d.day)) if high else (lambda d: (d.value, d.day))
    picked = sorted(days, key=key)[:TOP_N]
    return [{"rank": n, "date": d.day.isoformat(), "value": float(d.value)} for n, d in enumerate(picked, 1)]


def _previous_month(month: str) -> str:
    year, mon = int(month[:4]), int(month[5:])
    return f"{year - 1}-12" if mon == 1 else f"{year}-{mon - 1:02d}"


def _whole(month: str, start: date, end: date) -> bool:
    """그 달 1일~말일이 조회 기간 안에 다 들어오는가."""
    first = date(int(month[:4]), int(month[5:]), 1)
    nxt = date(first.year + 1, 1, 1) if first.month == 12 else date(first.year, first.month + 1, 1)
    return start <= first and nxt - timedelta(days=1) <= end


def monthly(days: Sequence[Day], start: date, end: date) -> list[dict]:
    """조회 기간(start~end)에 걸친 달마다 평균·최고·최저. 기간 양끝 달은 기간 안의 날만 센다(`observed_days`).

    `change_pct`는 그 달과 바로 앞 달이 모두 조회 기간 안에 한 달 전체로 들어올 때만 앞 달 평균 대비 증감률(%)이다.
    """
    groups: dict[str, list[Decimal]] = {}
    for d in days:
        groups.setdefault(d.day.strftime("%Y-%m"), []).append(d.value)
    means = {month: _mean(values) for month, values in groups.items()}
    rows = []
    for month, values in groups.items():
        before = _previous_month(month)
        prev = means.get(before) if _whole(month, start, end) and _whole(before, start, end) else None
        rows.append(
            {
                "month": month,
                "mean": float(means[month]),
                "max": float(max(values)),
                "min": float(min(values)),
                "observed_days": len(values),
                "change_pct": None if prev is None else _pct(means[month], prev),
            }
        )
    return rows


def year_over_year(current: Sequence[Day], previous: Sequence[Day], start: date, end: date) -> dict:
    """전년 같은 기간(start~end) 평균과 비교. 전년 기간에 빈 날이 있으면 비교하지 않는다(`prev_incomplete`)."""
    base = {"start": start.isoformat(), "end": end.isoformat(), "observed_days": len(previous)}
    reason = (
        "no_prev"
        if not previous
        else "no_current"
        if not current
        else "prev_incomplete"
        if len(previous) < span_days(start, end)
        else None
    )
    if reason:
        return {"status": "no_data", "reason": reason, **base, "mean": None, "change_pct": None}
    prev_mean = _mean([d.value for d in previous])
    return {
        "status": "ok",
        "reason": None,
        **base,
        "mean": float(prev_mean),
        "change_pct": _pct(_mean([d.value for d in current]), prev_mean),
    }


def hourly(hours: Sequence[int], means: Sequence[Decimal], counts: Sequence[int]) -> list[dict]:
    """정산시간(1~24, 구간이 끝나는 시각)별 평균과 그 평균에 쓴 날 수."""
    return [{"hour": h, "mean": float(v), "days": n} for h, v, n in zip(hours, means, counts, strict=True)]
