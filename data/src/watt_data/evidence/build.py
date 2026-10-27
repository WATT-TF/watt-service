"""설비 대응표·설비-일 근거표·용량 이력표·이상 알림 생성. Python 표준 라이브러리만 사용.

순서: 수집본 검증·선택(watt_data.evidence.runs) → 누락 날짜 계산(watt_data.evidence.provided) →
출처별 존재 판정과 문장(watt_data.evidence.presence). 근거_요약과 알림 비교근거는 같은 문장 함수를 쓴다.
평가용 데이터(00~04)는 읽기만 하고 바꾸지 않는다. 실시간 API는 01과 다른 계열이라 쓰지 않는다.
문장에는 관측된 사실과 비교 근거만 적고 원인은 판정하지 않는다.
"""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from watt_data.evidence.presence import (
    EvidenceSources,
    limitation_notes,
    num,
    render_evidence_sentence,
    short_status,
)
from watt_data.evidence.provided import (
    find_missing_days,
    load_master,
    load_provided_daily,
    number,
    provided_state,
)
from watt_data.evidence.runs import (
    default_scopes,
    request_summary,
    run_time_kst,
    select_valid_run,
    selection_summary,
)
from watt_data.evidence.sources import (
    BIZ_NAME,
    FAC_NAME,
    NAME_2023,
    PLANT,
    RT_NAME,
    SB_PAIR,
    SG_UNIT,
    odcloud_rows,
)

