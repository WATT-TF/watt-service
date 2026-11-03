"""알림 목록·상세 조회. data/evidence/results의 생성 결과만 읽고 API를 호출하지 않는다.

판정과 문장은 생성 단계(data/src/watt_data/evidence/build.py) 결과를 그대로 쓴다. 이 모듈에서 새 해석 규칙을 만들지 않는다.
alerts.json·gen_evidence_daily.jsonl·build_info.json의 build_id가 모두 같아야 읽는다.
숫자는 JSON 숫자(kWh·kW)로 전달하며 표시·전달용이다. 정밀 계산의 원본으로 다시 쓰지 않는다(원본은 01·Decimal).

오류
  AlertNotFoundError(KeyError)       없는 알림ID → 서버는 404로 응답
  BuildMismatchError(RuntimeError)   파일들의 build_id가 다름 → 서버는 503 등으로 응답하고 재생성 필요
  EvidenceIntegrityError(RuntimeError) 알림의 해당일자 근거가 근거 파일에 없음
"""

import csv
import json
from collections import Counter
from pathlib import Path

from .runs import run_time_kst

SCHEMA_VERSION = "alert_detail/0.1"
DEFAULT_RESULTS = Path(__file__).resolve().parents[3] / "evidence" / "results"  # data/evidence/results
FILTER_KEYS = {"facility_id", "type", "level", "start", "end"}
CAUSE_STATUS = {"하지 않음": "원인 미확인"}


class AlertNotFoundError(KeyError):
    pass


class BuildMismatchError(RuntimeError):
    pass


class EvidenceIntegrityError(RuntimeError):
    pass


