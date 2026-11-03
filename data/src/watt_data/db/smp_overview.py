"""SMP 현황 읽기 — 기간 요약·전년 비교·일별·월별·상하위 5일·정산시간별 평균·추정 정산액. be `GET /api/smp/overview`가
이 결과를 그대로 준다.

계약: `docs/guides/운영보고서_BE전달/contract/smp_overview_fake.json`. 계산(순수 함수)은 `smp_stats.py`.
- 모드는 홈 요약(`home_summary.py`)과 같다. 리플레이(기본) = `replay.v_*`(현재 세대·공개 상한 이하 뷰),
  비상 경로(off) = `provided.*` 중 be가 `get_active_load()`로 받은 `load_id` 적재본(공개 상한 = 데이터 끝).
- 기간 기본값(fe 기간 선택기의 "최근 완료월"과 같은 규칙):
  - 둘 다 생략 = 최근 완료월(공개 상한이 그달 말일이면 그달, 아니면 전달). 그 달이 자료 시작일 전에 끝나 끝난 달이
    없으면 공개 상한이 든 달 1일 ~ 공개 상한.
  - 끝만 주면 시작 = 그 달 1일, 시작만 주면 끝 = 공개 상한.
  `SmpOverviewRequestError`(422): 시작·끝이 공개 상한 뒤이거나 시작이 제공 데이터 시작(2023-11-01, `SUPPORTED_START`)
  전이면 `out_of_range`(be 질문 API와 같은 규칙), 시작이 끝보다 늦으면 `bad_period`, 공개된 적 없는 설비면 `unknown_facility`.
- 전년 같은 기간은 1년 전 같은 날부터. 끝날이 그달 말일이면 전년 그달 말일까지(윤년 2/29 포함).
- 기준일·일별·시간별·정산을 **SQL 문 하나**로 읽어 리플레이가 도중에 진행돼도 섞이지 않는다.
- `smp_kind`(영문 키, 화면 명세의 SMP 종류) → 03 열. 요약·일별·월별·상하위·전년 비교는 고른 열을 쓰고,
  정산시간별 평균은 시간별 `SMP` 열이라 종류와 관계없다.
- 추정 정산액은 `smp_kind`와 관계없이 01 `발전량_kWh` × 03 `SMP_주간평균_07to18`(같은 일자)의 합이다.
  04 `추정정산액_원`은 행마다 정수로 반올림한 값이라 쓰지 않는다(get_settlement와 같은 이유).
  SMP가 없는 날은 빼고 그 일수를 세며, 발전량이 빈 행은 0으로 치지 않고 따로 센다. 설비를 생략하면 전체 설비.
채점 경로 도구(`get_smp`·`get_settlement`)는 쓰지도 바꾸지도 않는다(도구 선언 해시 유지).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from . import smp_stats as st
from .report_alerts import ReplayNotInitializedError

CALC_VERSION = "smp-v1"
UNIT = "원/kWh"
KINDS = {  # smp_kind → 03 열
    "weekday_avg": "SMP_주간평균_07to18",
    "kpx_weighted": "SMP_일가중평균_KPX",
    "simple_avg": "SMP_단순평균",
    "max": "SMP_최대",
    "min": "SMP_최소",
}
SETTLEMENT_COLUMN = "SMP_주간평균_07to18"
SETTLEMENT_BASIS = {
    "smp_column": SETTLEMENT_COLUMN,
    "label": "추정 정산액 · 일별 발전량 × 주간평균 SMP(07~18시)의 합",
}
_BASE = {
    "replay": (
        "SELECT c.replay_generation AS generation, NULL::text AS load_id, c.as_of_date, c.public_until\n"
        "  FROM replay.v_clock c"
    ),
    "normal": (
        "SELECT NULL::integer AS generation, %(load_id)s::text AS load_id, %(cap)s::date + 1 AS as_of_date,\n"
        "       %(cap)s::date AS public_until"
    ),
}
_TABLES = {
    "replay": ("replay.v_smp_daily", "replay.v_smp_hourly", "replay.v_generation_daily"),
    "normal": ("provided.smp_daily", "provided.smp_hourly", "provided.generation_daily"),
}
# 전년 같은 기간. 끝날이 그달 말일이면 전년 그달 말일까지(2025-02-28 → 2024-02-29, 윤년 2/29를 빠뜨리지 않는다)
_PREV = (
    "(b.start_day - interval '1 year')::date",
    "CASE WHEN b.end_day + 1 = date_trunc('month', b.end_day + 1)::date"
    " THEN (date_trunc('month', b.end_day - interval '1 year') + interval '1 month')::date - 1"
    " ELSE (b.end_day - interval '1 year')::date END",
)


class SmpOverviewRequestError(ValueError):
    """요청 오류(422): out_of_range(공개 상한 뒤) · bad_period(시작 > 끝) · unknown_facility."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def sql(mode: str, column: str) -> str:
    daily, hourly, generation = _TABLES[mode]

    def own(alias: str, base: str = "b") -> str:  # 비상 경로는 적재본 하나만, 둘 다 공개 상한 이하만
        load = f"{alias}.load_id = {base}.load_id AND " if mode == "normal" else ""
        return f'{load}{alias}."일자" <= {base}.public_until'

    def within(alias: str, lo: str = "b.start_day", hi: str = "b.end_day") -> str:
        return f'{own(alias)} AND {alias}."일자" BETWEEN {lo} AND {hi}'

    def series(what: str, lo: str = "b.start_day", hi: str = "b.end_day") -> str:
        return (
            f'ARRAY(SELECT {what} FROM {daily} s WHERE {within("s", lo, hi)} AND s."{column}" IS NOT NULL '
            'ORDER BY s."일자")'
        )

    def by_hour(what: str) -> str:
        return (
            f'ARRAY(SELECT {what} FROM {hourly} h WHERE {within("h")} AND h."SMP" IS NOT NULL '
            'GROUP BY h."정산시간" ORDER BY h."정산시간")'
        )

    day, value = 's."일자"', f's."{column}"'
    hour, mean = 'h."정산시간"', 'avg(h."SMP")'
    picked = '(%(facilities)s::text[] IS NULL OR g."설비ID" = ANY(%(facilities)s::text[]))'
    gen = f"{generation} g WHERE {within('g')} AND {picked}"
    priced = (
        f'{generation} g JOIN {daily} p ON {own("p")} AND p."일자" = g."일자" AND p."{SETTLEMENT_COLUMN}" IS NOT NULL\n'
        f'   WHERE {within("g")} AND {picked} AND g."발전량_kWh" IS NOT NULL'
    )
    no_price = f'NOT EXISTS (SELECT 1 FROM {daily} p WHERE {own("p")} AND p."일자" = g."일자" AND p."{SETTLEMENT_COLUMN}" IS NOT NULL)'
    return (
        f"WITH c AS ({_BASE[mode]}),\n"
        # 최근 완료월의 끝(full_end)과 자료 시작일(first_day). 기본값 규칙은 모듈 설명
        "d AS (SELECT c.*, CASE WHEN c.public_until + 1 = date_trunc('month', c.public_until + 1)::date\n"
        "                       THEN c.public_until ELSE date_trunc('month', c.public_until)::date - 1 END AS full_end,\n"
        f'             (SELECT min(s."일자") FROM {daily} s WHERE {own("s", "c")}) AS first_day FROM c),\n'
        "e AS (SELECT d.*, CASE WHEN %(end)s::date IS NOT NULL THEN %(end)s::date\n"
        "                       WHEN %(start)s::date IS NOT NULL OR d.full_end < d.first_day THEN d.public_until\n"
        "                       ELSE d.full_end END AS end_day FROM d),\n"
        "b AS (SELECT e.*, COALESCE(%(start)s::date, date_trunc('month', e.end_day)::date) AS start_day FROM e)\n"
        f"SELECT b.generation, b.load_id, b.as_of_date, b.public_until, b.start_day, b.end_day, {_PREV[0]}, {_PREV[1]},\n"
        f"       {series(day)}, {series(value)}, {series(day, *_PREV)}, {series(value, *_PREV)},\n"
        f"       {by_hour(hour)}, {by_hour(mean)}, {by_hour('count(*)')},\n"
        f'       (SELECT sum(g."발전량_kWh" * p."{SETTLEMENT_COLUMN}") FROM {priced}),\n'
        f'       (SELECT count(DISTINCT g."일자") FROM {priced}),\n'
        f'       (SELECT count(DISTINCT g."일자") FROM {gen} AND g."발전량_kWh" IS NOT NULL AND {no_price}),\n'
        f'       (SELECT count(*) FROM {gen} AND g."발전량_kWh" IS NULL),\n'
        f'       ARRAY(SELECT DISTINCT g."설비ID" FROM {generation} g WHERE {own("g")} AND {picked} ORDER BY 1)\n'
        "  FROM b"
    )


