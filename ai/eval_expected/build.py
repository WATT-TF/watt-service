"""필수 문항 팀 기대값 산출(필수 문항 채점기 task). 저장소 계산 코드를 쓰지 않고 제공 CSV에서 pandas로 직접 다시 계산한다.

입력: 같은 폴더의 `required13_spec.json`(문항별 기대 status·caveat·계산 조건). 출력: `required13.json`.
이 스크립트에는 문항 ID·질문 문장을 쓰지 않는다(누출 검사). 문항 정보는 spec JSON에만 있다.
채점 경로(`watt_ai.core`·`watt_data.query`)는 이 폴더를 읽지 않는다(아키텍처 검사).

    uv run --with pandas==3.1.0 python ai/eval_expected/build.py            # 생성
    uv run --with pandas==3.1.0 python ai/eval_expected/build.py --check    # 기존 파일과 비교만

caveat 교차 확인: spec의 `scopes`(계산에 쓴 설비·기간·용도)로 데이터사전 조건표의 데이터 조건 코드를 따로 유도해
spec의 `caveats.required`와 다르면 멈춘다. 거부 사유 코드(짧은 이력·범위 밖)는 `refusal`로 확인한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = {
    "generation": "01_보령태양광_발전량_일별.csv",
    "weather": "02_보령ASOS_일별집계.csv",
    "smp": "03_SMP_육지_일별집계_시간별포함.csv",
    "schema": "06_answer_schema_v0.1.json",
}
GEN, UTIL, FLAG, SMP = "발전량_kWh", "이용률", "단위보정", "SMP_주간평균_07to18"
CAVEATS = {
    "UNIT_CORRECTED_2025H1", "NO_IRRADIANCE_BEFORE_2024_03", "NO_WEATHER_2026", "SHORT_HISTORY_FACILITY",
    "ESTIMATED_SETTLEMENT", "CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS", "OUT_OF_SCOPE",
}  # fmt: skip
REFUSAL_CODES = {"SHORT_HISTORY_FACILITY", "OUT_OF_SCOPE"}
IRRADIANCE_UNTIL, WEATHER_FROM = pd.Timestamp("2024-03-06"), pd.Timestamp("2026-01-01")


class Data:
    def __init__(self, directory: Path) -> None:
        self.dir = directory
        read = lambda name: pd.read_csv(directory / FILES[name], encoding="utf-8-sig", parse_dates=["일자"])
        self.gen, self.wx, self.smp = read("generation"), read("weather"), read("smp")
        self.span = self.gen.groupby("설비ID")["일자"].agg(["min", "max"])
        schema = json.loads((directory / FILES["schema"]).read_text(encoding="utf-8"))
        self.units = set(schema["properties"]["figures"]["items"]["properties"]["unit"]["enum"])

    def rows(self, facilities: list[str], start: str, end: str) -> pd.DataFrame:
        g = self.gen
        return g[g["설비ID"].isin(facilities) & g["일자"].between(start, end)]

    def weather(self, column: str, start: str, end: str) -> pd.Series:
        w = self.wx
        return w[w["일자"].between(start, end)][column]

    def quality(self, facilities: list[str], start: str, end: str) -> dict[str, int]:
        """0 행, 데이터 기간 안 행 없는 설비-일, 단위보정(Y) 행."""
        r = self.rows(facilities, start, end)
        missing = 0
        for f in facilities:
            if f not in self.span.index:
                continue
            lo, hi = max(pd.Timestamp(start), self.span.loc[f, "min"]), min(pd.Timestamp(end), self.span.loc[f, "max"])
            if lo <= hi:
                missing += len(pd.date_range(lo, hi)) - r[r["설비ID"] == f]["일자"].nunique()
        corrected = int(r[FLAG].astype(str).str.strip().str.startswith("Y").sum())
        return {"rows": len(r), "zero": int((r[GEN] == 0).sum()), "missing": missing, "corrected": corrected}


def figures(data: Data, spec: list[dict]) -> list[dict]:
    out: list[dict] = []
    by_key: dict[str, float] = {}
    for item in spec:
        calc, base = item["calc"], {"name": item["name"], "unit": item["unit"], "required": item["required"]}
        for key, value, extra in _compute(data, calc, by_key):
            if base["unit"] not in data.units:
                raise ValueError(f"06 단위가 아님: {base['unit']}")
            full_key = item["key"] if key is None else f"{item['key']}:{key}"
            by_key[full_key] = value
            if "facilities" in calc and "facility_id" not in extra:
                # 여러 설비 합계·평균은 대상 설비 목록을 남긴다(채점기가 답의 대상 설비와 대조)
                extra = {**extra, "facilities": sorted(calc["facilities"])}
            out.append({"key": full_key, **base, "value": value, **extra})
    return out


def _period(start: str, end: str) -> dict[str, str]:
    return {"period_start": start, "period_end": end}


def _compute(data: Data, calc: dict, done: dict[str, float]):
    op = calc["op"]
    if op in ("diff", "ratio"):
        a, b = done[calc["a"]], done[calc["b"]]
        yield None, (b - a if op == "diff" else a / b), {}
        return
    if op == "smp_day":
        row = data.smp[data.smp["일자"] == calc["date"]]
        yield None, float(row[calc["column"]].iloc[0]), _period(calc["date"], calc["date"])
        return
    start, end = calc["start"], calc["end"]
    if op.startswith("weather_"):
        series = data.weather(calc["column"], start, end)
        value = {"weather_sum": series.sum(), "weather_mean": series.mean(), "weather_count": series.notna().sum()}[op]
        yield None, float(value), _period(start, end)
        return
    facilities = calc["facilities"]
    rows = data.rows(facilities, start, end)
    single = {"facility_id": facilities[0]} if len(facilities) == 1 else {}
    if op == "gen_sum":
        yield None, float(rows[GEN].sum()), {**single, **_period(start, end)}
    elif op == "gen_sum_ranked":
        totals = rows.groupby("설비ID")[GEN].sum().sort_values(ascending=False)
        for rank, (facility, value) in enumerate(totals.items(), 1):
            yield facility, float(value), {"facility_id": facility, "rank": rank, **_period(start, end)}
    elif op == "util_mean":
        yield None, float(rows[UTIL].mean() * 100), {**single, **_period(start, end)}
    elif op in ("util_top", "util_by_facility"):
        means = (rows.groupby("설비ID")[UTIL].mean() * 100).sort_values(ascending=False)
        chosen = means.head(1) if op == "util_top" else means
        for rank, (facility, value) in enumerate(chosen.items(), 1):
            yield (None if op == "util_top" else facility), float(value), {"facility_id": facility, "rank": rank, **_period(start, end)}  # fmt: skip
    elif op in ("gen_month_extreme", "gen_by_month"):
        monthly = rows.groupby(rows["일자"].dt.to_period("M"))[GEN].sum()
        if op == "gen_month_extreme":
            month = monthly.idxmax() if calc["which"] == "max" else monthly.idxmin()
            monthly = monthly.loc[[month]]
        for month, value in monthly.items():
            lo, hi = max(month.start_time, pd.Timestamp(start)), min(month.end_time.normalize(), pd.Timestamp(end))
            key = None if op == "gen_month_extreme" else str(month)
            yield key, float(value), {**single, **_period(lo.date().isoformat(), hi.date().isoformat())}
    elif op == "settlement_sum":
        merged = rows.merge(data.smp[["일자", SMP]], on="일자", how="left")
        yield None, float((merged[GEN] * merged[SMP]).sum()), {**single, **_period(start, end)}
    else:
        raise ValueError(f"알 수 없는 계산: {op}")


def derived_caveats(data: Data, scopes: list[dict]) -> tuple[set[str], list[dict]]:
    """데이터사전 조건표의 데이터 조건 코드(거부 사유 코드 제외)를 계산 범위에서 유도한다."""
    codes: set[str] = set()
    checks = []
    for scope in scopes:
        uses, start, end = set(scope["uses"]), pd.Timestamp(scope["start"]), pd.Timestamp(scope["end"])
        if uses & {"generation", "utilization", "settlement"}:
            q = data.quality(scope["facilities"], scope["start"], scope["end"])
            checks.append({**{k: scope[k] for k in ("facilities", "start", "end")}, **q})
            codes |= {"UNIT_CORRECTED_2025H1"} if q["corrected"] else set()
            codes |= {"ZERO_OR_MISSING_DAYS"} if q["zero"] or q["missing"] else set()
        codes |= {"CAPACITY_FACTOR_SIMPLE"} if "utilization" in uses else set()
        codes |= {"ESTIMATED_SETTLEMENT"} if "settlement" in uses else set()
        codes |= {"NO_WEATHER_2026"} if uses & {"weather", "irradiance"} and end >= WEATHER_FROM else set()
        codes |= {"NO_IRRADIANCE_BEFORE_2024_03"} if "irradiance" in uses and start <= IRRADIANCE_UNTIL else set()
    return codes, checks


def refusal_ok(data: Data, refusal: dict, required: set[str]) -> bool:
    if refusal["kind"] == "item_not_in_data":
        return required == {"OUT_OF_SCOPE"}
    facility = refusal["facilities"][0]
    no_rows = data.rows(refusal["facilities"], refusal["start"], refusal["end"]).empty
    starts_later = facility in data.span.index and data.span.loc[facility, "min"] > pd.Timestamp(refusal["end"])
    return refusal["kind"] == "short_history" and no_rows and starts_later and "SHORT_HISTORY_FACILITY" in required


def build(data: Data, spec: dict) -> dict:
    items, seen = [], set()
    for item in spec["items"]:
        qid, status, cav = item["query_id"], item["status"], item["caveats"]
        if qid in seen or status not in ("answered", "partial", "refused"):
            raise ValueError(f"{qid}: 중복이거나 알 수 없는 status")
        seen.add(qid)
        required, optional = set(cav["required"]), set(cav["optional"])
        if not (required | optional) <= CAVEATS:
            raise ValueError(f"{qid}: 06 caveat 코드가 아님 {sorted((required | optional) - CAVEATS)}")
        codes, checks = derived_caveats(data, item["scopes"])
        if codes != required - REFUSAL_CODES:
            raise ValueError(f"{qid}: 데이터 조건으로 유도한 caveat {sorted(codes)} ≠ spec {sorted(required)}")
        if status == "refused" and (item["figures"] or not refusal_ok(data, item["refusal"], required)):
            raise ValueError(f"{qid}: refused는 figures가 비어야 하고 거부 사유가 데이터와 맞아야 한다")
        figs = figures(data, item["figures"])
        if status != "refused" and not any(f["required"] for f in figs):
            raise ValueError(f"{qid}: 필수 수치가 없다")
        items.append(
            {"query_id": qid, "status": status, "caveats_required": sorted(required),
             "caveats_optional": sorted(optional), "figures": figs, "data_checks": checks}
        )  # fmt: skip
    return {
        "generated_by": "ai/eval_expected/build.py",
        "basis": spec["basis"],
        "tolerance": spec["tolerance"],
        "sources": {name: hashlib.sha256((data.dir / file).read_bytes()).hexdigest() for name, file in FILES.items()},
        "spec_sha256": hashlib.sha256((HERE / "required13_spec.json").read_bytes()).hexdigest(),
        "items": items,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("WATT_DATA_DIR", ROOT / "data" / "provided")))
    parser.add_argument("--check", action="store_true", help="파일을 쓰지 않고 기존 required13.json과 같은지만 본다")
    args = parser.parse_args()
    spec = json.loads((HERE / "required13_spec.json").read_text(encoding="utf-8"))
    result = build(Data(args.data), spec)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    target = HERE / "required13.json"
    if args.check:
        same = target.exists() and target.read_text(encoding="utf-8") == text
        print("일치" if same else "불일치: build.py를 다시 실행해 required13.json을 갱신한다")
        return 0 if same else 1
    target.write_text(text, encoding="utf-8")
    counts = {s: sum(1 for i in result["items"] if i["status"] == s) for s in ("answered", "partial", "refused")}
    print(f"{len(result['items'])}건 기록 {counts} → {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