class EvidenceStore:
    """생성 결과 파일 묶음. 같은 build_id인지 확인한 뒤 메모리에 올린다."""

    def __init__(self, results_dir=None):
        d = Path(results_dir or DEFAULT_RESULTS)
        self.dir = d
        self.info = json.loads((d / "build_info.json").read_text(encoding="utf-8"))
        self.build_id = self.info.get("build_id")
        if not self.build_id:
            raise BuildMismatchError("build_info.json에 build_id 없음 — 근거표를 다시 생성해야 함")
        self.alerts = json.loads((d / "alerts.json").read_text(encoding="utf-8"))
        bad = {a.get("build_id") for a in self.alerts} - {self.build_id}
        if bad:
            raise BuildMismatchError(f"alerts.json build_id {sorted(map(str, bad))} ≠ build_info {self.build_id}")
        self.daily = {}
        with open(d / "gen_evidence_daily.jsonl", encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                rec = json.loads(line)
                if rec.get("build_id") != self.build_id:
                    raise BuildMismatchError(
                        f"gen_evidence_daily.jsonl {n}행 build_id {rec.get('build_id')} ≠ {self.build_id}"
                    )
                self.daily[(rec["facility_id"], rec["date"])] = rec
        with open(d / "facility_crosswalk.csv", encoding="utf-8-sig", newline="") as f:
            self.crosswalk = {r["설비ID"]: r for r in csv.DictReader(f)}
        self.by_id = {a["알림ID"]: a for a in self.alerts}

    def sources(self, keys):
        return store_sources(self.info, keys)


def store_sources(info, keys):
    """build_info의 수집본 선택 결과 → 알림 응답의 sources[]. 파일·DB 저장소가 같이 쓴다."""
    out = []
    for k in keys:
        s = info["collection_runs"].get(k)
        if s is None:
            out.append({"source": k, "status": "unknown"})
            continue
        out.append(
            {
                "source": k,
                "label": s["label"],
                "selection_status": s["status"],
                "run_id": s["run_id"],
                "collected_at": s["collected_at"],
                "collected_at_kst": run_time_kst(s["run_id"]) if s["run_id"] else None,
                "coverage_label": s["requests"]["coverage_label"],
                "requests": s["requests"],
                "latest_run_id": s["latest_run_id"],
                "latest_failure_reasons": s["latest_reasons"],
            }
        )
    return out


_CACHE = {}


def load_store(results_dir=None):
    """파일 수정 시각이 같으면 이전에 읽은 결과를 다시 쓴다."""
    d = Path(results_dir or DEFAULT_RESULTS)
    stamp = tuple(
        (d / f).stat().st_mtime_ns
        for f in ("build_info.json", "alerts.json", "gen_evidence_daily.jsonl", "facility_crosswalk.csv")
    )
    hit = _CACHE.get(d)
    if hit and hit[0] == stamp:
        return hit[1]
    store = EvidenceStore(d)
    _CACHE[d] = (stamp, store)
    return store


def _as_set(v):
    return None if v is None else ({v} if isinstance(v, str) else set(v))


def check_filters(filters):
    filters = dict(filters or {})
    unknown = set(filters) - FILTER_KEYS
    if unknown:
        raise ValueError(f"알 수 없는 필터: {sorted(unknown)} (가능: {sorted(FILTER_KEYS)})")
    return filters


def get_alert_list(filters=None, results_dir=None):
    """알림 목록. filters: facility_id(str|list), type(유형코드 str|list), level('확인 요청'|'정보'),
    start·end(YYYY-MM-DD, 알림 기간과 겹치면 포함)."""
    filters = check_filters(filters)
    return list_from_store(load_store(results_dir), filters)


def list_from_store(st, filters):
    """저장소(파일·DB) 하나에서 목록을 만든다. st: build_id, info, alerts(순서 유지) 속성."""
    fac, typ, lvl = _as_set(filters.get("facility_id")), _as_set(filters.get("type")), _as_set(filters.get("level"))
    start, end = filters.get("start"), filters.get("end")
    items = []
    for a in st.alerts:
        if fac and a["설비ID"] not in fac or typ and a["유형코드"] not in typ or lvl and a["구분"] not in lvl:
            continue
        if start and a["종료"] < start or end and a["시작"] > end:
            continue
        items.append(
            {
                "alert_id": a["알림ID"],
                "type": a["유형코드"],
                "type_label": a["유형"],
                "level": a["구분"],
                "facility_id": a["설비ID"],
                "facility_name": a["설비명"],
                "period": {"start": a["시작"], "end": a["종료"]},
                "affected_days": a["일수"],
                "evidence_collected_at": [
                    {
                        "label": s["label"],
                        "collected_at_kst": s["collected_at_kst"],
                        "coverage_label": s["coverage_label"],
                    }
                    for s in store_sources(st.info, a["근거_출처키"])
                    if "label" in s
                ],
            }
        )
    return {
        "schema_version": "alert_list/0.1",
        "build_id": st.build_id,
        "generated_at": st.info["generated_at"],
        "filters": filters,
        "count": len(items),
        "items": items,
    }


def get_alert_detail(alert_id, results_dir=None):
    """알림 하나의 상세: 알림 내용 + 해당일자별 근거 + 수집 출처 + 한계."""
    return detail_from_store(load_store(results_dir), alert_id)


def detail_from_store(st, alert_id):
    """저장소(파일·DB) 하나에서 상세를 만든다. st: build_id, info, by_id, crosswalk, daily(.get) 속성.
    근거는 알림의 해당일자 기준으로만 연결한다."""
    a = st.by_id.get(alert_id)
    if a is None:
        raise AlertNotFoundError(alert_id)
    daily = []
    for d in a["해당일자"]:
        rec = st.daily.get((a["설비ID"], d))
        if rec is None:
            raise EvidenceIntegrityError(f"{alert_id}: {d} 근거가 gen_evidence_daily.jsonl에 없음")
        daily.append({k: v for k, v in rec.items() if k not in ("build_id", "facility_id")})
    cw = st.crosswalk.get(a["설비ID"], {})
    return {
        "schema_version": SCHEMA_VERSION,
        "build_id": st.build_id,
        "generated_at": st.info["generated_at"],
        "alert_id": a["알림ID"],
        "type": a["유형코드"],
        "type_label": a["유형"],
        "level": a["구분"],
        "facility": {
            "id": a["설비ID"],
            "name": a["설비명"],
            "raw_name": cw.get("발전설비명_원본(00·01·원본API)"),
            "solar_api_code": cw.get("일별실적API_코드(발전소:호기)"),
            "plant_monthly": cw.get("발전실적조회_발전소"),
        },
        "period": {"start": a["시작"], "end": a["종료"]},
        "affected_dates": list(a["해당일자"]),
        "summary": {
            "affected_days": a["일수"],
            "provided_status_counts": dict(Counter(x["provided"]["status"] for x in daily)),
            "solar_api_status_counts": dict(Counter(x["solar_api"]["status"] for x in daily)),
            "cause_status": CAUSE_STATUS.get(a["원인판정"], a["원인판정"]),
        },
        "observed_fact": a["관측사실"],
        "comparison_text": a["비교근거"],
        "next_action": a["다음행동"],
        "detail": dict(
            a.get("detail") or {}
        ),  # 유형별 추가 값(지금은 LOW_EFFICIENCY만). 리플레이 alerts.detail과 같은 키
        "daily_evidence": daily,
        "sources": store_sources(st.info, a["근거_출처키"]),
        "limitations": list(a["한계"]),
    }


def _main():
    import argparse

    p = argparse.ArgumentParser(description="알림 목록·상세 조회 (data/evidence/results 기준)")
    sub = p.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--facility-id", nargs="*")
    ls.add_argument("--type", nargs="*")
    ls.add_argument("--level")
    ls.add_argument("--start")
    ls.add_argument("--end")
    dt = sub.add_parser("detail")
    dt.add_argument("alert_id")
    for x in (ls, dt):
        x.add_argument("--results-dir")
        x.add_argument("--out", help="JSON 저장 경로(없으면 화면 출력)")
    a = p.parse_args()
    if a.cmd == "list":
        f = {
            k: v
            for k, v in {
                "facility_id": a.facility_id,
                "type": a.type,
                "level": a.level,
                "start": a.start,
                "end": a.end,
            }.items()
            if v
        }
        res = get_alert_list(f, a.results_dir)
    else:
        res = get_alert_detail(a.alert_id, a.results_dir)
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        print(a.out)
    else:
        print(text)


if __name__ == "__main__":
    _main()