def _days(dates: Sequence[date], values: Sequence) -> list[st.Day]:
    return [st.Day(d, v) for d, v in zip(dates, values, strict=True)]


def _settlement(row: tuple, facilities: list[str] | None) -> dict:
    total, priced_days, smp_missing, blank_rows = row[15], row[16], row[17], row[18]
    return {
        "status": "ok" if total is not None else "no_data",
        "total_won": None if total is None else float(total),
        "facility_ids": facilities,  # None = 전체 설비
        "observed_days": priced_days,
        "smp_missing_days": smp_missing,
        "blank_generation_rows": blank_rows,
        "settlement_basis": SETTLEMENT_BASIS,
    }


def _check(row: tuple, facilities: list[str] | None, floor: date) -> None:
    """범위 밖(공개 상한 뒤·자료 시작 전)을 먼저 거르고, 그다음 시작 > 끝. be 질문 API(_check_period)와 같은 규칙."""
    public_until, start_day, end_day = row[3], row[4], row[5]
    late = max(start_day, end_day)
    if late > public_until:
        raise SmpOverviewRequestError(
            "out_of_range", f"공개 상한 {public_until.isoformat()} 뒤 날짜: {late.isoformat()}"
        )
    if start_day < floor:
        raise SmpOverviewRequestError(
            "out_of_range", f"제공 데이터 시작 {floor.isoformat()} 전 날짜: {start_day.isoformat()}"
        )
    if start_day > end_day:
        raise SmpOverviewRequestError("bad_period", f"시작 {start_day.isoformat()}이 끝 {end_day.isoformat()}보다 늦음")
    unknown = sorted(set(facilities or ()) - set(row[19]))
    if unknown:
        raise SmpOverviewRequestError("unknown_facility", f"공개 자료에 없는 설비: {', '.join(unknown)}")


