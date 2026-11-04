"""리플레이 알림 상세 비교 3종(전후 기간 · 직전 같은 길이 · 같은 날 다른 설비) — be 알림 상세(A3)가 부른다(P3-D08).

- 계산은 일반 모드와 같은 함수(evidence/alert_compare.py의 period_from · facility_from · segment_stats)를 쓰고,
  입력만 리플레이 공개 자료로 바꾼다: 알림 = replay.v_alerts · v_alert_days, 제공 01 = replay.v_generation_daily.
- v_clock · v_alerts · v_alert_days · v_generation_daily를 **SQL 문 하나**로 읽는다. 한 문장은 한 시점의 자료만 보므로
  읽는 도중 리플레이가 진행돼도 세대·공개 상한·알림 날짜가 섞이지 않는다. 반환의 generation · public_until이 그 시점 값이다.
- 00 설비 마스터(설비 기간)는 리플레이 스키마에 없어서 서비스 적재본 provided.facilities를 읽는다.
  적재 manifest의 00 해시가 리플레이 세대를 만든 00 해시와 다르면 InputMismatchError.
- 공개 상한(public_until) 뒤 날짜는 읽지도 내보내지도 않는다.
  · 이후 구간: 상한 뒤 날짜를 빼고 segments[name=after].unpublished_days에 뺀 일수를 적는다.
    빠진 날(행 없음)로 세지 않는다. 하루라도 뺐으면 sum_complete = false, 사유에 공개 전 일수를 적는다.
  · 같은 날 다른 설비: 설비 기간 시작이 상한 뒤인 설비는 뺀다. 설비 기간 끝이 상한 뒤이면 valid_to = null.
- 반환 모양은 be alarms.detail()의 comparisons와 같다(비교 응답 머리 칸 COMPARE_META는 뺀다).

오류(서버 응답 제안): AlertNotFoundError 404 / ReplayNotInitializedError 503 / InputMismatchError 503 /
LoadNotAvailableError 503(load_id 생략 때 서비스 적재 없음) / ValueError 400(before_after_days 범위)
"""

from __future__ import annotations

from datetime import date, timedelta

from watt_data.evidence.alert_compare import (
    INPUT_FILES,
    InputMismatchError,
    check_days,
    facility_from,
    period_from,
    segment_stats,
)
from watt_data.evidence.alert_query import AlertNotFoundError
from watt_data.evidence.provided import index_master, iter_days

from .report_alerts import ReplayNotInitializedError

MASTER_FILE = INPUT_FILES[0]  # 00_설비마스터.csv
BEFORE_AFTER_DAYS = 7  # 전후 비교 기본 일수(ALERT_API.md, be catalog.BEFORE_AFTER_DAYS와 같다)
MAX_SAME_LENGTH_DAYS = 31  # 직전 같은 길이 비교의 최대 일수(be catalog.MAX_COMPARE_DAYS와 같다)
# 비교 응답에서 알림 머리와 겹치는 칸(be alarms._COMPARE_META와 같다)
COMPARE_META = ("schema_version", "build_id", "generated_at", "alert_id", "type", "type_label", "level", "input_check")
REPLAY_LIMITATION = (
    "리플레이 기준일 뒤 날짜는 읽지 않음. 이후 구간은 공개된 날만 집계하고 뺀 일수는 unpublished_days에 적음"
)

SQL = """
SELECT c.replay_generation, c.as_of_date, c.public_until, c.source_sha256 ->> %(master)s,
       a.alert_id, a.type, a.type_label, a.level, a.facility_id, a.facility_name, a.period_start, a.period_end,
       (SELECT coalesce(json_agg(d."일자" ORDER BY d."일자"), '[]'::json) FROM replay.v_alert_days d
         WHERE d.generation = c.replay_generation AND d.alert_id = a.alert_id),
       (SELECT coalesce(json_agg(json_build_array(g."설비ID", g."일자", g."발전량_kWh"::text, g."설비용량_kW"::text,
                                                  g."단위보정")), '[]'::json)
          FROM replay.v_generation_daily g
         WHERE g.generation = c.replay_generation
           AND g."일자" BETWEEN a.period_start - %(before)s::int AND a.period_end + %(after)s::int)
  FROM replay.v_clock c
  LEFT JOIN replay.v_alerts a ON a.generation = c.replay_generation AND a.alert_id = %(alert_id)s
"""

