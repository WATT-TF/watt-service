"""운영보고서 본문 계약(report_body.schema.json) 예시 4종을 만든다. 표준 라이브러리만.

모든 발전량·SMP·정산액·이용률은 **지어낸 값**이다(제공 데이터 값이 아님). 공개 문항 정답과 겹치지 않게 하려는 것이다.
설비 ID·이름·용량·데이터 기간·알림 종류 같은 구조 정보만 실제와 같다.
합계·비율·증감률·표시 문자열은 이 스크립트가 계산하므로 예시 안의 숫자끼리는 서로 맞는다(집계 연결 검사 예시).

be 참고 구현: report_key() 는 자동 보고서 고유 키를 만드는 방법이다(정렬한 JSON → sha256).
사용: python3 -I make_fake_examples.py <출력 폴더>
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "examples")

CALC_FILES = {  # 제공 파일 해시(data/provided/SHA256SUMS). 숫자는 가짜지만 해시는 실제 묶음 모양을 보이려고 넣었다
    "01_보령태양광_발전량_일별.csv": "673aec62c0452862af9d3ced8130b37c398f9a0ee0e60ae0ed55b519b67d7c7f",
    "02_보령ASOS_일별집계.csv": "63724f57027a84eef62f21c2fbfa1cc00793b00a2a55a9fcbacd4304fb4b4fe9",
    "03_SMP_육지_일별집계_시간별포함.csv": "479373d606a53e3d02e0d24e5d53afb6e412d0888e293869483c7a898efc61be",
    "04_통합_설비일별_발전x기상xSMP.csv": "1f8ffd4520d629a0888dd5bbe0df04d7f511c91a4872b243a52f4e37a5ddb030",
}
VERSIONS = {
    "calc": "report-calc-0.1",
    "alert_rule": "alert-rule-0.1",
    "body_schema": "1.0",
    "template": "report-tpl-0.1",
}
ATTRIBUTION = (
    "본 프로젝트는 한국중부발전·기상청·한국전력거래소가 공개한 데이터를 활용하여, "
    "㈜에임위드의 멘토링으로 수행한 경기AI멤버십 채용연계교육 PoC입니다."
)
WEEKDAYS = "월화수목금토일"
NAMES = {
    "BR-PV01": "보령 #1 태양광",
    "BR-PV03": "보령 #3 태양광",
    "BR-PV04": "보령 #4 태양광",
    "BR-PV05": "보령 수상태양광",
    "BR-PV06": "보령에너지월드태양광",
    "BR-PV07": "보령순수드림센터태양광",
    "SB-PV01": "신보령 태양광",
    "SB-PV02": "신보령 #2 태양광",
}
CAP_OLD = {"BR-PV01": 525, "BR-PV03": 938, "BR-PV04": 427, "BR-PV05": 1172, "SB-PV01": 2903, "SB-PV02": 1135}
CAP_2026 = {
    "BR-PV01": 525,
    "BR-PV03": 937.95,
    "BR-PV04": 454,
    "BR-PV05": 1171.8,
    "BR-PV06": 51.2,
    "BR-PV07": 465.92,
    "SB-PV01": 2900,
    "SB-PV02": 1134.9,
}
SIX = ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05", "SB-PV01", "SB-PV02"]
EIGHT = ["BR-PV01", "BR-PV03", "BR-PV04", "BR-PV05", "BR-PV06", "BR-PV07", "SB-PV01", "SB-PV02"]
HQ = lambda fid: "보령" if fid.startswith("BR") else "신보령"  # noqa: E731
CAVEAT_TEXT = {
    "UNIT_CORRECTED_2025H1": "2025-01-01~2025-06-30 발전량은 2025년 상반기 단위 불일치 구간 보정값(원본 ÷1,000)입니다.",
    "NO_IRRADIANCE_BEFORE_2024_03": "일사는 2024-03-07부터 관측값이 있습니다. 그 이전은 관측 전입니다.",
    "NO_WEATHER_2026": "기상 자료는 2025-12-31까지만 제공됩니다.",
    "SHORT_HISTORY_FACILITY": "BR-PV06·BR-PV07은 2026-04-01부터 기록이 있습니다.",
    "ESTIMATED_SETTLEMENT": "추정 정산액은 일별 발전량 × 일별 SMP 주간평균(06~18시)의 합이며, 실제 정산과 다른 근사치입니다.",
    "CAPACITY_FACTOR_SIMPLE": "이용률 = 발전량 ÷ 설비용량 ÷ 24이며, 방위·경사·인버터 손실을 반영하지 않습니다. 평균 이용률은 설비-일 단순평균입니다.",
    "ZERO_OR_MISSING_DAYS": "계산에 쓴 기간에 발전량 0 기록 또는 행이 없는 날이 있습니다. 행이 없는 날은 보간하지 않았고, 원인은 제공 데이터로 확인할 수 없습니다.",
}
FIXED_LIMITS = [
    "추정 정산액(주간 SMP 기준 근사)은 실제 정산과 다른 근사치입니다.",
    "설비 고장 이력·정비 기록·실제 정산 실적은 제공 데이터에 없습니다.",
    "행이 없는 날은 보간하지 않으며, 0 기록과 구분합니다.",
    "원인은 판정하지 않습니다(과거 일별 데이터 분석).",
]
WEATHER_LIMIT = "기상은 보령 ASOS 관측소 값이며 현장 측정값이 아닙니다."
UNIT_PRICE_NOTE = (
    "추정 정산단가 = Σ(일별 발전량 × 일별 SMP 주간평균) ÷ Σ(일별 발전량)이며, 분자와 분모는 같은 행을 씁니다. "
    '월 정산액을 "월 발전량 × 월 평균 SMP"로 계산하지 않습니다. 추정 정산액(주간 SMP 기준 근사)은 '
    "실제 정산(시간별 발전량 × 시간별 가격, 기타 요금)과 다른 근사치입니다."
)
ROUNDING_NOTE = "표시값 반올림으로 합계와 다를 수 있습니다."
LOW_EFF = {
    "status": "not_applied",
    "label": "효율 저하일 탐지(원인 미확인): 미적용 · 기능 적용 전",
    "facility_days": None,
}
CHECK_NOTE = "각 항목은 서로 겹칠 수 있어 합산하지 않습니다."


# ---------- 숫자·표시 ----------
def _q(x: float, nd: int) -> Decimal:
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-nd), ROUND_HALF_UP)


def fmt(x: float, nd: int, sign: bool = False) -> str:
    d = _q(x, nd)
    s = f"{abs(d):,.{nd}f}"
    if sign:
        return ("+" if d > 0 else "−" if d < 0 else "") + s
    return ("−" if d < 0 else "") + s


def num(value, unit, nd, display_unit=None, *, scale=1.0, sign=False, reason=None, empty="—"):
    if value is None:
        return {
            "value": None,
            "unit": unit,
            "display": empty,
            "display_unit": display_unit,
            "reason": reason or "값 없음",
        }
    return {"value": value, "unit": unit, "display": fmt(value / scale, nd, sign), "display_unit": display_unit or unit}


def mwh(kwh_value):
    return num(None if kwh_value is None else kwh_value / 1000, "MWh", 3)


def won_weekly(v):
    return num(v, "원", 0, "원")


def won_monthly(v):
    return num(v, "원", 1, "만 원", scale=10000)


def pct(v):
    return num(v, "%", 2)


def change_pct(cur, prev, reason=None):
    if cur is None or prev in (None, 0):
        return num(None, "%", 2, reason=reason or "비교 불가", empty="비교 불가")
    return num((cur / prev - 1) * 100, "%", 2, sign=True)


def won_per_kwh(v):
    return num(v, "원/kWh", 2)


def ratio(v):
    return num(v, "배", 4)


def r3(x):  # 가짜 일별 kWh 를 소수 3자리로(제공 01과 같은 자릿수)
    return float(_q(x, 3))


def days(a: str, b: str):
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    return [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)]


def dot(d: str) -> str:  # 2025-04-14 → 2025.04.14
    return d.replace("-", ".")


# ---------- 고유 키(be 참고 구현) ----------
def report_key(kind, period_start, facility_ids, sections, alerts, versions, calc_files=CALC_FILES) -> str:
    key = {
        "report_kind": kind,
        "period_start": period_start,
        "facility_ids": sorted(set(facility_ids)),
        "sections": sorted(set(sections)),
        "calc_file_sha256": dict(sorted(calc_files.items())),
        "alert_load_id": alerts["load_id"],
        "replay_generation": alerts["replay_generation"],
        "versions": {k: versions[k] for k in ("calc", "alert_rule", "body_schema")},
    }
    canon = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def basis(kind, start, ids, sections, generated_at):
    alerts = {
        "source": "monitoring",
        "load_id": "EXAMPLE-LOAD",
        "replay_generation": None,
        "rule_version": VERSIONS["alert_rule"],
        "external_data": False,
    }
    return {
        "mode": "normal",
        "data_until": "2026-08-31",
        "generated_at": generated_at,
        "calc_files": dict(CALC_FILES),
        "alerts": alerts,
        "versions": dict(VERSIONS),
        "report_key": report_key(kind, start, ids, sections, alerts, VERSIONS),
    }


def sections(included, applicable):
    """applicable: 그 종류에서 끌 수 있는 절(주간 daily·facility, 월간 facility). 나머지는 늘 포함."""
    return {
        "included": included,
        "excluded": [s for s in applicable if s not in included],
        "always": ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"],
    }


def verification(rows, kind_has_04=True):
    out = [
        {
            "check": "input_check",
            "label": "입력 검사(중복·SMP 값·결합키·행 수)",
            "result": "pass",
            "detail": {"rows": rows, "duplicate_keys": 0, "smp_missing_days": 0},
        },
        {
            "check": "row_check_04",
            "label": "04 행별 대조(짝수 반올림 정확 일치)",
            "result": "pass" if kind_has_04 else "not_applicable",
            "detail": {"rows": rows, "mismatched": 0, "max_abs_diff_won": 0} if kind_has_04 else None,
        },
        {
            "check": "aggregate_check",
            "label": "집계 연결 검사(행·설비·본문 합계, 차이 0.01원 미만)",
            "result": "pass",
            "detail": {"max_abs_diff_won": 0.0},
        },
        {"check": "csv_hash", "label": "제공 CSV 해시 대조", "result": "pass", "detail": None},
        {
            "check": "future_data_block",
            "label": "미래 자료 차단",
            "result": "not_applicable",
            "detail": {"reason": "일반 모드(공개 상한 고정)"},
        },
        {
            "check": "duplicate_key",
            "label": "동시 생성 중복(고유 키)",
            "result": "not_applicable",
            "detail": {"reason": "수동 생성"},
        },
    ]
    return out


def unit_alerts(start, end):  # 2025년 상반기 단위 불일치 구간 보정(정보) — 설비 6기
    days_in = len([d for d in days(start, end) if "2025-01-01" <= d <= "2025-06-30"])
    return [
        {
            "alert_id": f"EXAMPLE-UNIT_CORRECTED-{f}",
            "type": "UNIT_CORRECTED",
            "type_label": "2025년 상반기 단위 불일치 구간 보정",
            "level": "정보",
            "facility_id": f,
            "start": "2025-01-01",
            "end": "2025-06-30",
            "days_in_period": days_in,
            "days_total": 181,
        }
        for f in SIX
    ]


def by_level(items):
    return {
        "확인 요청": sum(a["level"] == "확인 요청" for a in items),
        "정보": sum(a["level"] == "정보" for a in items),
    }


def sentence_change(word_subject, cur, prev, unit_with_particle, nd, to_label):
    c = (cur / prev - 1) * 100
    return f"{word_subject} {fmt(cur, nd)}{unit_with_particle} {to_label}보다 {fmt(abs(c), 2)}% {'증가' if c >= 0 else '감소'}했습니다."


# ---------- 주간 ----------
def weekly(
    start,
    end,
    prev_start,
    prev_end,
    *,
    cf,
    cf_prev,
    mult,
    smp,
    smp_prev,
    irr,
    irr_status,
    rain,
    missing,
    title_note,
    prev_available,
    prev_reason,
    prev_day_available,
    caveats,
    alert_items,
):
    ids = SIX
    period_days = days(start, end)
    prev_days = days(prev_start, prev_end)

    def gen(fid, i, factors):
        return r3(CAP_OLD[fid] * 24 * factors[i] * mult[fid])

    rows = {(f, d): gen(f, i, cf) for i, d in enumerate(period_days) for f in ids if (f, d) not in missing}
    prow = (
        {(f, d): gen(f, i, cf_prev) for i, d in enumerate(prev_days) for f in ids}
        if prev_available or prev_day_available
        else {}
    )
    day_total = {d: sum(v for (f, dd), v in rows.items() if dd == d) for d in period_days}
    prev_total = {d: sum(v for (f, dd), v in prow.items() if dd == d) for d in prev_days}
    total = sum(rows.values())
    ptotal = sum(prow.values()) if prev_available else None
    settle = sum(v * smp[period_days.index(d)] for (f, d), v in rows.items())
    psettle = sum(v * smp_prev[prev_days.index(d)] for (f, d), v in prow.items()) if prev_available else None
    cf_rows = [v / (CAP_OLD[f] * 24) * 100 for (f, d), v in rows.items()]
    cf_mean = sum(cf_rows) / len(cf_rows)
    pcf = [v / (CAP_OLD[f] * 24) * 100 for (f, d), v in prow.items()] if prev_available else None
    pcf_mean = sum(pcf) / len(pcf) if pcf else None
    smp_mean = sum(smp) / len(smp)
    psmp_mean = sum(smp_prev) / len(smp_prev) if prev_available else None
    na = None if prev_available else prev_reason

    def cmp(cur, prev, maker, basis_="total"):
        return [
            {
                "to": "prev_week",
                "basis": basis_,
                "facility_basis": "all",
                "current": maker(cur),
                "value": maker(prev)
                if prev is not None
                else num(None, maker(cur)["unit"], 3, reason=na, empty="비교 불가"),
                "change": change_pct(cur, prev, reason=na),
            }
        ]

    cf_change = (
        num(cf_mean - pcf_mean, "%p", 2, sign=True)
        if pcf_mean is not None
        else num(None, "%p", 2, reason=na, empty="비교 불가")
    )
    alerts = alert_items
    lv = by_level(alerts)
    miss_items = sorted(
        ({"facility_id": f, "date": d} for f, d in missing), key=lambda x: (x["date"], x["facility_id"])
    )
    low = sorted(period_days, key=lambda d: day_total[d])[:3]
    sect = ["daily", "facility"]

    if prev_available:
        s1 = sentence_change(
            f"이번 주({dot(start)}~{dot(end)[5:]}) 발전량은", total / 1000, ptotal / 1000, " MWh로", 3, "전주"
        )
        s2 = sentence_change("추정 정산액(주간 SMP 기준 근사)은", settle, psettle, "원으로", 0, "전주")
    else:
        s1 = f"이번 주({dot(start)}~{dot(end)[5:]}) 발전량은 {fmt(total / 1000, 3)} MWh이며, {prev_reason.rstrip('.')}."
        s2 = f"추정 정산액(주간 SMP 기준 근사)은 {fmt(settle, 0)}원이며, 같은 이유로 전주와 비교하지 않았습니다."
    if lv["확인 요청"]:
        m = alerts[0]
        s3 = (
            f"확인 요청 {lv['확인 요청']}건({m['facility_id']} {dot(m['start'])} {m['type_label']})이 있으며, "
            "원인은 제공 데이터로 확인할 수 없습니다."
        )
    else:
        s3 = "확인 요청 알림은 없습니다." + (
            " 이 기간 일사는 관측 전이라 표시하지 않았습니다." if irr_status == "before_observation" else ""
        )
        s3 = s3.replace("없습니다. 이 기간", "없으며, 이 기간")

    weather_used = True
    limits_fixed = FIXED_LIMITS + ([WEATHER_LIMIT] if weather_used else [])
    body = {
        "schema_version": "1.0",
        "kind": "weekly",
        "title": f"보령·신보령 태양광 주간 운영보고서 — {dot(start)}(월)~{dot(end)[5:]}(일) [예시 · 가짜 값{title_note}]",
        "period": {"start": start, "end": end, "days": len(period_days)},
        "comparisons": [
            {
                "key": "prev_week",
                "label": "전주",
                "start": prev_start,
                "end": prev_end,
                "days": 7,
                "available": prev_available,
                "reason": None if prev_available else prev_reason,
                "common_facility_ids": None,
            }
        ],
        "facilities": {
            "rule": "first_record_on_or_before_end",
            "ids": ids,
            "count": len(ids),
            "label": f"{len(ids)}기(종료일까지 기록 확인)",
        },
        "sections": sections(sect, ["daily", "facility"]),
        "basis": basis("weekly", start, ids, sect, "2026-11-02T00:00:00+09:00"),
        "summary_sentences": [s1, s2, s3],
        "kpis": [
            {
                "key": "generation",
                "label": "주간 발전량",
                "label_note": None,
                "value": mwh(total),
                "compare": cmp(total / 1000, ptotal / 1000 if ptotal is not None else None, lambda v: num(v, "MWh", 3)),
            },
            {
                "key": "daily_mean_generation",
                "label": "일평균 발전량",
                "label_note": "날짜별 설비 합계의 평균",
                "value": mwh(total / 7),
                "compare": cmp(
                    total / 7000,
                    ptotal / 7000 if ptotal is not None else None,
                    lambda v: num(v, "MWh", 3),
                    "daily_mean",
                ),
            },
            {
                "key": "capacity_factor",
                "label": "평균 이용률",
                "label_note": "설비-일 단순평균",
                "value": pct(cf_mean),
                "compare": [
                    {
                        "to": "prev_week",
                        "basis": "total",
                        "facility_basis": "all",
                        "current": pct(cf_mean),
                        "value": pct(pcf_mean)
                        if pcf_mean is not None
                        else num(None, "%", 2, reason=na, empty="비교 불가"),
                        "change": cf_change,
                    }
                ],
            },
            {
                "key": "settlement",
                "label": "추정 정산액",
                "label_note": "주간 SMP 기준 근사",
                "value": won_weekly(settle),
                "compare": cmp(settle, psettle, won_weekly),
            },
            {
                "key": "alerts",
                "label": "확인 요청",
                "label_note": "정보 알림은 따로 셈",
                "value": num(lv["확인 요청"], "건", 0),
                "secondary": {"label": "정보", "value": num(lv["정보"], "건", 0)},
                "compare": [],
            },
            {
                "key": "missing_rows",
                "label": "행 누락",
                "label_note": "0 기록과 구분",
                "value": num(len(missing), "설비·일", 0),
                "compare": [],
            },
        ],
        "daily": [
            {
                "date": d,
                "weekday": WEEKDAYS[i],
                "generation": mwh(day_total[d]),
                "prev_same_weekday": (
                    mwh(prev_total[prev_days[i]])
                    if prev_days[i] >= "2023-11-01" and prow
                    else num(None, "MWh", 3, reason="비교 날짜가 제공 데이터 기간 밖", empty="비교 불가")
                ),
                "facilities_recorded": sum((f, d) in rows for f in ids),
                "facilities_expected": len(ids),
                "irradiance": (
                    {"value": irr[i], "unit": "MJ/m²", "display": fmt(irr[i], 2), "status": "ok"}
                    if irr_status == "ok"
                    else {"value": None, "unit": "MJ/m²", "display": "관측 전", "status": "before_observation"}
                ),
                "precipitation": {"value": rain[i], "unit": "mm", "display": fmt(rain[i], 1), "status": "ok"},
                "flags": (["missing_row"] if any((f, d) in missing for f in ids) else [])
                + (["low_rank"] if d in low else []),
            }
            for i, d in enumerate(period_days)
        ],
        "facility_table": [
            {
                "facility_id": f,
                "name": NAMES[f],
                "hq": HQ(f),
                "capacity": num(CAP_OLD[f], "kW", 0),
                "capacity_record_date": max(d for (ff, d) in rows if ff == f),
                "generation": mwh(sum(v for (ff, d), v in rows.items() if ff == f)),
                "capacity_factor": pct(
                    sum(v / (CAP_OLD[f] * 24) * 100 for (ff, d), v in rows.items() if ff == f)
                    / sum(1 for (ff, d) in rows if ff == f)
                ),
                "days_recorded": sum(1 for (ff, d) in rows if ff == f),
                "days_expected": 7,
                "zero_days": 0,
                "missing_days": sum(1 for (ff, d) in missing if ff == f),
                "change": (
                    change_pct(
                        sum(v for (ff, d), v in rows.items() if ff == f),
                        sum(v for (ff, d), v in prow.items() if ff == f),
                    )
                    if prev_available
                    else None
                ),
            }
            for f in ids
        ],
        "hq_table": None,
        "trend_13m": None,
        "settlement_change": None,
        "smp": {
            "label": "SMP 주간평균(06~18시) · 주 평균(날짜별 단순평균)",
            "current": won_per_kwh(smp_mean),
            "compare": [
                {
                    "to": "prev_week",
                    "value": won_per_kwh(psmp_mean)
                    if psmp_mean is not None
                    else num(None, "원/kWh", 2, reason=na, empty="비교 불가"),
                }
            ],
        },
        "checks": {
            "note": CHECK_NOTE,
            "alerts": {"by_level": lv, "items": alerts},
            "missing_rows": {"facility_days": len(missing), "items": miss_items},
            "zero_records": {"facility_days": 0, "items": []},
            "low_days": [{"date": d, "rank": k + 1, "generation": mwh(day_total[d])} for k, d in enumerate(low)],
            "low_efficiency": dict(LOW_EFF),
            "capacity_changes": {"count": 0, "items": []},
        },
        "limits": {
            "caveats": [{"code": c, "text": CAVEAT_TEXT[c]} for c in caveats],
            "fixed": limits_fixed,
            "partial_weather_days": [],
        },
        "footnotes": ["발전량이 낮은 일자는 전체 설비 합계 기준 하위 3일이며, 이상 판정이 아닙니다.", ROUNDING_NOTE],
        "sources": {
            "files": [
                {"file": "01_보령태양광_발전량_일별.csv", "use": "발전량·용량·이용률(단위 보정 완료)"},
                {"file": "02_보령ASOS_일별집계.csv", "use": "일사·강수(보령 관측소)"},
                {"file": "03_SMP_육지_일별집계_시간별포함.csv", "use": "SMP 주간평균(06~18시)"},
                {"file": "04_통합_설비일별_발전x기상xSMP.csv", "use": "추정정산액 행별 대조"},
            ],
            "attribution": ATTRIBUTION,
        },
        "verification": verification(len(rows)),
        "review_box": {"print_only": True, "title": "회의 후 확인 사항(인쇄용 · 앱에 저장하지 않음)"},
    }
    return body


# ---------- 월간 ----------
def monthly(
    *,
    ym,
    title_note,
    ids,
    cap,
    prev_ids_common,
    cur_by_fac,
    prev_by_fac,
    yoy_by_fac,
    ytd_by_fac,
    prev_ytd_total,
    days_cur,
    days_prev,
    days_ytd,
    days_prev_ytd,
    unit_price,
    smp_mean,
    cf_by_fac,
    cf_mean,
    cf_prev,
    trend,
    caveats,
    alert_items,
    cap_changes,
    first_record,
    short_ids,
):
    y, m = ym.split("-")
    start = f"{ym}-01"
    end = f"{ym}-{days_cur:02d}"
    common = prev_ids_common  # 비교에 쓰는 공통 설비(구성이 같으면 ids 와 같다)
    common_or_none = None if sorted(common) == sorted(ids) else common
    total = sum(cur_by_fac.values())
    cur_common = sum(cur_by_fac[f] for f in common)
    prev_total = sum(prev_by_fac.values())
    yoy_total = sum(yoy_by_fac.values())
    ytd_total = sum(ytd_by_fac.values())
    ytd_common = sum(ytd_by_fac[f] for f in common)
    settle = total * unit_price["current"]
    settle_common = cur_common * unit_price["current"]
    prev_settle = prev_total * unit_price["prev_month"]
    yoy_settle = yoy_total * unit_price["prev_year_month"]
    fb = "common" if common_or_none else "all"
    prev_m = f"{int(y) - (m == '01')}-{(int(m) - 2) % 12 + 1:02d}"
    yoy_m = f"{int(y) - 1}-{m}"

    def g(v):
        return num(v, "MWh", 3)

    comparisons = [
        {
            "key": "prev_month",
            "label": "전월",
            "start": f"{prev_m}-01",
            "end": f"{prev_m}-{days_prev:02d}",
            "days": days_prev,
            "available": True,
            "reason": None,
            "common_facility_ids": common_or_none,
        },
        {
            "key": "prev_year_month",
            "label": "전년 동월",
            "start": f"{yoy_m}-01",
            "end": f"{yoy_m}-{days_cur:02d}",
            "days": days_cur,
            "available": True,
            "reason": None,
            "common_facility_ids": common_or_none,
        },
        {
            "key": "ytd",
            "label": "연 누계",
            "start": f"{y}-01-01",
            "end": end,
            "days": days_ytd,
            "available": True,
            "reason": None,
            "common_facility_ids": None,
        },
        {
            "key": "prev_year_ytd",
            "label": "전년 동일 누계",
            "start": f"{int(y) - 1}-01-01",
            "end": f"{int(y) - 1}-{m}-{days_cur:02d}",
            "days": days_prev_ytd,
            "available": True,
            "reason": None,
            "common_facility_ids": common_or_none,
        },
    ]
    gen_cmp = [
        {
            "to": "prev_month",
            "basis": "total",
            "facility_basis": fb,
            "current": g(cur_common / 1000),
            "value": g(prev_total / 1000),
            "change": change_pct(cur_common, prev_total),
        },
        {
            "to": "prev_month",
            "basis": "daily_mean",
            "facility_basis": fb,
            "current": g(cur_common / 1000 / days_cur),
            "value": g(prev_total / 1000 / days_prev),
            "change": change_pct(cur_common / days_cur, prev_total / days_prev),
        },
        {
            "to": "prev_year_month",
            "basis": "total",
            "facility_basis": fb,
            "current": g(cur_common / 1000),
            "value": g(yoy_total / 1000),
            "change": change_pct(cur_common, yoy_total),
        },
    ]
    ytd_cmp = [
        {
            "to": "prev_year_ytd",
            "basis": "total",
            "facility_basis": fb,
            "current": g(ytd_common / 1000),
            "value": g(prev_ytd_total / 1000),
            "change": change_pct(ytd_common, prev_ytd_total),
        },
        {
            "to": "prev_year_ytd",
            "basis": "daily_mean",
            "facility_basis": fb,
            "current": g(ytd_common / 1000 / days_ytd),
            "value": g(prev_ytd_total / 1000 / days_prev_ytd),
            "change": change_pct(ytd_common / days_ytd, prev_ytd_total / days_prev_ytd),
        },
    ]
    lv = by_level(alert_items)
    sect = ["facility"]
    c_prev = (cur_common / prev_total - 1) * 100
    c_prev_d = ((cur_common / days_cur) / (prev_total / days_prev) - 1) * 100
    c_yoy = (cur_common / yoy_total - 1) * 100
    c_set = (settle_common / prev_settle - 1) * 100
    word = lambda c: "증가" if c >= 0 else "감소"  # noqa: E731
    basis_note = f", 공통 설비 {len(common)}기 기준으로" if common_or_none else "로"
    s1 = (
        f"{y}년 {int(m)}월 발전량은 {fmt(total / 1000, 3)} MWh"
        f"{'(' + str(len(ids)) + '기)이며' if common_or_none else ''}{basis_note} 전월보다 {fmt(abs(c_prev), 2)}%"
        f"(일평균 기준 {fmt(abs(c_prev_d), 2)}%) {word(c_prev)}, 전년 동월보다 {fmt(abs(c_yoy), 2)}% {word(c_yoy)}했습니다."
    )
    eok = int(settle // 1e8)
    man = int(round((settle - eok * 1e8) / 1e4))
    s2 = (
        f"추정 정산액(주간 SMP 기준 근사)은 약 {eok}억 {man:,}만 원"
        f"{'이며, 공통 설비 ' + str(len(common)) + '기 기준으로 ' if common_or_none else '으로 '}전월보다 {fmt(abs(c_set), 2)}% {word(c_set)}했고, "
        f"추정 정산단가는 {fmt(unit_price['current'], 2)}원/kWh입니다."
    )
    if lv["확인 요청"]:
        s3 = f"확인 요청 {lv['확인 요청']}건·정보 {lv['정보']}건이 있으며, 원인은 제공 데이터로 확인할 수 없습니다."
    else:
        s3 = f"확인 요청 알림은 없고 정보 {lv['정보']}건이 있" + (
            f"으며, {'·'.join(short_ids)}은 {first_record}부터 기록이 있어 전월·전년 비교에서 뺐습니다."
            if short_ids
            else "습니다."
        )
    body = {
        "schema_version": "1.0",
        "kind": "monthly",
        "title": f"보령·신보령 태양광 월간 운영실적 — {y}년 {int(m)}월 [예시 · 가짜 값{title_note}]",
        "period": {"start": start, "end": end, "days": days_cur},
        "comparisons": comparisons,
        "facilities": {
            "rule": "first_record_on_or_before_end",
            "ids": ids,
            "count": len(ids),
            "label": f"{len(ids)}기(종료일까지 기록 확인)",
        },
        "sections": sections(sect, ["facility"]),
        "basis": basis("monthly", start, ids, sect, "2026-11-02T00:00:00+09:00"),
        "summary_sentences": [s1, s2, s3],
        "kpis": [
            {
                "key": "generation",
                "label": "월간 발전량",
                "label_note": None,
                "value": g(total / 1000),
                "compare": gen_cmp,
            },
            {
                "key": "ytd_generation",
                "label": "연 누계 발전량",
                "label_note": None,
                "value": g(ytd_total / 1000),
                "compare": ytd_cmp,
            },
            {
                "key": "capacity_factor",
                "label": "평균 이용률",
                "label_note": "설비-일 단순평균",
                "value": pct(cf_mean),
                "compare": [
                    {
                        "to": "prev_month",
                        "basis": "total",
                        "facility_basis": "all",
                        "current": pct(cf_mean),
                        "value": pct(cf_prev),
                        "change": num(cf_mean - cf_prev, "%p", 2, sign=True),
                    }
                ],
            },
            {
                "key": "settlement",
                "label": "추정 정산액",
                "label_note": "주간 SMP 기준 근사",
                "value": won_monthly(settle),
                "compare": [
                    {
                        "to": "prev_month",
                        "basis": "total",
                        "facility_basis": fb,
                        "current": won_monthly(settle_common),
                        "value": won_monthly(prev_settle),
                        "change": change_pct(settle_common, prev_settle),
                    }
                ],
            },
            {
                "key": "smp_daytime_mean",
                "label": "SMP 주간평균의 월평균",
                "label_note": "날짜별 단순평균",
                "value": won_per_kwh(smp_mean["current"]),
                "compare": [
                    {
                        "to": "prev_month",
                        "basis": "total",
                        "facility_basis": "all",
                        "current": won_per_kwh(smp_mean["current"]),
                        "value": won_per_kwh(smp_mean["prev_month"]),
                        "change": change_pct(smp_mean["current"], smp_mean["prev_month"]),
                    }
                ],
            },
            {
                "key": "alerts",
                "label": "확인 요청",
                "label_note": "정보 알림은 따로 셈",
                "value": num(lv["확인 요청"], "건", 0),
                "secondary": {"label": "정보", "value": num(lv["정보"], "건", 0)},
                "compare": [],
            },
        ],
        "daily": None,
        "facility_table": [
            {
                "facility_id": f,
                "name": NAMES[f],
                "hq": HQ(f),
                "capacity": num(cap[f], "kW", 2 if cap[f] % 1 else 0),
                "capacity_record_date": end,
                "generation": g(cur_by_fac[f] / 1000),
                "capacity_factor": pct(cf_by_fac[f]),
                "days_recorded": days_cur - (1 if f == "BR-PV03" and ym == "2025-04" else 0),
                "days_expected": days_cur,
                "zero_days": 0,
                "missing_days": 1 if f == "BR-PV03" and ym == "2025-04" else 0,
                "change": change_pct(cur_by_fac[f], prev_by_fac[f]) if f in prev_by_fac else None,
            }
            for f in ids
        ],
        "hq_table": [],
        "trend_13m": [],
        "settlement_change": {
            "facility_basis": fb,
            "facility_ids": list(common),
            "rows": [
                {
                    "key": k,
                    "label": lbl,
                    "settlement": won_monthly(s),
                    "generation": g(gv / 1000),
                    "unit_price": won_per_kwh(unit_price[k]),
                    "smp_daytime_mean": won_per_kwh(smp_mean[k]),
                }
                for k, lbl, s, gv in (
                    (
                        "current",
                        f"당월({y}.{m}{', 공통 ' + str(len(common)) + '기' if common_or_none else ''})",
                        settle_common,
                        cur_common,
                    ),
                    ("prev_month", f"전월({prev_m.replace('-', '.')})", prev_settle, prev_total),
                    ("prev_year_month", f"전년 동월({yoy_m.replace('-', '.')})", yoy_settle, yoy_total),
                )
            ],
            "ratios": {
                "to": "prev_month",
                "settlement": ratio(settle_common / prev_settle),
                "generation": ratio(cur_common / prev_total),
                "unit_price": ratio(unit_price["current"] / unit_price["prev_month"]),
            },
            "relation_text": (
                f"추정 정산액 비 {fmt(settle_common / prev_settle, 4)} ≈ 발전량 비 {fmt(cur_common / prev_total, 4)} × "
                f"추정 정산단가 비 {fmt(unit_price['current'] / unit_price['prev_month'], 4)} (당월 ÷ 전월). "
                "세 지표의 산술 관계이며, 원인별 기여율이 아닙니다."
            ),
            "footnote": UNIT_PRICE_NOTE,
        },
        "smp": {
            "label": "SMP 주간평균(06~18시) · 월평균(날짜별 단순평균)",
            "current": won_per_kwh(smp_mean["current"]),
            "compare": [{"to": "prev_month", "value": won_per_kwh(smp_mean["prev_month"])}],
        },
        "checks": {
            "note": CHECK_NOTE,
            "alerts": {"by_level": lv, "items": alert_items},
            "missing_rows": (
                {"facility_days": 1, "items": [{"facility_id": "BR-PV03", "date": "2025-04-17"}]}
                if ym == "2025-04"
                else {"facility_days": 0, "items": []}
            ),
            "zero_records": {"facility_days": 0, "items": []},
            "low_days": [],
            "low_efficiency": dict(LOW_EFF),
            "capacity_changes": {"count": len(cap_changes), "items": cap_changes},
        },
        "limits": {
            "caveats": [{"code": c, "text": CAVEAT_TEXT[c]} for c in caveats],
            "fixed": list(FIXED_LIMITS),
            "partial_weather_days": [],
        },
        "footnotes": ["일평균 발전량은 날짜별 설비 합계의 평균이며, 누락 영향을 보정한 값이 아닙니다.", ROUNDING_NOTE]
        + (
            [f"전월·전년 비교는 공통 설비 {len(common)}기 기준입니다({'·'.join(short_ids)} 제외)."]
            if common_or_none
            else []
        ),
        "sources": {
            "files": [
                {"file": "01_보령태양광_발전량_일별.csv", "use": "발전량·용량·이용률(단위 보정 완료)"},
                {"file": "03_SMP_육지_일별집계_시간별포함.csv", "use": "SMP 주간평균(06~18시)"},
                {"file": "04_통합_설비일별_발전x기상xSMP.csv", "use": "추정정산액 행별 대조"},
            ],
            "attribution": ATTRIBUTION,
        },
        "verification": verification(len(ids) * days_cur - (1 if ym == "2025-04" else 0)),
        "review_box": {"print_only": True, "title": "경영진 확인·결정 요청(인쇄용 · 담당자 기입 · 앱에 저장하지 않음)"},
    }
    for hq in ("보령", "신보령"):
        fs = [f for f in ids if HQ(f) == hq]
        cfs = [f for f in fs if f in common]
        cur_c = sum(cur_by_fac[f] for f in cfs)
        prev_c = sum(prev_by_fac[f] for f in cfs)
        body["hq_table"].append(
            {
                "hq": hq,
                "facility_ids": fs,
                "compare_facility_ids": None if cfs == fs else cfs,
                "generation": g(sum(cur_by_fac[f] for f in fs) / 1000),
                "prev_generation": g(prev_c / 1000),
                "change": change_pct(cur_c, prev_c),
                "ytd_generation": g(sum(ytd_by_fac[f] for f in fs) / 1000),
                "share": pct(sum(cur_by_fac[f] for f in fs) / total * 100),
            }
        )
    prev_count = None
    for mo, gen_mwh, up, cnt in trend:
        body["trend_13m"].append(
            {
                "month": mo,
                "available": True,
                "reason": None,
                "generation": g(gen_mwh),
                "settlement": won_monthly(gen_mwh * 1000 * up),
                "facility_count": cnt,
                "composition_changed": prev_count is not None and cnt != prev_count,
            }
        )
        prev_count = cnt
    return body


def with_records(body):
    """checks.records(기록 설비·일 / 기대 설비·일)를 설비별 기록일수 합으로 채운다. data 쪽에서 세고 화면은 더하지 않는다."""
    ft = body["facility_table"]
    rec = {"recorded": sum(r["days_recorded"] for r in ft), "expected": sum(r["days_expected"] for r in ft)}
    c = body["checks"]
    body["checks"] = {"note": c["note"], "records": rec, **{k: v for k, v in c.items() if k != "note"}}
    return body


def split(total_kwh, shares):  # 가짜 합계를 설비별로 나누고 소수 3자리로
    s = sum(shares.values())
    return {f: r3(total_kwh * w / s) for f, w in shares.items()}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # 1) 주간 — 2025-04-14~20 구조(가짜 값). BR-PV03 04-17 행 누락, 단위 보정 정보 6건은 실제 알림 구조와 같다
    w = weekly(
        "2025-04-14",
        "2025-04-20",
        "2025-04-07",
        "2025-04-13",
        cf=[0.075, 0.205, 0.170, 0.150, 0.180, 0.095, 0.195],
        cf_prev=[0.190, 0.200, 0.110, 0.185, 0.205, 0.088, 0.140],
        mult={"BR-PV01": 0.93, "BR-PV03": 1.02, "BR-PV04": 1.18, "BR-PV05": 0.88, "SB-PV01": 0.97, "SB-PV02": 1.07},
        smp=[124.12, 131.58, 127.03, 129.77, 133.41, 118.94, 125.36],
        smp_prev=[134.20, 130.45, 128.87, 136.02, 131.19, 127.64, 129.73],
        irr=[7.12, 23.88, 21.05, 18.47, 23.31, 9.96, 21.74],
        irr_status="ok",
        rain=[12.4, 0, 0, 0, 0, 3.5, 0],
        missing={("BR-PV03", "2025-04-17")},
        title_note="",
        prev_available=True,
        prev_reason=None,
        prev_day_available=True,
        caveats=["UNIT_CORRECTED_2025H1", "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS"],
        alert_items=[
            {
                "alert_id": "EXAMPLE-MISSING_ROW-BR-PV03-20250417",
                "type": "MISSING_ROW",
                "type_label": "발전량 행 누락",
                "level": "확인 요청",
                "facility_id": "BR-PV03",
                "start": "2025-04-17",
                "end": "2025-04-17",
                "days_in_period": 1,
                "days_total": 1,
            }
        ]
        + unit_alerts("2025-04-14", "2025-04-20"),
    )
    # 2) 자료 부족 — 첫 완결 주 2023-11-06~12: 전주 일부가 데이터 기간 밖, 일사 관측 전
    ins = weekly(
        "2023-11-06",
        "2023-11-12",
        "2023-10-30",
        "2023-11-05",
        cf=[0.112, 0.128, 0.064, 0.137, 0.121, 0.090, 0.118],
        cf_prev=[0.10, 0.11, 0.12, 0.13, 0.12, 0.11, 0.10],
        mult={"BR-PV01": 0.95, "BR-PV03": 1.01, "BR-PV04": 1.12, "BR-PV05": 0.86, "SB-PV01": 0.99, "SB-PV02": 1.04},
        smp=[142.08, 139.55, 151.73, 147.26, 144.90, 138.31, 136.84],
        smp_prev=[0] * 7,
        irr=[None] * 7,
        irr_status="before_observation",
        rain=[0, 6.5, 21.0, 0, 0, 0.5, 0],
        missing=set(),
        title_note=" · 자료 부족",
        prev_available=False,
        prev_reason="전주 일부(2023-10-30~10-31)가 제공 데이터 기간(2023-11-01~) 밖이라 전주와 비교하지 않았습니다",
        prev_day_available=True,
        caveats=["NO_IRRADIANCE_BEFORE_2024_03", "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE"],
        alert_items=[],
    )
    # 3) 월간 — 2025-04 구조(가짜 값)
    shares = {
        "BR-PV01": 0.070,
        "BR-PV03": 0.134,
        "BR-PV04": 0.073,
        "BR-PV05": 0.146,
        "SB-PV01": 0.403,
        "SB-PV02": 0.174,
    }
    trend_tot = [
        802.114,
        951.338,
        902.765,
        640.229,
        861.904,
        744.381,
        571.026,
        540.837,
        396.552,
        461.919,
        681.247,
        842.663,
        877.231,
    ]
    trend_up = [124.31, 129.65, 131.02, 138.77, 149.83, 140.12, 124.97, 117.36, 126.40, 123.08, 122.45, 116.21, 130.54]
    months = [f"2024-{i:02d}" for i in range(4, 13)] + [f"2025-{i:02d}" for i in range(1, 5)]
    cur = split(trend_tot[-1] * 1000, shares)
    shares_prev = {
        "BR-PV01": 0.068,
        "BR-PV03": 0.139,
        "BR-PV04": 0.071,
        "BR-PV05": 0.151,
        "SB-PV01": 0.399,
        "SB-PV02": 0.172,
    }
    prev = split(trend_tot[-2] * 1000, shares_prev)
    yoy = split(trend_tot[0] * 1000, shares)
    ytd = {f: r3(sum(split(t * 1000, shares)[f] for t in trend_tot[9:13])) for f in SIX}
    trend = [
        (mo, sum(split(t * 1000, shares).values()) / 1000, up, 6)
        for mo, t, up in zip(months, trend_tot, trend_up, strict=True)
    ]
    mon = monthly(
        ym="2025-04",
        title_note="",
        ids=SIX,
        cap=CAP_OLD,
        prev_ids_common=SIX,
        cur_by_fac=cur,
        prev_by_fac=prev,
        yoy_by_fac=yoy,
        ytd_by_fac=ytd,
        prev_ytd_total=2512774.0,
        days_cur=30,
        days_prev=31,
        days_ytd=120,
        days_prev_ytd=121,
        unit_price={"current": trend_up[-1], "prev_month": trend_up[-2], "prev_year_month": trend_up[0]},
        smp_mean={"current": 129.88, "prev_month": 114.62, "prev_year_month": 126.05},
        cf_by_fac={
            "BR-PV01": 16.43,
            "BR-PV03": 17.95,
            "BR-PV04": 21.08,
            "BR-PV05": 15.37,
            "SB-PV01": 17.52,
            "SB-PV02": 19.26,
        },
        cf_mean=17.94,
        cf_prev=15.91,
        trend=trend,
        caveats=["UNIT_CORRECTED_2025H1", "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS"],
        alert_items=[
            {
                "alert_id": "EXAMPLE-MISSING_ROW-BR-PV03-20250417",
                "type": "MISSING_ROW",
                "type_label": "발전량 행 누락",
                "level": "확인 요청",
                "facility_id": "BR-PV03",
                "start": "2025-04-17",
                "end": "2025-04-17",
                "days_in_period": 1,
                "days_total": 1,
            }
        ]
        + unit_alerts("2025-04-01", "2025-04-30"),
        cap_changes=[],
        first_record=None,
        short_ids=[],
    )
    # 4) 월간 — 2026-04 구조(가짜 값): 8기, 전월·전년 비교는 공통 6기, 용량 변경 정보 5건
    shares8 = dict(shares, **{"BR-PV06": 0.006, "BR-PV07": 0.061})
    t26 = [884.502, 973.410, 920.117, 652.880, 870.306, 751.090, 588.214, 549.772, 402.338, 470.551, 693.017, 851.442]
    u26 = [131.10, 128.44, 130.92, 137.15, 146.70, 139.58, 126.31, 118.02, 125.66, 121.93, 119.84, 115.27]
    months26 = [f"2025-{i:02d}" for i in range(4, 13)] + [f"2026-{i:02d}" for i in range(1, 4)]
    cur26 = split(918.660 * 1000, shares8)
    prev26 = split(t26[-1] * 1000, shares_prev)
    yoy26 = split(t26[0] * 1000, shares)
    ytd26 = {f: r3(sum(split(t * 1000, shares).get(f, 0) for t in t26[9:12]) + cur26[f]) for f in EIGHT}
    trend26 = [
        (mo, sum(split(t * 1000, shares).values()) / 1000, up, 6) for mo, t, up in zip(months26, t26, u26, strict=True)
    ] + [("2026-04", sum(cur26.values()) / 1000, 132.06, 8)]
    cap_changes = [
        {
            "facility_id": f,
            "date": "2026-04-01",
            "from": num(CAP_OLD[f], "kW", 0),
            "to": num(CAP_2026[f], "kW", 2 if CAP_2026[f] % 1 else 0),
        }
        for f in ("BR-PV03", "BR-PV04", "BR-PV05", "SB-PV01", "SB-PV02")
    ]
    cap_alerts = [
        {
            "alert_id": f"EXAMPLE-CAPACITY_CHANGE-{c['facility_id']}",
            "type": "CAPACITY_CHANGE",
            "type_label": "용량 변경",
            "level": "정보",
            "facility_id": c["facility_id"],
            "start": "2026-04-01",
            "end": "2026-04-01",
            "days_in_period": 1,
            "days_total": 1,
        }
        for c in cap_changes
    ]
    mon26 = monthly(
        ym="2026-04",
        title_note=" · 설비 구성 변경",
        ids=EIGHT,
        cap=CAP_2026,
        prev_ids_common=SIX,
        cur_by_fac=cur26,
        prev_by_fac=prev26,
        yoy_by_fac=yoy26,
        ytd_by_fac=ytd26,
        prev_ytd_total=2610455.0,
        days_cur=30,
        days_prev=31,
        days_ytd=120,
        days_prev_ytd=120,
        unit_price={"current": 132.06, "prev_month": u26[-1], "prev_year_month": u26[0]},
        smp_mean={"current": 131.47, "prev_month": 114.09, "prev_year_month": 130.38},
        cf_by_fac={
            "BR-PV01": 17.01,
            "BR-PV03": 18.32,
            "BR-PV04": 20.55,
            "BR-PV05": 15.88,
            "BR-PV06": 19.40,
            "BR-PV07": 21.17,
            "SB-PV01": 17.96,
            "SB-PV02": 19.83,
        },
        cf_mean=18.69,
        cf_prev=16.47,
        trend=trend26,
        caveats=[
            "UNIT_CORRECTED_2025H1",
            "SHORT_HISTORY_FACILITY",
            "ESTIMATED_SETTLEMENT",
            "CAPACITY_FACTOR_SIMPLE",
            "ZERO_OR_MISSING_DAYS",
        ],
        alert_items=cap_alerts,
        cap_changes=cap_changes,
        first_record="2026-04-01",
        short_ids=["BR-PV06", "BR-PV07"],
    )
    for name, body in (
        ("weekly_fake.json", w),
        ("monthly_fake.json", mon),
        ("insufficient_weekly_fake.json", ins),
        ("monthly_2026_composition_fake.json", mon26),
    ):
        (OUT / name).write_text(json.dumps(with_records(body), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