def get_smp_overview(
    conn,
    *,
    mode: str = "replay",
    smp_kind: str = "weekday_avg",
    start: date | str | None = None,
    end: date | str | None = None,
    facility_ids: Sequence[str] | None = None,
    load_id: str | None = None,
) -> dict:
    """SMP 현황(계약 모양). `mode`: replay | normal(비상 경로 off). normal이면 `load_id`(활성 적재본)가 필요하다.

    오류: ReplayNotInitializedError(503) / SmpOverviewRequestError(422) / ValueError(400, 잘못된 인자).
    """
    if mode not in _BASE:
        raise ValueError(f"mode는 replay|normal: {mode!r}")
    if mode == "normal" and not load_id:
        raise ValueError("비상 경로는 load_id(get_active_load 결과)가 필요하다")
    if smp_kind not in KINDS:
        raise ValueError(f"smp_kind는 {'|'.join(KINDS)}: {smp_kind!r}")
    # 공개 상한은 채점 경로와 같은 상수. watt_data.query는 무거워 함수 안에서 불러온다(home_summary와 같은 이유)
    from watt_data.query.selection import SUPPORTED_END, SUPPORTED_START

    start = date.fromisoformat(start) if isinstance(start, str) else start
    end = date.fromisoformat(end) if isinstance(end, str) else end
    facilities = sorted(set(facility_ids)) if facility_ids else None
    params = {"start": start, "end": end, "facilities": facilities, "load_id": load_id, "cap": SUPPORTED_END}
    column = KINDS[smp_kind]
    with conn.cursor() as cur:
        cur.execute(sql(mode, column), params)
        row = cur.fetchone()
    if row is None:
        raise ReplayNotInitializedError("리플레이가 초기화되지 않음(replay.v_clock 없음)")
    _check(row, facilities, SUPPORTED_START)
    generation, load, as_of_date, public_until, start_day, end_day, prev_start, prev_end = row[:8]
    current, previous = _days(row[8], row[9]), _days(row[10], row[11])
    return {
        "data_basis": {
            "mode": mode,
            "as_of_date": as_of_date.isoformat(),
            "public_until": public_until.isoformat(),
            "replay_generation": generation,
        },
        "calc_version": CALC_VERSION,
        "request": {
            "smp_kind": smp_kind,
            "column": column,
            "start": start_day.isoformat(),
            "end": end_day.isoformat(),
            "facility_ids": facilities,
        },
        "status": "ok" if current else "no_data",
        "reason": None if current else "no_row",
        "unit": UNIT,
        "summary": st.summary(current, start_day, end_day),
        "yoy": st.year_over_year(current, previous, prev_start, prev_end),
        "daily": st.daily(current),
        "prev_daily": st.daily(previous),
        "monthly": st.monthly(current, start_day, end_day),
        "top5": st.ranked(current, high=True),
        "bottom5": st.ranked(current, high=False),
        "hourly": st.hourly(row[12], row[13], row[14]),
        "settlement": _settlement(row, facilities),
        "source": {
            "mode": mode,
            "replay_generation": generation,
            "load_id": load,
            "public_until": public_until.isoformat(),
            "cap_applied": True,
        },
    }
