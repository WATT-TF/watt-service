"""API 수집본 검증과 선택.

수집 완전성(요청이 다 끝났는지)과 날짜별 데이터 존재는 다르다. 이 모듈은 앞의 것만 판정한다.

수집본 전체 실패(다음 중 하나라도 해당):
  manifest.json 없음·읽기 실패 / 필요한 요청 기록 없음 / 통신 실패·HTTP 200 아님 / 응답 파일 없음·해시 불일치 /
  응답 구조 이상 / 페이지 누적 건수 ≠ totalCount / 인증·호출 한도 등 아래 외의 응답코드
요청 칸 단위 상태(수집본은 유효):
  '00' 정상 → ok, '02' 데이터베이스 에러 → api_error(그 칸은 확인 불가), '03' 데이터 없음 → no_data
  현재 수집 범위의 일부 월·호기 요청에서 '02'가 반복 반환됨. 이 응답만으로 데이터 부재를 판단할 수 없어
  그 요청 칸을 '확인 불가'로 기록하고, 같은 수집본의 정상 응답은 활용한다.
'수집본 사용 가능'과 '전체 요청 정상'은 다르다. selection_summary의 requests·coverage_label로 부분 확인 여부를 함께 낸다.
"""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .provided import months
from .sources import SG_UNIT

RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z$")
CELL_CODES = {"02": "api_error", "03": "no_data"}
SOURCES = {
    "filedata_gen": {"dir": "komipo_filedata_15004239", "kind": "odcloud", "label": "원본 파일데이터 API"},
    "filedata_biz": {"dir": "komipo_filedata_15083012", "kind": "odcloud", "label": "사업현황 API"},
    "filedata_fac": {"dir": "komipo_filedata_15121562", "kind": "odcloud", "label": "설비현황 API"},
    "solargen": {"dir": "komipo_solar_regional", "kind": "solargen", "label": "일별 실적 API"},
    "realtime": {"dir": "komipo_renewable_generation", "kind": "renew", "label": "실시간 API"},
    "resultplant": {"dir": "komipo_actual", "kind": "resultplant", "label": "발전실적조회 API"},
}


def default_scopes(period_start, period_end):
    """분석에 필요한 수집 범위. 기간은 00 설비마스터 전체 기간을 넣는다."""
    ms = months(period_start, period_end)
    keys = {
        "filedata_gen": ["20231231", "20241231", "20250831", "20260831"],
        "filedata_biz": ["20221031", "20231031", "20241021", "20250830"],
        "filedata_fac": ["20230828", "20231231", "20250131", "20260331"],
        "solargen": [(u, m) for u in sorted(SG_UNIT) for m in ms],
        "realtime": [(st, m) for st in ("8509", "9180") for m in ms],
        "resultplant": [(ms[0], ms[-1])],
    }
    return {s: {"source": s, "kind": SOURCES[s]["kind"], "keys": k} for s, k in keys.items()}


def entry_key(kind, file_tag):
    """manifest의 file 값(확장자 없음)에서 요청 키를 얻는다."""
    p = file_tag.split("_")
    if kind == "odcloud":  # gen_20260831_p01
        return p[1]
    if kind == "renew":  # renew_8509_202311_p01
        return (p[1], p[2])
    if kind == "solargen":  # solargen_85E1_001_202311
        return (f"{p[1]}:{p[2]}", p[3])
    if kind == "resultplant":  # resultPlant_202311_202608
        return (p[1], p[2])
    raise ValueError(kind)


def key_text(key):
    return key if isinstance(key, str) else ":".join(key)


def run_time_kst(run_id):
    t = datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC) + timedelta(hours=9)
    return t.strftime("%Y-%m-%d %H:%M KST")


def _check_cell(run_path, kind, entries):
    ext = "json" if kind == "odcloud" else "xml"
    files, items, totals, codes, msgs = [], 0, set(), set(), set()
    for e in sorted(entries, key=lambda x: x.get("file", "")):
        if e.get("http_status") is None:
            return {"state": "failed", "reason": f"통신 실패({e.get('status', '기록 없음')})"}
        if e["http_status"] != 200:
            return {"state": "failed", "reason": f"HTTP {e['http_status']}"}
        f = run_path / f"{e['file']}.{ext}"
        if not f.exists():
            return {"state": "failed", "reason": f"응답 파일 없음({f.name})"}
        content = f.read_bytes()
        if e.get("raw_sha256") and hashlib.sha256(content).hexdigest() != e["raw_sha256"]:
            return {"state": "failed", "reason": f"응답 파일 해시 불일치({f.name})"}
        if kind == "odcloud":
            try:
                d = json.loads(content)
                rows = d["data"]
                totals.add(int(d["totalCount"]))
            except (ValueError, KeyError, TypeError):
                return {"state": "failed", "reason": f"응답 구조 이상({f.name})"}
            items += len(rows)
            codes.add("00")
        else:
            try:
                root = ET.fromstring(content)
            except ET.ParseError:
                return {"state": "failed", "reason": f"XML 아님({f.name})"}
            code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
            msgs.add((root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or "").strip())
            codes.add(code or "없음")
            items += len(root.findall(".//item"))
            tc = (root.findtext(".//totalCount") or "").strip()
            totals.add(int(tc) if tc.isdigit() else None)
        files.append(f)
    if len(codes) != 1:
        return {"state": "failed", "reason": f"페이지별 응답코드 다름({sorted(codes)})"}
    code = codes.pop()
    msg = "/".join(sorted(m for m in msgs if m))
    if code == "00":
        if len(totals) != 1 or None in totals:
            return {"state": "failed", "reason": "totalCount 확인 불가"}
        total = totals.pop()
        if items != total:
            return {"state": "failed", "reason": f"페이지 누적 {items}건 ≠ totalCount {total}"}
        return {"state": "ok", "code": code, "msg": msg, "files": files, "items": items}
    if code in CELL_CODES:
        return {"state": CELL_CODES[code], "code": code, "msg": msg, "files": files, "items": 0}
    return {"state": "failed", "reason": f"응답코드 {code} {msg}".strip()}


