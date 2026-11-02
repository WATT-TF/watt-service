"""홈 요약 읽기(P3-D06) — 전일 SMP·기상 카드. be `GET /api/dashboard/summary`가 이 결과를 그대로 준다.

계약: `docs/guides/운영보고서_BE전달/contract/dashboard_summary_fake.json`(README 9-1절)의 data_basis·requested_date·smp·weather.
- 리플레이(기본): `replay.v_clock` + `v_smp_daily`·`v_smp_hourly`·`v_weather_daily`(현재 세대·공개 상한 이하 뷰).
- 비상 경로(off): `provided.*` 중 be가 `get_active_load()`로 받은 `load_id` 적재본. 공개 상한은 데이터 끝(README 4행).
- 날짜를 생략하면 공개 상한(= 자료 기준일의 전일). 공개 상한 뒤 날짜는 `DashboardRequestError("out_of_range")`(422).
- 기준일·SMP·기상을 **SQL 문 하나**로 읽어 리플레이가 도중에 진행돼도 섞이지 않는다.
- 자료 없음은 오류가 아니라 `status="no_data"` + `reason`. 한 카드가 no_data여도 다른 카드는 그대로 준다.
- SMP 시간은 정산시간 1~24(구간이 끝나는 시각, README 37행) 그대로 준다. 주간평균 = `SMP_주간평균_07to18`(06:00~18:00).
- 전날 대비·최고·최저는 여기서 계산하고 화면은 표시만 한다. 값은 반올림하지 않는다(표시 반올림은 화면).
- 기상값을 0으로 채우거나 다른 값으로 대신하지 않는다(README 35·36행). 일사가 없는 날은 관측 전/결측 사유를 준다.
- 예외 하나: 2026년 날짜에 02 행이 없으면 기상청 API 보완값(`weather_supplement`, DEC-20261103-01)을 보이고
  `supplement`에 출처를 적는다. 제공 02 행이 있는 날은 `supplement=null`. 보완값은 이 카드에만 쓴다.
채점 경로 도구(`get_smp`·`get_weather`)는 쓰지도 바꾸지도 않는다(도구 선언 해시 유지).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from .report_alerts import ReplayNotInitializedError
from .weather_supplement import supplement_for, supplement_info

CALC_VERSION = "dash-v2"  # v2: 2026년 기상 API 보완(weather.supplement)
STATION = "보령"  # 기상청 ASOS 지점 235(보령), README 원천 표
WEATHER_FIELDS = (  # 응답 키 ← 02 열(FE DataGlance와 같은 키)
    ("avg_temp_c", "평균기온_C"),
    ("max_temp_c", "최고기온_C"),
    ("min_temp_c", "최저기온_C"),
    ("rain_mm", "강수량_mm"),
    ("sunshine_hr", "일조합_hr"),
    ("irradiance_mj", "일사합_MJm2"),
)
_BASE = {
    "replay": (
        "SELECT c.replay_generation AS generation, NULL::text AS load_id, c.as_of_date, c.public_until,\n"
        "       COALESCE(%(day)s::date, c.public_until) AS day\n"
        "  FROM replay.v_clock c"
    ),
    "normal": (
        "SELECT NULL::integer AS generation, %(load_id)s::text AS load_id, %(cap)s::date + 1 AS as_of_date,\n"
        "       %(cap)s::date AS public_until, COALESCE(%(day)s::date, %(cap)s::date) AS day"
    ),
}
_TABLES = {
    "replay": ("replay.v_smp_daily", "replay.v_smp_hourly", "replay.v_weather_daily"),
    "normal": ("provided.smp_daily", "provided.smp_hourly", "provided.weather_daily"),
}
_COLUMNS = ("SMP지역", "SMP_주간평균_07to18", "SMP_일가중평균_KPX")


def sql(mode: str) -> str:
    daily, hourly, weather = _TABLES[mode]

    def own(alias: str) -> str:  # 비상 경로는 적재본 하나만, 둘 다 공개 상한 이하만
        load = f"{alias}.load_id = b.load_id AND " if mode == "normal" else ""
        return f'{load}{alias}."일자" <= b.public_until'

    weather_cols = ", ".join(f'w."{col}"' for _, col in WEATHER_FIELDS)
    smp_cols = ", ".join(f's."{col}"' for col in _COLUMNS)
    return (
        f"WITH b AS ({_BASE[mode]})\n"
        "SELECT b.generation, b.load_id, b.as_of_date, b.public_until, b.day,\n"
        f'       {smp_cols}, p."SMP_주간평균_07to18",\n'
        f'       ARRAY(SELECT h."정산시간" FROM {hourly} h WHERE {own("h")} AND h."일자" = b.day\n'
        '             AND h."SMP" IS NOT NULL ORDER BY h."정산시간"),\n'
        f'       ARRAY(SELECT h."SMP" FROM {hourly} h WHERE {own("h")} AND h."일자" = b.day\n'
        '             AND h."SMP" IS NOT NULL ORDER BY h."정산시간"),\n'
        f'       w."일자", w."ASOS지점", {weather_cols}, w."일사관측시간수",\n'
        f'       (SELECT max(x."일자") FROM {weather} x WHERE {own("x")})\n'
        "  FROM b\n"
        f'  LEFT JOIN {daily} s ON {own("s")} AND s."일자" = b.day\n'
        f'  LEFT JOIN {daily} p ON {own("p")} AND p."일자" = b.day - 1\n'
        f'  LEFT JOIN {weather} w ON {own("w")} AND w."일자" = b.day'
    )


class DashboardRequestError(ValueError):
    """요청 날짜가 공개 상한 뒤(422 `out_of_range`)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def _f(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _extreme(hours: list[int], values: list[Decimal], pick) -> dict | None:
    if not values:
        return None
    target = pick(values)
    return {"value": float(target), "hours": [h for h, v in zip(hours, values, strict=True) if v == target]}


def _smp(row: tuple, day: date, source: dict) -> dict:
    region, weekday_avg, kpx, prev_avg, hours, values = row[5], row[6], row[7], row[8], list(row[9]), list(row[10])
    if weekday_avg is None:
        return {"status": "no_data", "date": day.isoformat(), "reason": "no_row", "source": source}
    prev_day = day - timedelta(days=1)
    return {
        "status": "ok",
        "date": day.isoformat(),
        "region": region,
        "unit": "원/kWh",
        "weekday_avg": {"value": float(weekday_avg), "column": "SMP_주간평균_07to18"},
        "kpx_weighted": {"value": _f(kpx), "column": "SMP_일가중평균_KPX"},
        "prev": (
            None
            if prev_avg is None
            else {"date": prev_day.isoformat(), "weekday_avg": float(prev_avg), "diff": float(weekday_avg - prev_avg)}
        ),
        "max": _extreme(hours, values, max),
        "min": _extreme(hours, values, min),
        "hourly": [{"hour": h, "value": float(v)} for h, v in zip(hours, values, strict=True)],
        "source": source,
    }


def _field_reason(key: str, value: Decimal | None, hours: int | None, day: date) -> str | None:
    from watt_data.query.caveats import IRRADIANCE_MISSING_UNTIL  # 이유는 get_dashboard_summary 주석

    if value is not None:
        return None
    if key == "irradiance_mj" and not hours and day <= IRRADIANCE_MISSING_UNTIL:
        return "before_observation"
    return "missing"


def _weather(row: tuple, day: date, source: dict) -> dict:
    observed, station_code = row[11], row[12]
    values = row[13 : 13 + len(WEATHER_FIELDS)]
    irradiance_hours, last = row[13 + len(WEATHER_FIELDS)], row[14 + len(WEATHER_FIELDS)]
    card = {
        "date": day.isoformat(),
        "station": f"{STATION}({station_code or 235})",
        "last_available": last.isoformat() if last else None,
        "source": source,
    }
    if observed is None:
        from watt_data.query.caveats import WEATHER_MISSING_FROM  # 이유는 get_dashboard_summary 주석

        sup = supplement_for(day) if day >= WEATHER_MISSING_FROM else None
        if sup is not None:
            return {
                "status": "ok",
                **card,
                "reason": None,
                "fields": _fields([sup.values[col] for _, col in WEATHER_FIELDS], sup.irradiance_hours, day),
                "supplement": supplement_info(sup),
            }
        reason = "NO_WEATHER_2026" if day >= WEATHER_MISSING_FROM else "no_row"
        return {"status": "no_data", **card, "reason": reason, "fields": None, "supplement": None}
    return {
        "status": "ok",
        **card,
        "reason": None,
        "fields": _fields(values, irradiance_hours, day),
        "supplement": None,
    }


def _fields(values, irradiance_hours: int | None, day: date) -> dict:
    return {
        key: {"value": _f(value), "reason": _field_reason(key, value, irradiance_hours, day)}
        for (key, _), value in zip(WEATHER_FIELDS, values, strict=True)
    }


def get_dashboard_summary(
    conn, *, mode: str = "replay", day: date | str | None = None, load_id: str | None = None
) -> dict:
    """홈 요약(계약 모양). `mode`: replay | normal(비상 경로 off). normal이면 `load_id`(활성 적재본)가 필요하다.

    오류: ReplayNotInitializedError(503) / DashboardRequestError(422) / ValueError(400, 잘못된 인자).
    비상 경로의 적재 상태 확인(`require_load`)은 be가 `get_active_load()`와 함께 먼저 한다(알림 조회와 같은 방식).
    """
    if mode not in _BASE:
        raise ValueError(f"mode는 replay|normal: {mode!r}")
    if mode == "normal" and not load_id:
        raise ValueError("비상 경로는 load_id(get_active_load 결과)가 필요하다")
    # 날짜 경계는 채점 경로와 같은 상수(README 4·35·36·48행)를 쓴다. watt_data.query는 watt_contracts·jsonschema까지
    # 불러오므로 함수 안에서 불러온다(repository import는 data/src만으로 되게, pg16_check.sh 9단계)
    from watt_data.query.selection import SUPPORTED_END

    requested = date.fromisoformat(day) if isinstance(day, str) else day
    params = {"day": requested, "load_id": load_id, "cap": SUPPORTED_END}
    with conn.cursor() as cur:
        cur.execute(sql(mode), params)
        row = cur.fetchone()
    if row is None:
        raise ReplayNotInitializedError("리플레이가 초기화되지 않음(replay.v_clock 없음)")
    generation, load, as_of_date, public_until, target = row[:5]
    if target > public_until:
        raise DashboardRequestError(
            "out_of_range", f"공개 상한 {public_until.isoformat()} 뒤 날짜: {target.isoformat()}"
        )
    source = {
        "mode": mode,
        "replay_generation": generation,
        "load_id": load,
        "public_until": public_until.isoformat(),
        "cap_applied": True,
    }
    return {
        "data_basis": {
            "mode": mode,
            "as_of_date": as_of_date.isoformat(),
            "public_until": public_until.isoformat(),
            "replay_generation": generation,
        },
        "requested_date": target.isoformat(),
        "calc_version": CALC_VERSION,
        "smp": _smp(row, target, source),
        "weather": _weather(row, target, source),
    }