_LOADS = {}  # load_id → (manifest 00 해시, 00 마스터). 적재는 바뀌지 않으므로(같은 load_id = 같은 내용) 재사용한다.


class _Store:
    """period_from · facility_from이 읽는 속성만 가진 알림 하나짜리 저장소."""

    build_id = None

    def __init__(self, alert):
        self.by_id = {alert["알림ID"]: alert}
        self.info = {"generated_at": None}


def _iso(d):
    return d.isoformat() if isinstance(d, date) else d


def _strip(compare):
    return {k: v for k, v in compare.items() if k not in COMPARE_META}


def _cap_valid_to(value, public_until):
    """설비 기간 끝이 공개 상한 뒤이면 아직 알 수 없는 값이라 null."""
    return value if value is not None and value <= public_until else None


def _after_segment(fid, end, days, master, f01, public_until):
    """이후 구간: 공개 상한 뒤 날짜는 빼고, 뺀 일수를 unpublished_days로 적는다."""
    window = list(iter_days(_shift(end, 1), _shift(end, days)))
    shown = [d for d in window if d <= public_until]
    unpublished = len(window) - len(shown)
    seg = {"name": "after", "label": "이후", **segment_stats(fid, shown, master, f01), "unpublished_days": unpublished}
    if unpublished:
        note = f"기준일 뒤 {unpublished}일은 아직 공개되지 않음"
        if shown:
            note += f"(공개된 {len(shown)}일만 집계)"
            if seg["not_comparable_reason"]:
                note += " · " + seg["not_comparable_reason"]
        seg["sum_complete"] = False
        seg["not_comparable_reason"] = note
    return seg


def _shift(d, n):
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def comparisons_from(alert, master, f01, public_until, before_after_days=BEFORE_AFTER_DAYS):
    """알림 하나와 공개 자료(00 마스터·01 dict)로 비교 3종을 만든다. DB를 읽지 않는 순수 함수.

    alert: 근거표 알림 키(알림ID·유형코드·유형·구분·설비ID·설비명·시작·종료·해당일자, 날짜는 ISO 문자열).
    f01: {(설비ID, 일자): 행} — 공개 상한 이하 날짜만 들어 있어야 한다. public_until: ISO 문자열.
    """
    check_days(before_after_days)
    if alert["종료"] > public_until or any(d > public_until for d in alert["해당일자"]):
        raise ValueError(f"{alert['알림ID']}: 알림 날짜가 공개 상한 {public_until} 뒤에 있음")
    if any(day > public_until for _, day in f01):
        raise ValueError(f"01에 공개 상한 {public_until} 뒤 날짜가 있음")
    # 설비 기간 시작이 상한 뒤인 설비는 아직 공개되지 않은 설비다
    shown = {fid: m for fid, m in master.items() if m["기간시작"] <= public_until}
    store, check = _Store(alert), {}
    aid, fid = alert["알림ID"], alert["설비ID"]

    before_after = _strip(period_from(store, shown, f01, check, aid, before_after_days))
    before_after["segments"] = [
        s if s["name"] != "after" else _after_segment(fid, alert["종료"], before_after_days, shown, f01, public_until)
        for s in before_after["segments"]
    ]
    before_after["facility"]["valid_to"] = _cap_valid_to(before_after["facility"]["valid_to"], public_until)
    before_after["limitations"] = [*before_after["limitations"], REPLAY_LIMITATION]

    span = (date.fromisoformat(alert["종료"]) - date.fromisoformat(alert["시작"])).days + 1
    span = min(max(span, 1), MAX_SAME_LENGTH_DAYS)  # 사건 달력 일수(31일 넘으면 31일), 일반 모드 be와 같은 규칙
    same = period_from(store, shown, f01, check, aid, span)
    before = next(s for s in same["segments"] if s["name"] == "before")

    peers = _strip(facility_from(store, shown, f01, check, aid))
    for f in peers["facilities"]:
        f["valid_to"] = _cap_valid_to(f["valid_to"], public_until)
    return {
        "before_after": before_after,
        "previous_same_length": {"window_days": span, "segment": before},
        "peers_same_day": peers,
    }


