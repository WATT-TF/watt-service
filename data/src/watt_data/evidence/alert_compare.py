"""알림 비교 조회: 전후 기간 비교, 같은 날짜 다른 설비 비교.

- 값은 제공 01만 쓴다(평가용과 같은 원천). API 값은 쓰지 않는다.
- 01·00이 근거표 생성(build_id) 때와 같은 파일인지 SHA-256으로 확인한다. 다르면 InputMismatchError.
- 행 없음·값 결측은 0으로 보지 않는다. 값이 있는 날이 없으면 합계는 null이고 비교 불가 사유를 돌려준다.
- 구간 간 증감률이나 원인은 계산·판정하지 않는다. 같은 날 여러 설비에 누락·0값이 있어도 공통 원인으로 보지 않는다.

오류(서버 응답 제안)
  AlertNotFoundError 404 / BuildMismatchError 503 / InputMismatchError 503(입력 파일이 생성 때와 다름) /
  InputNotFoundError 503(입력 파일을 찾을 수 없음) / ValueError 400(days 범위)
"""

import hashlib
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from ..paths import find_data_dir
from .alert_query import AlertNotFoundError, load_store  # noqa: F401  (AlertNotFoundError 재노출)
from .provided import iter_days, load_master, load_provided_daily, number, provided_state

PERIOD_SCHEMA = "alert_period_comparison/0.1"
FACILITY_SCHEMA = "alert_facility_comparison/0.1"
OUTSIDE = "설비 기간 밖"
VALUE_STATES = ("값 있음", "0값")
INPUT_FILES = ("00_설비마스터.csv", "01_보령태양광_발전량_일별.csv")


class InputMismatchError(RuntimeError):
    pass


class InputNotFoundError(RuntimeError):
    pass


def jnum(x):
    """Decimal → JSON 숫자. 표시·전달용."""
    if x is None:
        return None
    d = Decimal(x)
    v = int(d) if d == d.to_integral_value() else float(d)
    if Decimal(repr(v)) != d:
        raise ValueError(f"JSON 숫자로 바꾸면 값이 달라짐: {d}")
    return v


_INPUT_CACHE = {}


