"""제공 데이터(00 설비마스터·01 일별 발전량) 읽기와 누락 날짜 계산.

- 날짜는 YYYY-MM-DD 형식과 실제 달력 날짜인지 검사한다.
- (설비ID, 일자) 중복이 있으면 딕셔너리를 만들기 전에 멈춘다.
- 누락 = 00의 설비별 기간(기간시작~기간종료) 안에서 01에 행이 없는 날. 0 kWh 행·값이 빈 행은 누락이 아니다.
"""

import csv
import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_date(value, where):
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ValueError(f"{where}: 날짜가 YYYY-MM-DD 형식이 아님: {value!r}")
    date.fromisoformat(value)  # 2025-02-30 같은 날짜는 여기서 오류
    return value


def iter_days(start, end):
    d, e = date.fromisoformat(start), date.fromisoformat(end)
    while d <= e:
        yield d.isoformat()
        d += timedelta(days=1)


def months(start, end):
    """'YYYY-MM-DD' 두 날짜 사이의 'YYYYMM' 목록."""
    y, m = int(start[:4]), int(start[5:7])
    out = []
    while (y, m) <= (int(end[:4]), int(end[5:7])):
        out.append(f"{y:04d}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def number(value):
    """빈 문자열·공백은 None, 숫자가 아니면 None."""
    if value is None or not str(value).strip():
        return None
    try:
        v = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _read(path, encoding="utf-8-sig"):
    with open(path, encoding=encoding, newline="") as f:
        return list(csv.DictReader(f))


def index_master(rows):
    """00 설비마스터 행 목록 → {설비ID: 행}. 중복·날짜 형식 검사."""
    dup = [k for k, n in Counter(r["설비ID"] for r in rows).items() if n > 1]
    if dup:
        raise ValueError(f"00 설비마스터 설비ID 중복: {dup}")
    for r in rows:
        check_date(r["기간시작"], f"00 {r['설비ID']} 기간시작")
        check_date(r["기간종료"], f"00 {r['설비ID']} 기간종료")
    return {r["설비ID"]: r for r in rows}


def index_daily(rows):
    """01 행 목록 → {(설비ID, 일자): 행}. 중복·날짜 형식 검사."""
    for i, r in enumerate(rows, 2):
        check_date(r["일자"], f"01 {i}행 일자")
    dup = [k for k, n in Counter((r["설비ID"], r["일자"]) for r in rows).items() if n > 1]
    if dup:
        raise ValueError(f"01 설비ID·일자 중복 {len(dup)}건: {sorted(dup)[:5]}")
    return {(r["설비ID"], r["일자"]): r for r in rows}


def load_master(path):
    return index_master(_read(path))


def load_provided_daily(path):
    return index_daily(_read(path))


def provided_state(row, field="발전량_kWh"):
    """'행 없음' / '값 결측' / '0값' / '값 있음'(0이 아닌 값. 음수 포함, 운영 정상 판정 아님)"""
    if row is None:
        return "행 없음"
    v = number(row.get(field))
    if v is None:
        return "값 결측"
    return "0값" if v == 0 else "값 있음"


def find_missing_days(master, f01, query_start=None, query_end=None):
    """00의 설비별 기간 안에서 01에 행이 없는 (설비ID, 일자) 집합.
    기간을 오늘 날짜까지 늘리지 않으며, 질의 기간이 주어지면 그 안으로 좁힌다."""
    present = {}
    for fid, day in f01:
        present.setdefault(fid, set()).add(day)
    missing = set()
    for fid, facility in master.items():
        start, end = facility["기간시작"], facility["기간종료"]
        if query_start is not None:
            start = max(start, check_date(query_start, "query_start"))
        if query_end is not None:
            end = min(end, check_date(query_end, "query_end"))
        if start > end:
            continue
        have = present.get(fid, set())
        missing.update((fid, d) for d in iter_days(start, end) if d not in have)
    return missing