def _master(conn, load_id, replay_sha):
    """서비스 적재본의 00 설비 마스터. 리플레이 세대를 만든 00과 같은 파일이어야 한다."""
    if load_id not in _LOADS:
        with conn.cursor() as cur:
            cur.execute("SELECT manifest FROM pipeline.loads WHERE load_id = %s", (load_id,))
            row = cur.fetchone()
            if row is None:
                raise InputMismatchError(f"적재 없음: {load_id}")
            sha = next((m["sha256"] for m in row[0] if m["file"] == MASTER_FILE), None)
            cur.execute("SELECT raw_record FROM provided.facilities WHERE load_id = %s", (load_id,))
            master = index_master([r[0] for r in cur.fetchall()])
        _LOADS[load_id] = (sha, master)
    sha, master = _LOADS[load_id]
    if sha is None or replay_sha is None or sha != replay_sha:
        raise InputMismatchError(f"{MASTER_FILE}: 서비스 적재({load_id})와 리플레이 세대의 해시가 다름")
    return master


def get_replay_alert_comparisons(conn, alert_id, *, load_id=None, before_after_days=BEFORE_AFTER_DAYS):
    """리플레이 알림 하나의 비교 3종. load_id = 00 설비 마스터를 읽을 서비스 적재(생략하면 활성 적재).

    반환: {"generation", "as_of_date", "public_until", "load_id",
           "before_after", "previous_same_length", "peers_same_day"}  (날짜는 date, 비교 안 날짜는 ISO 문자열)
    """
    check_days(before_after_days)
    # 앞 창은 직전 같은 길이(최대 31일)까지 덮는다. before_after_days도 check_days가 31일 이하로 막는다
    params = {"master": MASTER_FILE, "alert_id": alert_id, "before": MAX_SAME_LENGTH_DAYS, "after": before_after_days}
    with conn.cursor() as cur:
        cur.execute(SQL, params)
        row = cur.fetchone()
    if row is None:
        raise ReplayNotInitializedError("리플레이가 초기화되지 않음(replay.v_clock 없음)")
    generation, as_of_date, public_until, replay_sha, found = row[:5]
    if found is None:
        raise AlertNotFoundError(alert_id)
    kind, type_label, level, fid, name, start, end, days, gen_rows = row[5:]
    if load_id is None:
        from . import repository  # repository가 이 모듈을 불러오므로 함수 안에서 불러온다

        load_id = repository.get_active_load(conn)
    master = _master(conn, load_id, replay_sha)
    pu = public_until.isoformat()
    alert = {
        "알림ID": found,
        "유형코드": kind,
        "유형": type_label,
        "구분": level,
        "설비ID": fid,
        "설비명": name,
        "시작": _iso(start),
        "종료": min(_iso(end), pu),  # 리플레이는 공개된 날까지만 알림을 늘린다. 혹시 넘어도 상한에서 자른다
        "해당일자": [_iso(d) for d in days],
    }
    f01 = {
        (f, _iso(d)): {"발전량_kWh": gen or "", "설비용량_kW": cap or "", "단위보정": unit or ""}
        for f, d, gen, cap, unit in gen_rows
    }
    return {
        "generation": generation,
        "as_of_date": as_of_date,
        "public_until": public_until,
        "load_id": load_id,
        **comparisons_from(alert, master, f01, pu, before_after_days),
    }
