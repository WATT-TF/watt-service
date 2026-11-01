"""리플레이 진행·초기화 순서(트랜잭션 경계). 연결은 autocommit 이어야 한다(각 블록을 `conn.transaction()`으로 묶는다).

- 잠금 87001402 를 세션 동안 잡는다(`pg_try_advisory_lock`, 기다리지 않음). 진행·초기화가 겹치지 않는다.
- advance: 공개 상한 다음 날부터 목표 기준일 전날까지 하루씩. 하루 = 자료·알림·clock 을 한 트랜잭션으로.
  중간에 실패하면 그날만 롤백되고, 다시 실행하면 마지막으로 끝난 날 다음부터 이어 간다.
  목표가 지금 기준일과 같으면 아무것도 하지 않는다(같은 목표 재실행 = 중복 0).
- reset: 새 세대를 만들고 시작 기준일 전날까지 한 트랜잭션으로 채운다. 실패하면 이전 세대가 그대로 보인다.
- 같은 세대 안에서 제공 파일 해시가 바뀌면 진행하지 않는다(reset 으로 새 세대를 만든다).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from . import store
from .alerts import State, detect, next_state
from .source import Provided
from .store import ReplayStateError

DayHook = Callable[[date], None]


def _days(start: date, end_exclusive: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end_exclusive - start).days)]


def _check_range(provided: Provided, as_of: date, what: str) -> None:
    low, high = provided.first_day, provided.last_day + timedelta(days=1)
    if not low <= as_of <= high:
        raise ReplayStateError(f"{what} {as_of}: 기준일은 {low}~{high} 안이어야 한다(공개 상한 = 기준일 - 1)")


def _locked(conn, body: Callable[[], dict]) -> dict:
    store.try_lock(conn)
    try:
        store.close_interrupted(conn)
        return body()
    finally:
        store.unlock(conn)


def reset(conn, provided: Provided, start: date, on_day: DayHook | None = None) -> dict:
    _check_range(provided, start, "--start")

    def body() -> dict:
        with conn.transaction():
            generation = store.new_generation(conn, provided, start)
            run_id = store.start_run(conn, generation, "reset", start, start)
        days = _days(provided.first_day, start)
        try:
            with conn.transaction():
                store.publish(conn, generation, run_id, provided, days)
                state, changes = State(), []
                for day in days:
                    rows, weather = provided.gen_rows(day), provided.weather(day)
                    found = detect(day, provided.facilities, rows, state, weather)
                    changes += found
                    state = next_state(state, day, rows, found, weather)
                    if on_day:
                        on_day(day)
                store.apply_alerts(conn, generation, run_id, provided.facilities, changes)
                store.set_clock(conn, generation, start - timedelta(days=1), run_id, len(days))
                store.finish_run(conn, run_id, "done")
        except BaseException as exc:
            store.finish_run(conn, run_id, "failed", f"{type(exc).__name__}: {exc}")
            raise
        return {
            "command": "reset",
            "replay_generation": generation,
            "run_id": run_id,
            "as_of_date": start.isoformat(),
            "public_until": (start - timedelta(days=1)).isoformat(),
            "days": len(days),
            "alerts": len({c.span.alert_id for c in changes}),
        }

    return _locked(conn, body)


def advance(conn, provided: Provided, target: date, on_day: DayHook | None = None) -> dict:
    _check_range(provided, target, "--to")

    def body() -> dict:
        clock = store.read_clock(conn)
        if clock is None:
            raise ReplayStateError("초기화 전이다. 먼저 reset --start YYYY-MM-DD")
        summary = {
            "command": "advance",
            "replay_generation": clock.generation,
            "from_as_of": clock.as_of_date.isoformat(),
        }
        if target < clock.as_of_date:
            raise ReplayStateError(f"뒤로 갈 수 없다(지금 기준일 {clock.as_of_date}, 목표 {target}). 되돌리려면 reset")
        if target == clock.as_of_date:
            return {**summary, "as_of_date": target.isoformat(), "days": 0, "noop": True}
        if store.generation_sha256(conn, clock.generation) != provided.sha256:
            raise ReplayStateError(
                f"세대 {clock.generation}을 만든 제공 파일과 지금 파일의 해시가 다르다. reset 으로 새 세대"
            )
        with conn.transaction():
            run_id = store.start_run(conn, clock.generation, "advance", clock.as_of_date, target)
        state = store.load_state(conn, clock.generation)
        done, new, extended, day = 0, 0, 0, None
        try:
            for day in _days(clock.as_of_date, target):
                rows, weather = provided.gen_rows(day), provided.weather(day)
                with conn.transaction():
                    store.publish(conn, clock.generation, run_id, provided, [day])
                    found = detect(day, provided.facilities, rows, state, weather)
                    store.apply_alerts(conn, clock.generation, run_id, provided.facilities, found)
                    store.set_clock(conn, clock.generation, day, run_id, done + 1)
                    if on_day:
                        on_day(day)
                done += 1
                new += sum(c.kind == "new" for c in found)
                extended += sum(c.kind == "extend" for c in found)
                state = next_state(state, day, rows, found, weather)
            store.finish_run(conn, run_id, "done")
        except BaseException as exc:
            store.finish_run(conn, run_id, "failed", f"{day}: {type(exc).__name__}: {exc}")
            raise
        return {
            **summary,
            "run_id": run_id,
            "as_of_date": target.isoformat(),
            "public_until": (target - timedelta(days=1)).isoformat(),
            "days": done,
            "alerts_new": new,
            "alerts_extended": extended,
        }

    return _locked(conn, body)
