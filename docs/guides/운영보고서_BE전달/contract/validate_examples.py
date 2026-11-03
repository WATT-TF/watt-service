"""운영보고서 본문 검증(참고 구현). 스키마 + 문구 규칙 + 집계 연결 + 고유 키.

be·data 테스트에 그대로 옮겨 쓸 수 있게 표준 라이브러리 + jsonschema 만 쓴다.
사용: <watt-service>/.venv/bin/python -I validate_examples.py report_body.schema.json examples/*.json
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import jsonschema

# 11 산출물 가이드라인 3절 "쓰지 말 것" + 팀 규칙(원인·평가 표현)
BANNED = [
    "발전 수익",
    "수익",
    "실제 정산액",
    "실시간 모니터링",
    "발전량 예측",
    "예보 대비",
    "고장 탐지",
    "이상 원인 진단",
    "고장 원인",
    "데이터 오류",
    "1,000배",
    "1000배",
    "정확도 100%",
    "현업 검증 완료",
    "즉시 도입",
    "중부발전과 협업",
    "중부발전 의뢰",
    "중부발전 PoC",
    "현업 요구사항",
    "SOURCE_MISMATCH",
    "일별 실적 API",
    "API값",
]
SUMMARY_BANNED = ["영향으로", "때문에", "덕분에", "양호", "정상", "부진", "호조"]
# "추정" 없이 정산액·정산단가를 쓰면 안 된다(README 38행, 11 3절). 아래 인용 문구만 예외
EST_EXCEPTIONS = ['월 정산액을 "월 발전량 × 월 평균 SMP"로 계산하지 않습니다']
TOL_MWH = 1e-6


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)


def report_key(body) -> str:
    """be 참고 구현: 자동 보고서 고유 키 = 정렬한 JSON 의 sha256(소문자 16진수)."""
    b = body["basis"]
    key = {
        "report_kind": body["kind"],
        "period_start": body["period"]["start"],
        "facility_ids": sorted(set(body["facilities"]["ids"])),
        "sections": sorted(set(body["sections"]["included"])),
        "calc_file_sha256": dict(sorted(b["calc_files"].items())),
        "alert_load_id": b["alerts"]["load_id"],
        "replay_generation": b["alerts"]["replay_generation"],
        "versions": {k: b["versions"][k] for k in ("calc", "alert_rule", "body_schema")},
    }
    canon = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def kpi(body, key):
    return next(k for k in body["kpis"] if k["key"] == key)


def check(body) -> list[str]:
    errs = []
    texts = list(strings(body))
    # 1) 외부 데이터 없음
    if body["basis"]["alerts"]["external_data"] is not False:
        errs.append("basis.alerts.external_data 가 false 가 아님")
    # 2) 금지 표현·추정 표기
    for t in texts:
        for w in BANNED:
            if w in t:
                errs.append(f"금지 표현 '{w}': {t[:60]}")
        tt = t
        for ex in EST_EXCEPTIONS:
            tt = tt.replace(ex, "")
        for m in re.finditer(r"정산(액|단가)", tt):
            pre = tt[max(0, m.start() - 3) : m.start()]
            if not (pre.endswith("추정 ") or pre.endswith("추정")):  # "추정정산액"은 README·04 열 표기
                errs.append(f"'추정' 없는 {m.group(0)}: {t[:60]}")
    # 3) 요약 3문장
    ss = body["summary_sentences"]
    for s in ss:
        if not s.endswith("."):
            errs.append(f"요약 문장이 마침표로 끝나지 않음: {s[:40]}")
        if s.count(". ") > 0:
            errs.append(f"요약 한 칸에 두 문장 이상: {s[:40]}")
        for w in SUMMARY_BANNED:
            if w in s:
                errs.append(f"요약에 원인·평가 표현 '{w}': {s[:40]}")
    if "추정 정산액(주간 SMP 기준 근사)" not in " ".join(ss + body["limits"]["fixed"]):
        errs.append("'추정 정산액(주간 SMP 기준 근사)' 표기가 요약·한계에 없음")
    # 4) 평균 종류 표기
    for k in body["kpis"]:
        if k["key"] in ("capacity_factor", "daily_mean_generation", "smp_daytime_mean") and not k["label_note"]:
            errs.append(f"KPI {k['key']} 에 평균 종류(label_note) 없음")
    # 5) 집계 연결
    gen = kpi(body, "generation")["value"]["value"]
    fac_sum = sum(r["generation"]["value"] for r in body["facility_table"])
    if abs(fac_sum - gen) > TOL_MWH:
        errs.append(f"설비 합계 {fac_sum} ≠ KPI 발전량 {gen}")
    lv = body["checks"]["alerts"]["by_level"]
    items = body["checks"]["alerts"]["items"]
    if lv["확인 요청"] != sum(a["level"] == "확인 요청" for a in items) or lv["정보"] != sum(
        a["level"] == "정보" for a in items
    ):
        errs.append("알림 등급별 수 ≠ 알림 목록")
    rec = body["checks"]["records"]
    if rec["recorded"] != sum(r["days_recorded"] for r in body["facility_table"]) or rec["expected"] != sum(
        r["days_expected"] for r in body["facility_table"]
    ):
        errs.append("기록 설비·일(checks.records) ≠ 설비별 기록일수 합")
    if rec["expected"] - rec["recorded"] != body["checks"]["missing_rows"]["facility_days"]:
        errs.append("기대 − 기록 설비·일 ≠ 행 누락 설비·일")
    if body["checks"]["zero_records"]["facility_days"] > rec["recorded"]:
        errs.append("0 기록 설비·일 > 기록 설비·일(0 기록은 기록에 포함)")
    if kpi(body, "alerts")["value"]["value"] != lv["확인 요청"]:
        errs.append("KPI 확인 요청 ≠ 알림 목록")
    if body["kind"] == "weekly":
        day_sum = sum(r["generation"]["value"] for r in body["daily"])
        if abs(day_sum - gen) > TOL_MWH:
            errs.append(f"일별 합계 {day_sum} ≠ KPI 발전량 {gen}")
        if sum(r["facilities_recorded"] for r in body["daily"]) != sum(
            r["days_recorded"] for r in body["facility_table"]
        ):
            errs.append("일별 기록 설비 합 ≠ 설비별 기록일 합")
        miss_flag = sum("missing_row" in r["flags"] for r in body["daily"])
        if (body["checks"]["missing_rows"]["facility_days"] > 0) != (miss_flag > 0):
            errs.append("행 누락 표시와 일별 표시가 다름")
        if kpi(body, "missing_rows")["value"]["value"] != body["checks"]["missing_rows"]["facility_days"]:
            errs.append("KPI 행 누락 ≠ 확인사항 행 누락")
    else:
        hq_sum = sum(r["generation"]["value"] for r in body["hq_table"])
        if abs(hq_sum - gen) > TOL_MWH:
            errs.append(f"본부 합계 {hq_sum} ≠ KPI 발전량 {gen}")
        shares = [r["share"]["value"] for r in body["hq_table"]]
        if None not in shares and abs(sum(shares) - 100) > 1e-9:
            errs.append("본부 비중 합 ≠ 100")
        last = body["trend_13m"][-1]
        if last["month"] != body["period"]["start"][:7] or abs(last["generation"]["value"] - gen) > TOL_MWH:
            errs.append("13개월 추이 마지막 달 ≠ 당월")
        sc = body["settlement_change"]
        r = {k: sc["ratios"][k]["value"] for k in ("settlement", "generation", "unit_price")}
        pm_ok = next(c for c in body["comparisons"] if c["key"] == "prev_month")["available"]
        if None in r.values():  # 전월 자료가 없는 달(첫 달 등)은 비율을 모두 비우고 사유를 둔다
            if pm_ok or any(v is not None for v in r.values()):
                errs.append("추정 정산액 비율이 비었는데 전월 비교가 가능하거나 일부만 비었음")
        elif not pm_ok:
            errs.append("전월 비교 불가인데 추정 정산액 비율이 있음")
        elif abs(r["settlement"] - r["generation"] * r["unit_price"]) > 1e-9:
            errs.append("추정 정산액 비 ≠ 발전량 비 × 추정 정산단가 비")
        cur = next(x for x in sc["rows"] if x["key"] == "current")
        price = cur["unit_price"]["value"]
        if price is not None and abs(cur["settlement"]["value"] - cur["generation"]["value"] * 1000 * price) > 1e-3:
            errs.append("당월 추정 정산액 ≠ 발전량 × 추정 정산단가")
        common = {c["key"]: c["common_facility_ids"] for c in body["comparisons"]}
        if (sc["facility_basis"] == "common") != (common.get("prev_month") is not None):
            errs.append("정산액 변화표 설비 기준 ≠ 전월 비교 공통 설비")
    # 6) 고유 키
    if report_key(body) != body["basis"]["report_key"]:
        errs.append("basis.report_key 가 고유 키 재계산 값과 다름")
    return errs


def main() -> int:
    schema = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    v = jsonschema.Draft202012Validator(schema)
    bad = 0
    for p in sys.argv[2:]:
        body = json.loads(Path(p).read_text(encoding="utf-8"))
        errs = [f"스키마: {'/'.join(map(str, e.absolute_path))}: {e.message}" for e in v.iter_errors(body)]
        if not errs:
            errs = check(body)
        print(("OK  " if not errs else "FAIL") + f" {Path(p).name}")
        for e in errs[:20]:
            print("     -", e)
        bad += bool(errs)
    # 음성 시험: 외부 데이터 알림을 넣으면 반드시 걸려야 한다
    body = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    body["checks"]["alerts"]["items"].append(
        {
            "alert_id": "NEG",
            "type": "SOURCE_MISMATCH",
            "type_label": "일별 실적 API와 값 다름",
            "level": "확인 요청",
            "facility_id": "BR-PV04",
            "start": body["period"]["start"],
            "end": body["period"]["start"],
            "days_in_period": 1,
            "days_total": 1,
        }
    )
    caught = any(True for _ in v.iter_errors(body))
    print(("OK  " if caught else "FAIL") + " 음성 시험: SOURCE_MISMATCH 알림을 넣으면 스키마가 거부")
    body = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    body["summary_sentences"][0] = "발전량이 일조 증가의 영향으로 늘었습니다."
    body["kpis"][0]["label"] = "정산액"
    caught = check(body)
    print(("OK  " if len(caught) >= 2 else "FAIL") + f" 음성 시험: 원인 표현·'추정' 누락을 잡음({len(caught)}건)")
    bad += not caught
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
