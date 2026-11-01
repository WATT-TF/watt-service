"""replay 스키마 읽기·쓰기(psycopg 연결을 받는다). 트랜잭션 경계는 호출하는 쪽(`runner`)이 정한다.

psycopg 는 여기서 import 하지 않는다(연결은 cli 가 만든다). JSON 값은 문자열로 넘기고 `::jsonb`로 바꾼다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from ..evidence import low_efficiency as le
from .alerts import TYPES, Change, LastRow, Span, State
from .schema import LOCK_KEY
from .source import Facility, Provided
from .tables import TABLES


class ReplayStateError(RuntimeError):
    """진행할 수 없는 상태(초기화 전, 뒤로 가기, 범위 밖, 파일 해시 다름). 아무것도 바꾸지 않는다."""


class ReplayLockBusy(RuntimeError):
    """다른 진행·초기화가 실행 중(잠금 87001402)."""


@dataclass(frozen=True)
class Clock:
    generation: int
    as_of_date: date
    public_until: date
    last_run_id: int


def try_lock(conn) -> None:
    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        raise ReplayLockBusy(f"다른 리플레이 실행이 잠금 {LOCK_KEY}을 잡고 있다")


def unlock(conn) -> None:
    conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


def read_clock(conn) -> Clock | None:
    row = conn.execute("SELECT generation, as_of_date, public_until, last_run_id FROM replay.clock").fetchone()
    return Clock(*row) if row else None


def generation_sha256(conn, generation: int) -> dict[str, str]:
    row = conn.execute("SELECT source_sha256 FROM replay.generations WHERE generation = %s", (generation,)).fetchone()
    return row[0]


def close_interrupted(conn) -> int:
    """잠금을 잡은 뒤 남아 있는 running 실행 = 중간에 끊긴 실행. failed 로 바꾼다."""
    cur = conn.execute(
        "UPDATE replay.runs SET status = 'failed', finished_at = now(), "
        "error = coalesce(error, '중간에 끊김(다음 실행이 발견)') WHERE status = 'running'"
    )
    return cur.rowcount


def new_generation(conn, provided: Provided, start_as_of: date) -> int:
    (generation,) = conn.execute(
        "INSERT INTO replay.generations (generation, start_as_of, data_first_day, data_last_day, source_sha256) "
        "SELECT coalesce(max(generation), 0) + 1, %s, %s, %s, %s::jsonb FROM replay.generations RETURNING generation",
        (start_as_of, provided.first_day, provided.last_day, json.dumps(provided.sha256, sort_keys=True)),
    ).fetchone()
    return generation


def start_run(conn, generation: int, kind: str, from_as_of: date, target: date) -> int:
    (run_id,) = conn.execute(
        "INSERT INTO replay.runs (generation, kind, from_as_of, target_as_of, status) "
        "VALUES (%s, %s, %s, %s, 'running') RETURNING run_id",
        (generation, kind, from_as_of, target),
    ).fetchone()
    return run_id


def finish_run(conn, run_id: int, status: str, error: str | None = None) -> None:
    conn.execute(
        "UPDATE replay.runs SET status = %s, error = %s, finished_at = now() WHERE run_id = %s",
        (status, error, run_id),
    )


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _efficiency(conn, generation: int, last_day: date) -> dict[str, dict[date, object]]:
    """공개한 01·02로 설비별 직전 60일 효율 값을 다시 만든다(하루씩 진행할 때와 같은 `remember`)."""
    cols = ", ".join(f"w.{_q(c)}" for c in le.WEATHER_COLUMNS)
    history: dict[str, dict] = {}
    for fid, day, kwh, cap, *weather in conn.execute(
        f'SELECT g."설비ID", g."일자", g."발전량_kWh", g."설비용량_kW", {cols} FROM replay.generation_daily g '
        'LEFT JOIN replay.weather_daily w ON w.generation = g.generation AND w."일자" = g."일자" '
        'WHERE g.generation = %s AND g."일자" > %s ORDER BY g."일자", g."설비ID"',
        (generation, last_day - timedelta(days=le.WINDOW_DAYS)),
    ):
        w = (
            None
            if all(v is None for v in weather)
            else le.weather_from_row(dict(zip(le.WEATHER_COLUMNS, weather, strict=True)))
        )
        le.remember(history.setdefault(fid, {}), day, le.GenDay(kwh, cap), w)
    return history


def load_state(conn, generation: int) -> State:
    (last_day,) = conn.execute(
        'SELECT max("일자") FROM replay.published_days WHERE generation = %s', (generation,)
    ).fetchone()
    latest = {
        (t, fid): Span(alert_id, t, fid, start, end, days)
        for alert_id, t, fid, start, end, days in conn.execute(
            "SELECT DISTINCT ON (type, facility_id) alert_id, type, facility_id, period_start, period_end, affected_days "
            "FROM replay.alerts WHERE generation = %s ORDER BY type, facility_id, period_start DESC",
            (generation,),
        )
    }
    last_row = {
        fid: LastRow(day, capacity)
        for fid, day, capacity in conn.execute(
            'SELECT DISTINCT ON ("설비ID") "설비ID", "일자", "설비용량_kW" FROM replay.generation_daily '
            'WHERE generation = %s ORDER BY "설비ID", "일자" DESC',
            (generation,),
        )
    }
    if last_day is None:
        return State(latest, last_row)
    recent = {
        alert_id: Span(alert_id, t, fid, start, end, days)
        for alert_id, t, fid, start, end, days in conn.execute(
            "SELECT alert_id, type, facility_id, period_start, period_end, affected_days FROM replay.alerts "
            "WHERE generation = %s AND type = ANY(%s) AND period_end >= %s",
            (generation, list(le.PRIOR_TYPES), last_day - timedelta(days=le.PRIOR_ALERT_DAYS - 1)),
        )
    }
    low_eff = dict(
        conn.execute(
            "SELECT DISTINCT ON (facility_id) facility_id, detail FROM replay.alerts "
            "WHERE generation = %s AND type = %s ORDER BY facility_id, period_start DESC",
            (generation, le.TYPE_CODE),
        )
    )
    return State(latest, last_row, _efficiency(conn, generation, last_day), recent, low_eff)


def _insert(conn, table: str, columns: Sequence[str], rows: list[tuple]) -> None:
    if not rows:
        return
    cols = ", ".join('"' + c.replace('"', '""') + '"' for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    with conn.cursor() as cur:
        cur.executemany(f"INSERT INTO replay.{table} ({cols}) VALUES ({marks})", rows)


def publish(conn, generation: int, run_id: int, provided: Provided, days: Sequence[date]) -> None:
    """공개할 날을 먼저 적고(외래 키), 그 날들의 제공 행을 넣는다."""
    _insert(conn, "published_days", ("generation", "일자", "run_id"), [(generation, d, run_id) for d in days])
    for table in TABLES:
        rows = [(generation, *values, run_id) for d in days for values in provided.day_rows(table, d)]
        _insert(conn, table.name, ("generation", *table.column_names, "run_id"), rows)


def apply_alerts(conn, generation: int, run_id: int, facilities: Iterable[Facility], changes: Sequence[Change]) -> None:
    """판정 결과를 알림 표에 반영한다. 같은 알림의 여러 날은 마지막 상태 한 번으로 줄인다(초기화 묶음용)."""
    names = {f.facility_id: f.name for f in facilities}
    final: dict[str, Change] = {}
    created: set[str] = set()
    for change in changes:
        final[change.span.alert_id] = change
        if change.kind == "new":
            created.add(change.span.alert_id)
    for alert_id, c in final.items():
        s, t = c.span, TYPES[c.span.type]
        if alert_id in created:
            conn.execute(
                "INSERT INTO replay.alerts (generation, alert_id, type, type_label, level, facility_id, facility_name, "
                "period_start, period_end, affected_days, observed_fact, next_action, detail, detected_at, updated_at, "
                "detected_run_id, updated_run_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, now(), now(), %s, %s)",
                (generation, alert_id, s.type, t.label, t.level, s.facility_id, names[s.facility_id], s.start, s.end,
                 s.days, c.observed_fact, c.next_action, json.dumps(c.detail, ensure_ascii=False), run_id, run_id),
            )  # fmt: skip
        else:
            cur = conn.execute(
                "UPDATE replay.alerts SET period_end = %s, affected_days = %s, observed_fact = %s, next_action = %s, "
                "detail = %s::jsonb, updated_at = now(), updated_run_id = %s "
                "WHERE generation = %s AND alert_id = %s AND period_end < %s",
                (s.end, s.days, c.observed_fact, c.next_action, json.dumps(c.detail, ensure_ascii=False), run_id,
                 generation, alert_id, s.end),
            )  # fmt: skip
            if cur.rowcount != 1:
                raise ReplayStateError(f"늘릴 알림이 없거나 이미 늘어남: {alert_id} → {s.end}")
    _insert(
        conn,
        "alert_days",
        ("generation", "alert_id", "일자", "evidence", "run_id"),
        [(generation, c.span.alert_id, c.day, json.dumps(c.evidence, ensure_ascii=False), run_id) for c in changes],
    )


def set_clock(conn, generation: int, public_until: date, run_id: int, days_done: int) -> None:
    conn.execute(
        "INSERT INTO replay.clock (slot, generation, as_of_date, public_until, last_run_id) "
        "VALUES ('replay', %s, %s::date + 1, %s, %s) ON CONFLICT (slot) DO UPDATE SET generation = EXCLUDED.generation, "
        "as_of_date = EXCLUDED.as_of_date, public_until = EXCLUDED.public_until, last_run_id = EXCLUDED.last_run_id, "
        "updated_at = now()",
        (generation, public_until, public_until, run_id),
    )
    conn.execute("UPDATE replay.runs SET days_done = %s WHERE run_id = %s", (days_done, run_id))


def status(conn) -> dict:
    clock = read_clock(conn)
    if clock is None:
        return {"mode": "replay", "initialized": False}
    g = clock.generation
    first, last = conn.execute(
        "SELECT data_first_day, data_last_day FROM replay.generations WHERE generation = %s", (g,)
    ).fetchone()
    days, max_day = conn.execute(
        'SELECT count(*), max("일자") FROM replay.published_days WHERE generation = %s', (g,)
    ).fetchone()
    alerts = dict(conn.execute("SELECT type, count(*) FROM replay.alerts WHERE generation = %s GROUP BY type", (g,)))
    run = conn.execute(
        "SELECT run_id, kind, from_as_of, target_as_of, status, days_done, error, started_at, finished_at "
        "FROM replay.runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    keys = ("run_id", "kind", "from_as_of", "target_as_of", "status", "days_done", "error", "started_at", "finished_at")
    return {
        "mode": "replay",
        "initialized": True,
        "replay_generation": g,
        "as_of_date": clock.as_of_date.isoformat(),
        "public_until": clock.public_until.isoformat(),
        "data_first_day": first.isoformat(),
        "data_last_day": last.isoformat(),
        "published_days": days,
        "published_until": max_day.isoformat() if max_day else None,
        "alerts": {t: alerts.get(t, 0) for t in TYPES},
        "last_run": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in zip(keys, run, strict=True)},
    }