def load_inputs(store, input_dir=None):
    """근거표 생성 때와 같은 00·01을 읽는다. 경로 우선순위: input_dir 인자 > 제공 데이터 폴더(watt_data.paths: WATT_DATA_DIR·WATT_POC_INPUT·data/provided) > build_info 기록."""
    recorded = store.info.get("inputs")
    if not recorded:
        raise InputMismatchError("build_info.json에 입력 파일 해시가 없음 — 근거표를 다시 생성해야 함")
    base = input_dir or find_data_dir()
    paths, check = {}, {}
    for name in INPUT_FILES:
        path = Path(base) / name if base else Path(recorded[name]["path"])
        if not path.exists():
            raise InputNotFoundError(f"입력 파일 없음: {path}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != recorded[name]["sha256"]:
            raise InputMismatchError(
                f"{name} 해시가 build {store.build_id} 생성 때와 다름 ({digest[:12]} ≠ {recorded[name]['sha256'][:12]})"
            )
        paths[name], check[name] = path, {"sha256": digest, "matches_build": True}
    key = tuple(check[n]["sha256"] for n in INPUT_FILES)
    if key not in _INPUT_CACHE:
        _INPUT_CACHE[key] = (load_master(paths[INPUT_FILES[0]]), load_provided_daily(paths[INPUT_FILES[1]]))
    master, f01 = _INPUT_CACHE[key]
    return master, f01, check


def day_status(fid, day, master, f01):
    """(상태, 행). 상태: 값 있음 / 0값 / 값 결측 / 행 없음 / 설비 기간 밖"""
    m = master.get(fid)
    if m is None or not m["기간시작"] <= day <= m["기간종료"]:
        return OUTSIDE, None
    r = f01.get((fid, day))
    return provided_state(r), r


def segment_stats(fid, days, master, f01, affected=None):
    """날짜 목록 하나(구간)의 날짜별 제공 상태와 집계."""
    rows, total, counts = [], Decimal(0), Counter()
    for d in days:
        st, r = day_status(fid, d, master, f01)
        counts[st] += 1
        v = number(r["발전량_kWh"]) if r is not None and st in VALUE_STATES else None
        if v is not None:
            total += v
        rows.append(
            {
                "date": d,
                "in_alert": (d in affected) if affected is not None else None,
                "in_facility_period": st != OUTSIDE,
                "status": st,
                "generation_kwh": jnum(v),
                "capacity_kw": jnum(number(r["설비용량_kW"])) if r is not None else None,
                "unit_corrected": r["단위보정"].startswith("Y") if r is not None else None,
            }
        )
    expected = sum(1 for x in rows if x["in_facility_period"])
    valid = sum(counts[s] for s in VALUE_STATES)
    if not days:  # 빈 구간(리플레이 이후 구간이 공개 상한에 걸린 경우). 시작·끝 null, 합계 null
        reason = "구간에 날짜가 없음"
    elif expected == 0:
        reason = "구간 전체가 설비 기간 밖"
    elif valid == 0:
        reason = (
            "제공 발전량 값이 있는 날이 없음("
            + ", ".join(f"{k} {v}일" for k, v in counts.items() if k != OUTSIDE)
            + ")"
        )
    elif valid < expected:
        reason = f"일부 날짜에 제공 값 없음(유효 {valid}/기대 {expected}일). 합계는 값이 있는 날만 더한 값"
    else:
        reason = None
    return {
        "start": days[0] if days else None,
        "end": days[-1] if days else None,
        "calendar_days": len(days),
        "expected_days": expected,
        "valid_days": valid,
        "status_counts": dict(counts),
        "sum_kwh": jnum(total) if valid else None,
        "sum_complete": valid > 0 and valid == expected,
        "not_comparable_reason": reason,
        "days": rows,
    }


def _shift(d, n):
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def _header(store, a, schema, check):
    return {
        "schema_version": schema,
        "build_id": store.build_id,
        "generated_at": store.info["generated_at"],
        "alert_id": a["알림ID"],
        "type": a["유형코드"],
        "type_label": a["유형"],
        "level": a["구분"],
        "input_check": check,
    }


def check_days(days):
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 31:
        raise ValueError("days는 1~31 사이 정수")


def get_alert_period_comparison(alert_id, days=7, results_dir=None, input_dir=None):
    """사건 시작 전 days일 · 사건 기간(알림 시작~종료) · 종료 후 days일의 제공 01 상태와 집계."""
    check_days(days)
    store = load_store(results_dir)
    if alert_id not in store.by_id:
        raise AlertNotFoundError(alert_id)
    master, f01, check = load_inputs(store, input_dir)
    return period_from(store, master, f01, check, alert_id, days)


def period_from(store, master, f01, check, alert_id, days):
    """저장소(파일·DB)의 알림과 제공 00·01(dict)로 전후 기간 비교를 만든다."""
    a = store.by_id[alert_id]
    fid, s, e = a["설비ID"], a["시작"], a["종료"]
    m = master.get(fid, {})
    affected = set(a["해당일자"])
    segs = [
        ("before", "이전", list(iter_days(_shift(s, -days), _shift(s, -1))), None),
        ("event", "사건", list(iter_days(s, e)), affected),
        ("after", "이후", list(iter_days(_shift(e, 1), _shift(e, days))), None),
    ]
    out = _header(store, a, PERIOD_SCHEMA, check)
    out.update(
        {
            "facility": {
                "id": fid,
                "name": a["설비명"],
                "valid_from": m.get("기간시작"),
                "valid_to": m.get("기간종료"),
            },
            "window_days": days,
            "affected_dates": list(a["해당일자"]),
            "segments": [
                {"name": n, "label": lb, **segment_stats(fid, ds, master, f01, aff)} for n, lb, ds, aff in segs
            ],
            "limitations": [
                "값은 제공 01 기준이며 API 값은 쓰지 않음",
                "구간 합계는 값이 있는 날(값 있음·0값)만 더한 값이며 행 없음·값 결측일은 0으로 보지 않음",
                "구간끼리 합계를 비교하려면 양쪽 모두 sum_complete가 true여야 함. 증감률은 계산하지 않음",
                "기간 비교는 원인 판정이 아님",
            ],
        }
    )
    return out


def get_alert_facility_comparison(alert_id, results_dir=None, input_dir=None):
    """알림의 affected_dates에 다른 설비들의 제공 01 상태."""
    store = load_store(results_dir)
    if alert_id not in store.by_id:
        raise AlertNotFoundError(alert_id)
    master, f01, check = load_inputs(store, input_dir)
    return facility_from(store, master, f01, check, alert_id)


def facility_from(store, master, f01, check, alert_id):
    """저장소(파일·DB)의 알림과 제공 00·01(dict)로 같은 날짜 설비 비교를 만든다."""
    a = store.by_id[alert_id]
    dates = list(a["해당일자"])
    facilities = []
    for fid in sorted(master):
        seg = segment_stats(fid, dates, master, f01)
        facilities.append(
            {
                "facility_id": fid,
                "is_alert_facility": fid == a["설비ID"],
                "valid_from": master[fid]["기간시작"],
                "valid_to": master[fid]["기간종료"],
                "expected_days": seg["expected_days"],
                "valid_days": seg["valid_days"],
                "status_counts": seg["status_counts"],
                "sum_kwh": seg["sum_kwh"],
                "sum_complete": seg["sum_complete"],
                "days": [{k: x[k] for k in ("date", "status", "generation_kwh", "capacity_kw")} for x in seg["days"]],
            }
        )
    by_date = []
    for i, d in enumerate(dates):
        groups = {}
        for f in facilities:
            groups.setdefault(f["days"][i]["status"], []).append(f["facility_id"])
        by_date.append({"date": d, "facilities_by_status": groups})
    out = _header(store, a, FACILITY_SCHEMA, check)
    out.update(
        {
            "alert_facility_id": a["설비ID"],
            "dates": dates,
            "facilities": facilities,
            "by_date": by_date,
            "limitations": [
                "값은 제공 01 기준이며 API 값은 쓰지 않음",
                "같은 날짜에 다른 설비에도 행 없음·0값이 있어도 공통 원인이라고 판정하지 않음",
                "설비 기간 밖은 그 설비의 데이터 대상 기간이 아니라는 뜻이며 누락이 아님",
            ],
        }
    )
    return out


def _main():
    import argparse
    import json

    p = argparse.ArgumentParser(description="알림 전후 기간·동일 날짜 설비 비교 (제공 01 기준)")
    p.add_argument("kind", choices=["period", "facility"])
    p.add_argument("alert_id")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--results-dir")
    p.add_argument("--input-dir")
    p.add_argument("--out")
    x = p.parse_args()
    res = (
        get_alert_period_comparison(x.alert_id, x.days, x.results_dir, x.input_dir)
        if x.kind == "period"
        else get_alert_facility_comparison(x.alert_id, x.results_dir, x.input_dir)
    )
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if x.out:
        Path(x.out).parent.mkdir(parents=True, exist_ok=True)
        Path(x.out).write_text(text + "\n", encoding="utf-8")
        print(x.out)
    else:
        print(text)


if __name__ == "__main__":
    _main()
