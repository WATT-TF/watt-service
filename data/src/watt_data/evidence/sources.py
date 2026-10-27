"""출처별 설비 이름 대응표와, 검증을 통과한 수집본의 응답 파일만 읽는 함수."""

import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

# 원본 설비명 → 설비ID (00_설비마스터 발전설비명_원본)
NAME = {
    "보령화력태양광#1": "BR-PV01",
    "보령 #3태양광": "BR-PV03",
    "보령화력태양광#4": "BR-PV04",
    "보령화력수상태양광": "BR-PV05",
    "보령에너지월드태양광": "BR-PV06",
    "보령순수드림센터태양광": "BR-PV07",
    "신보령화력태양광": "SB-PV01",
    "신보령화력 태양광 #2 발전소": "SB-PV02",
}
# 원본 _20231231 버전은 설비명이 다름. 신보령태양광(4,038kW)은 SB-PV01+SB-PV02 합산
SB_PAIR = "SB-PV01+SB-PV02"
NAME_2023 = {
    "보령태양광1호기": "BR-PV01",
    "보령태양광3호기": "BR-PV03",
    "보령태양광4호기": "BR-PV04",
    "보령수상태양광": "BR-PV05",
    "신보령태양광": SB_PAIR,
}
# 실시간 API(renewEnergy) 설비명(공백 제거) → 설비ID. 01과 다른 계열이라 근거로 쓰지 않음
RT_NAME = {
    ("8509", "태양광1호기"): "BR-PV01",
    ("8509", "태양광3호기"): "BR-PV03",
    ("8509", "태양광4호기"): "BR-PV04",
    ("8509", "수상태양광"): "BR-PV05",
    ("8509", "에너지월드1호기"): "BR-PV06",
    ("8509", "순수드림센터1호기"): "BR-PV07",
    ("9180", "태양광1호기"): "SB-PV01",
    ("9180", "신보령태양광2호기"): "SB-PV02",
}
# 발전실적조회 발전소 → 설비ID 묶음 (월합계 일치로 확인)
PLANT = {
    "보령태양광": ["BR-PV01", "BR-PV03", "BR-PV04"],
    "보령수상태양광": ["BR-PV05"],
    "신보령태양광": ["SB-PV01", "SB-PV02"],
}
# 일별 실적 API(solarGen) 발전소코드:호기코드 → 설비ID (일합계가 01과 소수 3자리까지 일치)
SG_UNIT = {
    "85E1:001": "BR-PV01",
    "85E1:003": "BR-PV03",
    "85E1:004": "BR-PV04",
    "85E3:001": "BR-PV05",
    "A801:001": "SB-PV01",
    "A801:002": "SB-PV02",
}
# 원본 파일데이터(15004239) 버전별 적용 범위. confirmed=True만 확정 범위로 쓴다.
# 데이터셋 페이지에는 최신 버전의 기간만 적혀 있고 이전 버전은 기간이 없다(2026-10-21 확인).
_PROVISIONAL = "종료일은 버전명 기준일로 둔 임시 설정, 시작일 미기재"
FILEDATA_GEN_SCOPE = {
    "20260831": {
        "start": "2023-11-01",
        "end": "2026-08-31",
        "confirmed": True,
        "basis": "데이터셋 메타데이터 설명(2023년 11월~2026년 8월)",
    },
    "20250831": {"start": None, "end": "2025-08-31", "confirmed": False, "basis": _PROVISIONAL},
    "20241231": {"start": None, "end": "2024-12-31", "confirmed": False, "basis": _PROVISIONAL},
    "20231231": {"start": None, "end": "2023-12-31", "confirmed": False, "basis": _PROVISIONAL},
}

# 사업현황·설비현황 설비명 → 설비ID
BIZ_NAME = {
    "보령 #1 태양광": "BR-PV01",
    "보령 #3 태양광": "BR-PV03",
    "보령 #4 태양광": "BR-PV04",
    "보령 수상태양광": "BR-PV05",
    "신보령 태양광": "SB-PV01",
    "신보령 #2 태양광": "SB-PV02",
}
FAC_NAME = {
    "보령태양광#1": "BR-PV01",
    "보령태양광#3": "BR-PV03",
    "보령태양광#4": "BR-PV04",
    "보령수상태양광": "BR-PV05",
    "신보령태양광#1": "SB-PV01",
    "신보령태양광#2": "SB-PV02",
}


def _xml_items(path):
    return [{c.tag: (c.text or "").strip() for c in it} for it in ET.parse(path).getroot().iter("item")]


def odcloud_rows(run):
    """검증된 파일데이터 수집본 → {버전: [행]}"""
    out = {}
    for ver, cell in sorted(run["cells"].items()):
        rows = []
        for f in cell["files"]:
            rows += json.loads(f.read_text(encoding="utf-8"))["data"]
        out[ver] = rows
    return out


def solargen_items(run):
    """검증된 일별 실적 수집본 → ({호기: {일자: item}}, 중복 행 수, 시간합≠일합계 호기별 건수)"""
    from decimal import Decimal

    sg, dup, bad = defaultdict(dict), 0, Counter()
    for (unit, ym), cell in sorted(run["cells"].items()):
        if cell["state"] != "ok":
            continue
        for f in cell["files"]:
            for d in _xml_items(f):
                u = f"{d['ipptGrp']}:{d['grp']}"
                if d["dgenYmd"] in sg[u]:
                    dup += 1
                sg[u][d["dgenYmd"]] = d
                if sum(Decimal(d[f"q{i:02d}"] or "0") for i in range(1, 25)) != Decimal(d["qsum"] or "0"):
                    bad[u] += 1
    return sg, dup, bad


def realtime_hourly(run):
    """검증된 실시간 수집본 → ({(설비ID, 'YYYY-MM-DD HH'): kWh}, 겹침 중복 시간 수, 값 충돌 목록)"""
    hourly, conflicts, dup = {}, [], 0
    for (st, ym), cell in sorted(run["cells"].items()):
        if cell["state"] != "ok":
            continue
        for f in cell["files"]:
            for d in _xml_items(f):
                fid = RT_NAME.get((st, d["unitterm"].replace(" ", "")))
                if not fid:
                    continue
                k = (fid, d["gathdtm"][:13])
                v = int(d["daypower"])
                if k in hourly:
                    dup += 1
                    if hourly[k] != v:
                        conflicts.append((k, hourly[k], v))
                    continue
                hourly[k] = v
    return hourly, dup, conflicts


def resultplant_items(run):
    items = []
    for key, cell in sorted(run["cells"].items()):
        for f in cell["files"]:
            items += _xml_items(f)
    return items