def validate_collection_run(run_path, required_scope):
    """수집본 하나를 검증. 반환: usable, reasons, run_id, collected_at, scope(필요·충족 요청 수), cells(요청별 상태·파일)."""
    run_path = Path(run_path)
    kind = required_scope["kind"]
    res = {
        "source": required_scope["source"],
        "run_id": run_path.name,
        "path": run_path,
        "usable": False,
        "reasons": [],
        "collected_at": None,
        "scope": {"required": len(required_scope["keys"]), "covered": 0},
        "cells": {},
    }
    if not RUN_ID_RE.match(run_path.name):
        res["reasons"].append("수집 폴더 이름 형식(YYYYMMDDTHHMMSSZ)이 아님")
        return res
    mpath = run_path / "manifest.json"
    if not mpath.exists():
        res["reasons"].append("manifest.json 없음")
        return res
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except ValueError:
        res["reasons"].append("manifest.json 읽기 실패")
        return res
    by_key = defaultdict(list)
    for e in manifest:
        try:
            by_key[entry_key(kind, e["file"])].append(e)
        except (KeyError, IndexError, ValueError):
            res["reasons"].append(f"manifest 항목 해석 실패({e.get('file')})")
    times = sorted(e["collected_at"] for e in manifest if e.get("collected_at"))
    res["collected_at"] = times[-1] if times else None
    for key in required_scope["keys"]:
        if key not in by_key:
            res["reasons"].append(f"{key_text(key)}: 요청 기록 없음")
            continue
        cell = _check_cell(run_path, kind, by_key[key])
        if cell["state"] == "failed":
            res["reasons"].append(f"{key_text(key)}: {cell['reason']}")
        else:
            res["cells"][key] = cell
    res["scope"]["covered"] = len(res["cells"])
    res["usable"] = not res["reasons"]
    return res


def select_valid_run(raw_root, required_scope):
    """가장 최근의 정상 수집본을 고른다.
    status: ok(최신이 정상) / fallback(최신 재점검 실패, 과거 정상본 사용) / unavailable(정상본 없음)"""
    src = SOURCES[required_scope["source"]]
    base = Path(raw_root) / src["dir"]
    cands = (
        sorted(
            (p for p in base.iterdir() if p.is_dir() and RUN_ID_RE.match(p.name)), key=lambda p: p.name, reverse=True
        )
        if base.exists()
        else []
    )
    checked, selected = [], None
    for p in cands:
        v = validate_collection_run(p, required_scope)
        checked.append(v)
        if v["usable"]:
            selected = v
            break
    latest = checked[0] if checked else None
    status = "unavailable" if selected is None else ("ok" if selected is latest else "fallback")
    return {
        "source": required_scope["source"],
        "label": src["label"],
        "status": status,
        "selected": selected,
        "latest_run_id": latest["run_id"] if latest else None,
        "latest_reasons": (latest["reasons"] if latest else ["수집본 없음"])[:10],
        "skipped": [{"run_id": v["run_id"], "reasons": v["reasons"][:5]} for v in checked if not v["usable"]],
    }


def request_summary(sel):
    """선택된 수집본의 요청 칸 집계와 부분 확인 여부. 상태값(ok/fallback/unavailable)과 별개로 함께 표시한다."""
    s = sel["selected"]
    if s is None:
        return {
            "required": None,
            "recorded": None,
            "ok": 0,
            "api_error": 0,
            "no_data": 0,
            "partial": None,
            "coverage_label": "확인 불가(정상 수집본 없음)",
        }
    n = _count_states(s)
    partial = n.get("api_error", 0) > 0
    return {
        "required": s["scope"]["required"],
        "recorded": s["scope"]["covered"],
        "ok": n.get("ok", 0),
        "api_error": n.get("api_error", 0),
        "no_data": n.get("no_data", 0),
        "partial": partial,
        "coverage_label": "부분 확인 가능" if partial else "전체 확인 가능",
    }


def selection_summary(sel):
    s = sel["selected"]
    return {
        "label": sel["label"],
        "status": sel["status"],
        "run_id": s["run_id"] if s else None,
        "collected_at": s["collected_at"] if s else None,
        "requests": request_summary(sel),
        "latest_run_id": sel["latest_run_id"],
        "latest_reasons": sel["latest_reasons"] if sel["status"] != "ok" else [],
        "skipped_runs": sel["skipped"],
    }


def _count_states(run):
    out = defaultdict(int)
    for c in run["cells"].values():
        out[c["state"]] += 1
    return out