HERE = Path(__file__).resolve().parents[3] / "evidence"  # data/evidence (결과물 위치)
ROOT = Path(__file__).resolve().parents[4]  # 저장소 루트
RAW = ROOT / "collector/data/raw"
RT_NOTE = {"BR-PV05": "2024-08부터 '수상 태양광' 표기"}
MISMATCH = ("1,000배", "다름", "API 0")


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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, help="'교육생 PoC용 자료' 폴더")
    p.add_argument("--raw", type=Path, default=RAW, help="API 수집 원본 폴더")
    p.add_argument("--output", type=Path, default=HERE / "results")
    a = p.parse_args()
    src, out = Path(a.input), a.output
    out.mkdir(parents=True, exist_ok=True)

    # ---------- 평가용 데이터 (읽기 전용, 중복·날짜 검사) ----------
    master = load_master(src / "00_설비마스터.csv")
    f01 = load_provided_daily(src / "01_보령태양광_발전량_일별.csv")
    fids = sorted(master)
    span = (min(m["기간시작"] for m in master.values()), max(m["기간종료"] for m in master.values()))
    disp = {
        fid: m["발전설비명_원본"] if m["사업현황_사업명"].startswith("(") else m["사업현황_사업명"]
        for fid, m in master.items()
    }
    label = lambda fid: f"{disp[fid]}({fid})"

    # ---------- 수집본 검증·선택과 출처별 판정 ----------
    ES = EvidenceSources(a.raw, f01, span)
    scopes = default_scopes(*span)
    sel_biz = select_valid_run(a.raw, scopes["filedata_biz"])
    sel_fac = select_valid_run(a.raw, scopes["filedata_fac"])
    biz = odcloud_rows(sel_biz["selected"]) if sel_biz["selected"] else {}
    fac = odcloud_rows(sel_fac["selected"]) if sel_fac["selected"] else {}
    sels = {
        "filedata_gen": ES.selection["filedata_gen"],
        "solargen": ES.selection["solargen"],
        "filedata_biz": sel_biz,
        "filedata_fac": sel_fac,
    }
    generated_at = datetime.now(UTC)
    h = hashlib.sha256()
    inputs = {}
    for f in ("00_설비마스터.csv", "01_보령태양광_발전량_일별.csv"):
        digest = hashlib.sha256((src / f).read_bytes())
        inputs[f] = {"path": str((src / f).resolve()), "sha256": digest.hexdigest()}
        h.update(digest.digest())
    h.update(
        json.dumps(
            {k: v["selected"]["run_id"] if v["selected"] else None for k, v in sels.items()}, sort_keys=True
        ).encode()
    )
    h.update(json.dumps(ES.scope, sort_keys=True, ensure_ascii=False).encode())
    build_id = f"{generated_at.strftime('%Y%m%dT%H%M%SZ')}-{h.hexdigest()[:8]}"
    missing = find_missing_days(master, f01)
    keys = sorted(set(f01) | missing)
    comps = {k: ES.compare(*k) for k in keys}
    vers = [c["version"] for c in comps[keys[0]] if c["family"] == ES.A]

    def run_note(sel):
        s = sel["selected"]
        if s is None:
            return f"{sel['label']}: 정상 수집본 없음"
        note = f"{sel['label']}: {s['run_id']}({run_time_kst(s['run_id'])})"
        rq = request_summary(sel)
        if rq["partial"]:
            note += f" — 부분 확인 가능({rq['required']}칸 중 {rq['api_error']}칸 확인 불가)"
        return note + (f" — 최신 재점검 실패({sel['latest_run_id']})" if sel["status"] == "fallback" else "")

    basis_of = lambda srcs: " / ".join(run_note(sels[k]) for k in srcs)

    # ---------- ① 설비 대응표 ----------
    inv = lambda m: {v: k for k, v in m.items()}
    n23, nbiz, nfac, unit_of = inv(NAME_2023), inv(BIZ_NAME), inv(FAC_NAME), inv(SG_UNIT)
    rt_names = defaultdict(list)
    for (st, nm), fid in RT_NAME.items():
        rt_names[fid].append(f"{st}:{nm}")
    cross = []
    for fid in fids:
        v23 = [comps[(fid, d)] for d in (k[1] for k in keys if k[0] == fid)]
        c23 = [c for cs in v23 for c in cs if c["version"] == "20231231" and c["api_state"] == "값 있음"]
        if fid in ("SB-PV01", "SB-PV02"):
            n23_name = f"{n23[SB_PAIR]} (SB-PV01+02 합산)"
        else:
            n23_name = n23.get(fid, "(없음)")
        m23 = (
            f"{'합산 ' if fid.startswith('SB') else ''}{sum(c['match'] == '일치' for c in c23)}/{len(c23)}일 일치"
            if c23
            else ""
        )
        csg = [c for cs in v23 for c in cs if c["family"] == ES.D and c["api_state"] == "값 있음" and c["match"]]
        any_item = next(iter(ES.sg.get(fid, {}).values()), None)
        plant = next((k for k, ids in PLANT.items() if fid in ids), None)
        cross.append(
            [
                fid,
                disp[fid],
                master[fid]["발전설비명_원본"],
                master[fid]["사업현황_사업명"],
                n23_name,
                m23,
                unit_of.get(fid, "(없음)"),
                any_item["ncodR"] if any_item else "",
                f"{sum(c['match'] == '일치' for c in csg)}/{len(csg)}일 일치" if csg else "",
                f"{plant} ({'+'.join(PLANT[plant])} 묶음)" if plant else "(없음)",
                nbiz.get(fid, "(없음)"),
                nfac.get(fid, "(없음)"),
                " / ".join(rt_names[fid]) + (f" ({RT_NOTE[fid]})" if fid in RT_NOTE else ""),
                "실시간 API는 이름 기준 대응만(값이 01과 달라 근거로 쓰지 않음)",
            ]
        )
    write_csv(
        out / "facility_crosswalk.csv",
        [
            "설비ID",
            "표시명",
            "발전설비명_원본(00·01·원본API)",
            "사업현황_사업명(00)",
            "원본API_20231231_설비명",
            "원본API_20231231_대응근거",
            "일별실적API_코드(발전소:호기)",
            "일별실적API_발전소명",
            "일별실적API_대응근거",
            "발전실적조회_발전소",
            "사업현황API_사업명",
            "설비현황API_설비명",
            "실시간API_본부:설비명",
            "비고",
        ],
        cross,
    )

    # ---------- ② 설비-일 근거표 ----------
    prev_cap, cap_change = {}, {}
    for fid, d in sorted(f01):
        c = number(f01[(fid, d)]["설비용량_kW"])
        if fid in prev_cap and prev_cap[fid] != c:
            cap_change[(fid, d)] = (prev_cap[fid], c)
        prev_cap[fid] = c
    ev, notes_n, jl = [], 0, []
    for key in keys:
        fid, d = key
        r, cs = f01.get(key), comps[key]
        st01 = provided_state(r)
        flagged = (
            st01 != "값 있음"
            or (r and r["단위보정"].startswith("Y"))
            or key in cap_change
            or any(c["match"] in MISMATCH or c["capacity_match"] is False for c in cs)
        )
        summary = ""
        if flagged:
            pre = []
            if st01 == "0값":
                pre.append("01 발전량 0")
            if st01 == "값 결측":
                pre.append("01 발전량 값 비어 있음")
            if r and r["단위보정"].startswith("Y"):
                pre.append("원본 1,000배 → ÷1,000 보정값 사용")
            if key in cap_change:
                o, n = cap_change[key]
                pre.append(f"설비용량 기록값 {num(o)} → {num(n)} kW")
            summary = ". ".join(pre + [render_evidence_sentence(cs)]).strip()
            notes_n += 1
        dsg = cs[-1]
        ev.append(
            [
                fid,
                d,
                st01,
                r["발전량_kWh"] if r else "",
                r["발전량_원본_kWh"] if r else "",
                r["설비용량_kW"] if r else "",
                r["단위보정"] if r else "",
                r["발전량_이상플래그"] if r else "",
                f"{plain(cap_change[key][0])}→{plain(cap_change[key][1])}" if key in cap_change else "",
                *[short_status(c) for c in cs if c["family"] == ES.A],
                plain(dsg["api_value"]) if dsg["api_value"] is not None else "",
                dsg["api_hours_nonzero"] if dsg["api_hours_nonzero"] is not None else "",
                short_status(dsg),
                summary,
            ]
        )
        jl.append(
            {
                "build_id": build_id,
                "facility_id": fid,
                "date": d,
                "provided": {
                    "status": st01,
                    "generation_kwh": jnum(number(r["발전량_kWh"])) if r else None,
                    "raw_generation": jnum(number(r["발전량_원본_kWh"])) if r else None,
                    "capacity_kw": jnum(number(r["설비용량_kW"])) if r else None,
                    "unit_corrected": r["단위보정"].startswith("Y") if r else None,
                    "anomaly_flag": (r["발전량_이상플래그"] or None) if r else None,
                    "capacity_change": {"from_kw": jnum(cap_change[key][0]), "to_kw": jnum(cap_change[key][1])}
                    if key in cap_change
                    else None,
                },
                "filedata_api": [
                    {
                        "version": c["version"],
                        "combined": c["label_suffix"].strip("()") or None,
                        "status": c["api_state"],
                        "status_text": short_status(c),
                        "generation_raw": jnum(c["api_value"]),
                        "capacity_kw": jnum(c["api_capacity"]),
                        "match": c["match"],
                        "capacity_match": c["capacity_match"],
                        "comparable": c["comparable"],
                        "unavailable_reason": c["unavailable_reason"],
                        "scope": c["scope"],
                        "run_id": c["run_id"],
                        "collected_at": c["collected_at"],
                        "fallback": c["fallback"],
                    }
                    for c in cs
                    if c["family"] == ES.A
                ],
                "solar_api": {
                    "status": dsg["api_state"],
                    "status_text": short_status(dsg),
                    "generation_kwh": jnum(dsg["api_value"]),
                    "nonzero_hours": dsg["api_hours_nonzero"],
                    "match": dsg["match"],
                    "comparable": dsg["comparable"],
                    "code": dsg["code"],
                    "unavailable_reason": dsg["unavailable_reason"],
                    "run_id": dsg["run_id"],
                    "collected_at": dsg["collected_at"],
                    "fallback": dsg["fallback"],
                },
                "evidence_text": render_evidence_sentence(cs),
                "summary_text": summary or None,
            }
        )
    with open(out / "gen_evidence_daily.jsonl", "w", encoding="utf-8") as f:
        for rec in jl:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    write_csv(
        out / "gen_evidence_daily.csv",
        [
            "설비ID",
            "일자",
            "01_상태",
            "01_발전량_kWh",
            "01_발전량_원본_kWh",
            "01_설비용량_kW",
            "01_단위보정",
            "01_이상플래그",
            "용량변경",
        ]
        + [f"원본API_{v}(제공원본 대비)" for v in vers]
        + ["일별실적_일합계_kWh", "일별실적_0아닌시간수", "일별실적_상태", "근거_요약"],
        ev,
    )

    # ---------- ③ 용량 이력표 ----------
    caprows = []

    def segments(cap_map):
        seg = defaultdict(list)
        for (fid, d), cap in cap_map.items():
            seg[(fid, cap)].append(d)
        return [
            (fid, cap, min(ds), max(ds), len(ds))
            for (fid, cap), ds in sorted(seg.items(), key=lambda t: (t[0][0], min(t[1])))
        ]

    newest = max(ES.V) if ES.V else ""
    for fid, cap, s, e, n in segments({k: number(r["설비용량_kW"]) for k, r in f01.items()}):
        caprows.append(
            [fid, f"01 (발전량 원본 _{newest} 기록값)", newest, plain(cap), s, e, n, "kW", "이용률 계산 기준"]
        )
    for v in sorted(ES.V, reverse=True):
        if v != newest:
            for fid, cap, s, e, n in segments({k: x[0] for k, x in ES.V[v].items() if k[1] >= span[0]}):
                caprows.append(
                    [
                        fid,
                        "원본 파일데이터 API",
                        v,
                        plain(cap),
                        s,
                        e,
                        n,
                        "kW",
                        "기록 이력(참고)" + (" — 합산 기록" if fid == SB_PAIR else ""),
                    ]
                )
    for v in sorted(biz):
        for row in biz[v]:
            fid = BIZ_NAME.get(row.get("사업명"))
            if fid and row.get("용량") is not None:
                caprows.append(
                    [fid, "사업현황 API", v, plain(Decimal(str(row["용량"]))), "", "", "", "kW", "참고(버전 시점 기록)"]
                )
    for v in sorted(fac):
        for row in fac[v]:
            fid = FAC_NAME.get(row.get("설비"))
            if fid:
                caprows.append(
                    [
                        fid,
                        "설비현황 API",
                        v,
                        plain(Decimal(str(row["설비용량(MW)"])) * 1000),
                        "",
                        "",
                        "",
                        "MW (0.1 단위 반올림)" if v == "20230828" else "MW",
                        "참고(버전 시점 기록)",
                    ]
                )
    for fid in fids:
        caprows.append(
            [
                fid,
                "00 설비마스터 설비용량_kW",
                "",
                plain(Decimal(master[fid]["설비용량_kW"])),
                "",
                "",
                "",
                "kW",
                f"최신값만 — 날짜별 계산에 쓰지 않음 (변경이력: {master[fid]['설비용량_변경이력']})",
            ]
        )
    caprows.sort(key=lambda r: (r[0], not r[1].startswith("01"), r[1], r[2], r[4]))
    write_csv(
        out / "capacity_history.csv",
        ["설비ID", "출처", "버전", "설비용량_kW", "적용_시작", "적용_종료", "일수", "원래_단위", "용도"],
        caprows,
    )

    # ---------- ④ 이상 알림 ----------
    alerts = []

    GEN_SRC = ["filedata_gen", "solargen"]

    def add(code, kind, level, fid, ds, fact, evidence, action, limits, srcs=GEN_SRC):
        alerts.append(
            {
                "알림ID": f"{code}-{fid}-{ds[0]}",
                "build_id": build_id,
                "유형코드": code,
                "유형": kind,
                "구분": level,
                "설비ID": fid,
                "설비명": disp.get(fid, fid),
                "시작": ds[0],
                "종료": ds[-1],
                "일수": len(ds),
                "해당일자": list(ds),
                "관측사실": fact,
                "비교근거": evidence,
                "다음행동": action,
                "원인판정": "하지 않음",
                "한계": limits,
                "근거_출처키": srcs,
                "근거_수집본": basis_of(srcs),
            }
        )

    def group_comps(fid, ds):
        return [c for d in ds for c in comps[(fid, d)]]

    def caution(cs):
        """판정 결과에 따라 다음 행동에 붙일 문장."""
        out_ = []
        if any(
            c["provided_state"] in ("행 없음", "값 결측") and c["api_state"] == "값 있음" and c["api_value"] > 0
            for c in cs
        ):
            out_.append("API에서 값이 확인되어 근거로만 기록합니다(평가용 01은 바꾸지 않음).")
        if any(c["api_state"] in ("수집 미완료", "API 오류 응답", "범위 미확정") for c in cs):
            out_.append("확인하지 못한 출처가 있어 원천 행 유무를 단정하지 않습니다.")
        if any(c["fallback"] for c in cs):
            out_.append("최신 재점검이 실패해 과거 수집본 기준입니다. 재수집 후 다시 확인합니다.")
        return " ".join(out_)

    for fid in fids:
        for ds in runs_of(sorted(d for f, d in missing if f == fid)):
            cs = group_comps(fid, ds)
            add(
                "MISSING_ROW",
                "발전량 행 누락",
                "확인 요청",
                fid,
                ds,
                f"{label(fid)}의 {period(ds[0], ds[-1])} 발전량 행이 제공 데이터에 없습니다({len(ds)}일).",
                render_evidence_sentence(cs),
                " ".join(
                    x
                    for x in [
                        "제공 데이터는 수정하지 않고 행 없음으로 유지합니다(보간·0 채우기 없음).",
                        caution(cs),
                        "원인은 데이터로 확인되지 않아 담당자 확인을 요청합니다.",
                    ]
                    if x
                ),
                limitation_notes(cs),
            )
    for fid in fids:
        zero = sorted(d for (f, d), r in f01.items() if f == fid and number(r["발전량_kWh"]) == 0)
        for ds in runs_of(zero):
            cs = group_comps(fid, ds)
            add(
                "ZERO_GEN",
                "발전량 0 기록",
                "확인 요청",
                fid,
                ds,
                f"{label(fid)}의 {period(ds[0], ds[-1])} 발전량이 0 kWh로 기록되어 있습니다({len(ds)}일).",
                render_evidence_sentence(cs),
                " ".join(
                    x
                    for x in [
                        "평가 데이터의 0 값을 그대로 사용합니다(data_caveats: ZERO_OR_MISSING_DAYS).",
                        caution(cs),
                        "필요하면 담당자에게 확인합니다.",
                    ]
                    if x
                ),
                limitation_notes(cs),
            )
    for fid in fids:
        diff = sorted(
            d
            for (f, d), cs in comps.items()
            if f == fid and cs[-1]["match"] in ("API 0", "다름") and cs[-1]["provided_state"] == "값 있음"
        )
        for ds in runs_of(diff):
            cs = group_comps(fid, ds)
            add(
                "SOURCE_MISMATCH",
                "일별 실적 API와 값 다름",
                "확인 요청",
                fid,
                ds,
                f"{label(fid)}의 {period(ds[0], ds[-1])} 발전량이 01과 일별 실적 API에서 다릅니다({len(ds)}일).",
                render_evidence_sentence(cs),
                " ".join(
                    x
                    for x in ["평가 데이터는 01 값을 유지합니다.", caution(cs), "필요하면 담당자에게 확인합니다."]
                    if x
                ),
                limitation_notes(cs),
            )
    for (fid, d), (o, n) in sorted(cap_change.items()):
        refs = []
        bz = [(v, row) for v in sorted(biz) for row in biz[v] if BIZ_NAME.get(row.get("사업명")) == fid]
        if bz:
            refs.append(f"사업현황 API {num(Decimal(str(bz[-1][1]['용량'])))} kW(_{bz[-1][0]})")
        elif sel_biz["selected"] is None:
            refs.append("사업현황 API 정상 수집본 없음")
        fc = [(v, row) for v in sorted(fac) for row in fac[v] if FAC_NAME.get(row.get("설비")) == fid]
        if fc:
            refs.append(f"설비현황 API {num(Decimal(str(fc[-1][1]['설비용량(MW)'])) * 1000)} kW(_{fc[-1][0]})")
        elif sel_fac["selected"] is None:
            refs.append("설비현황 API 정상 수집본 없음")
        old23 = sorted({x[0] for k, x in ES.V.get("20231231", {}).items() if k[0] == fid and k[1] >= span[0]})
        if old23 and old23 != [o]:
            refs.append(f"원본 _20231231 버전은 {span[0][:7]}~2023-12를 {'·'.join(num(c) for c in old23)} kW로 기록")
        add(
            "CAPACITY_CHANGE",
            "설비용량 기록값 변경",
            "정보",
            fid,
            [d],
            f"{label(fid)}의 설비용량이 {num(o)} → {num(n)} kW로 기록되어 있으며({d}부터), 각 날짜의 용량을 적용해 이용률을 계산했습니다.",
            ("참고 기록값: " + ", ".join(refs) + ".") if refs else "",
            "추가 조치 없음. 변경 자체를 오류나 운영 이상으로 판정하지 않으며 변경 이유는 조사하지 않습니다.",
            [
                "변경 이유는 조사하지 않으며 변경 자체를 오류나 운영 이상으로 판정하지 않음",
                "사업현황·설비현황 기록값은 참고값이며 이용률 계산에 쓰지 않음",
            ],
            ["filedata_gen", "filedata_biz", "filedata_fac"],
        )
    for fid in fids:
        ds = sorted(d for (f, d), r in f01.items() if f == fid and r["단위보정"].startswith("Y"))
        if not ds:
            continue
        dsg = [comps[(fid, d)][-1] for d in ds]
        same = sum(c["match"] == "일치" for c in dsg)
        other = defaultdict(int)
        for c in dsg:
            if c["match"] != "일치":
                other[short_status(c)] += 1
        ev_txt = f"일별 실적 API가 같은 기간을 kWh로 제공하며 보정값과 {same}/{len(ds)}일 일치합니다."
        if other:
            ev_txt += " 그 외: " + ", ".join(f"{k} {v}일" for k, v in sorted(other.items())) + "."
        for v in vers:
            ms = sorted(
                {
                    c["day"][:7]
                    for (f, _), cs in comps.items()
                    if f == fid
                    for c in cs
                    if c["version"] == v and c["family"] == ES.A and c["match"] == "1,000배" and c["day"] > ds[-1]
                }
            )
            if ms:
                ev_txt += f" 원본 _{v} 버전은 {ms[0]}~{ms[-1]}도 1,000배 값이었고 _{newest}에서 바뀌었습니다."
        add(
            "UNIT_CORRECTED",
            "단위 보정 구간",
            "정보",
            fid,
            ds,
            f"{label(fid)}의 {period(ds[0], ds[-1])} 원본 발전량은 1,000배 값으로 기록되어 ÷1,000 보정값(01)을 사용합니다({len(ds)}일).",
            ev_txt + (f" ({caution(dsg)})" if caution(dsg) else ""),
            f"원본에서 다시 만들 때 _{newest} 버전을 고정하고 보정을 두 번 적용하지 않습니다(data_caveats: UNIT_CORRECTED_2025H1).",
            limitation_notes(dsg),
        )

    order = {"MISSING_ROW": 0, "ZERO_GEN": 1, "SOURCE_MISMATCH": 2, "CAPACITY_CHANGE": 3, "UNIT_CORRECTED": 4}
    alerts.sort(key=lambda x: (order[x["유형코드"]], x["설비ID"], x["시작"]))
    cols = [c for c in (alerts[0].keys() if alerts else []) if c != "해당일자"]
    write_csv(
        out / "alerts.csv", cols, [[" / ".join(x[c]) if isinstance(x[c], list) else x[c] for c in cols] for x in alerts]
    )
    (out / "alerts.json").write_text(json.dumps(alerts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    info = {
        "build_id": build_id,
        "generated_at": generated_at.isoformat(),
        "inputs": inputs,
        "files": {"alerts": "alerts.json", "daily": "gen_evidence_daily.jsonl", "crosswalk": "facility_crosswalk.csv"},
        "collection_runs": {k: selection_summary(s) for k, s in sels.items()},
        "filedata_gen_scope": ES.scope,
        "filedata_gen_scope_warnings": ES.scope_warnings,
        "missing_days": [f"{f} {d}" for f, d in sorted(missing)],
        "facility_crosswalk_rows": len(cross),
        "gen_evidence_daily_rows": len(ev),
        "evidence_rows_with_note": notes_n,
        "capacity_history_rows": len(caprows),
        "alerts": {c: sum(x["유형코드"] == c for x in alerts) for c in order},
    }
    (out / "build_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in info.items() if k != "collection_runs"}, ensure_ascii=False, indent=2))
    for k, s in info["collection_runs"].items():
        print(f"{k}: {s['status']} {s['run_id']} {s['requests']['coverage_label']} {s['requests']}")


if __name__ == "__main__":
    main()
