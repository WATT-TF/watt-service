"""근거표 생성기(`build.py`)의 출력 도우미: 숫자 표기, 날짜 묶음, CSV 쓰기."""

import csv
from datetime import date
from decimal import Decimal


def plain(x):
    """Decimal → '1234.5' (표의 숫자 열용, 쉼표 없음)."""
    return format(Decimal(x).normalize(), "f")


def jnum(x):
    """Decimal → JSON 숫자(int/float). 문자열로 다시 읽었을 때 원래 Decimal과 같은지 확인한다."""
    if x is None:
        return None
    d = Decimal(x)
    v = int(d) if d == d.to_integral_value() else float(d)
    if Decimal(repr(v)) != d:
        raise ValueError(f"JSON 숫자로 바꾸면 값이 달라짐: {d}")
    return v


def period(s, e):
    return s if s == e else f"{s}~{e}"


def runs_of(sorted_days):
    """연속된 날짜끼리 묶는다."""
    out = []
    for d in sorted_days:
        if out and (date.fromisoformat(d) - date.fromisoformat(out[-1][-1])).days == 1:
            out[-1].append(d)
        else:
            out.append([d])
    return out


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
