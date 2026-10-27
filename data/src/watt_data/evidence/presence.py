"""출처별 존재 판정(compare_source_presence)과 근거 문장(render_evidence_sentence).

판정을 먼저 하고 문장은 판정 결과로만 만든다. 근거표의 근거_요약과 알림의 비교근거는 같은 문장 함수를 쓴다.
API에서 값이 확인돼도 평가용 01은 바꾸지 않는다.

provided_state: '값 있음'(0이 아닌 값, 운영 정상 판정 아님) / '0값' / '값 결측' / '행 없음'
api_state
  '값 있음'        정상 수집본에 해당 날짜 행이 있음(적용 범위 밖이어도 행이 있으면 비교하고 경고만 남김)
  '미반환'         정상 응답이고 확정된 적용 범위 안인데 해당 날짜 행이 없음(또는 03 데이터 없음 응답)
  '대상 기간 밖'    적용 범위 밖(임시 범위면 provisional=True로 표시)
  '범위 미확정'     행이 없고, 그 날짜가 적용 범위에 드는지 확정할 수 없음
  '수집 미완료'     정상 수집본이 없어 확인 불가
  'API 오류 응답'   해당 요청 칸이 오류코드(02)로 끝나 확인 불가
  '설비 미지원'     해당 API에 대상 설비가 없음
"""

from collections import OrderedDict
from decimal import Decimal

from .provided import number, provided_state
from .runs import default_scopes, run_time_kst, select_valid_run
from .sources import FILEDATA_GEN_SCOPE, NAME, NAME_2023, SB_PAIR, SG_UNIT, odcloud_rows, solargen_items

UNAVAILABLE = ("대상 기간 밖", "범위 미확정", "수집 미완료", "API 오류 응답", "설비 미지원")
_STATE = {
    "ok": None,
    "no_data": "미반환",
    "api_error": "API 오류 응답",
    "incomplete": "수집 미완료",
    "out_of_scope": "대상 기간 밖",
    "scope_unconfirmed": "범위 미확정",
    "unsupported": "설비 미지원",
}
_NO_SCOPE = {"start": None, "end": None, "confirmed": False, "basis": "적용 범위 설정 없음"}


def num(x):
    """Decimal → '1,234.5'"""
    return format(Decimal(x).normalize(), ",f")


def compare_source_presence(facility_id, day, provided, api_row, collection, source):
    """한 출처에서 (설비, 일자)의 존재·값을 판정한다.

    provided   {'state': 값 있음|0값|행 없음|값 결측, 'value': Decimal|None, 'capacity': Decimal|None}
    api_row    {'value': Decimal, 'capacity': Decimal|None, 'hours_nonzero': int|None} 또는 None
    collection {'state': ok|no_data|api_error|incomplete|out_of_scope|scope_unconfirmed|unsupported,
                'code', 'reason', 'run_id', 'collected_at', 'fallback', 'provisional'}
    source     {'family', 'version', 'compared_to', 'label_suffix', 'scope'}
    """
    c = {
        "facility_id": facility_id,
        "day": day,
        "family": source["family"],
        "version": source.get("version", ""),
        "label_suffix": source.get("label_suffix", ""),
        "compared_to": source.get("compared_to", "제공 데이터"),
        "scope": source.get("scope"),
        "provided_state": provided["state"],
        "provided_value": provided.get("value"),
        "provided_capacity": provided.get("capacity"),
        "api_state": None,
        "api_value": None,
        "api_capacity": None,
        "api_hours_nonzero": None,
        "match": None,
        "capacity_match": None,
        "comparable": False,
        "unavailable_reason": None,
        "provisional": bool(collection.get("provisional")),
        "code": collection.get("code"),
        "run_id": collection.get("run_id"),
        "collected_at": collection.get("collected_at"),
        "fallback": bool(collection.get("fallback")),
    }
    st = collection["state"]
    if st != "ok":
        c["api_state"] = _STATE[st]
        if c["api_state"] in UNAVAILABLE:
            c["unavailable_reason"] = collection.get("reason") or c["api_state"]
            return c
        c["comparable"] = True  # no_data → 미반환
        return c
    if api_row is None:
        c["api_state"], c["comparable"] = "미반환", True
        return c
    c["api_state"], c["comparable"] = "값 있음", True
    c["api_value"], c["api_capacity"] = api_row["value"], api_row.get("capacity")
    c["api_hours_nonzero"] = api_row.get("hours_nonzero")
    p = provided.get("value")
    if p is not None:
        v = api_row["value"]
        c["match"] = (
            "일치" if v == p else "1,000배" if p != 0 and v == p * 1000 else "API 0" if v == 0 and p != 0 else "다름"
        )
    if c["api_capacity"] is not None and provided.get("capacity") is not None:
        c["capacity_match"] = c["api_capacity"] == provided["capacity"]
    return c


def _fragment(c, L):
    """판정 하나 → 문장 조각. L은 출처 이름 자리."""
    ps, st = c["provided_state"], c["api_state"]
    if st == "대상 기간 밖":
        return f"{L}의 비교 대상 기간 밖이라 확인 불가" + ("(버전명 기준 임시 범위)" if c["provisional"] else "")
    if st == "범위 미확정":
        return f"{L}의 적용 범위가 확정되지 않아 원천 행 유무 확인 불가"
    if st == "수집 미완료":
        return f"{L} 수집이 완료되지 않아 원천 행 유무 확인 불가"
    if st == "API 오류 응답":
        return f"{L}에서 오류 응답({c['code']})을 받아 원천 행 유무 확인 불가"
    if st == "설비 미지원":
        return f"{L}에서 대상 설비를 지원하지 않아 비교 불가"
    v = c["api_value"]
    if ps == "행 없음":
        if st == "미반환":
            return f"제공 데이터와 {L} 수집본에서 행이 확인되지 않음"
        zero_hours = "(1~24시 모두 0)" if v == 0 and c["api_hours_nonzero"] == 0 else ""
        return f"제공 데이터에는 행이 없으며 {L}에는 {num(v)} kWh로 기록됨{zero_hours}"
    if ps == "값 결측":
        if st == "미반환":
            return f"제공 데이터는 값이 비어 있으며 {L} 수집본에서도 행이 확인되지 않음"
        return f"제공 데이터는 값이 비어 있으며 {L}에는 {num(v)} kWh로 기록됨"
    if st == "미반환":
        return f"{L} 수집본에는 해당 날짜 행이 없음"
    m, p = c["match"], c["provided_value"]
    text = {
        "일치": f"{L}에서도 0 kWh" if ps == "0값" else f"{L} 값이 {c['compared_to']}과 같음",
        "1,000배": f"{L}에는 1,000배 값({num(v)})으로 기록",
        "API 0": f"{L}에는 0 kWh(제공 {num(p)} kWh)",
        "다름": f"{L}에는 {num(v)} kWh(제공 {num(p)} kWh)",
    }[m]
    if c["capacity_match"] is False:
        text += f", 용량 {num(c['api_capacity'])} kW(제공 {num(c['provided_capacity'])} kW)"
    return text


def _shown(c):
    """적용 범위 밖 판정은 제공 행이 없거나 값이 빈 날에만 문장에 넣는다(그 외에는 의미 없는 반복)."""
    return not (c["api_state"] == "대상 기간 밖" and c["provided_state"] in ("값 있음", "0값"))


def _render_day(comps):
    groups = OrderedDict()
    for c in comps:
        if not _shown(c):
            continue
        tpl = _fragment(c, "\x00")
        if c["fallback"]:
            tpl += f" ({run_time_kst(c['run_id'])} 수집본 기준, 최신 재점검 실패)"
        k = (c["family"], c["label_suffix"], tpl)
        groups.setdefault(k, []).append(c["version"])
    parts = []
    for (family, suffix, tpl), vers in groups.items():
        vers = [v for v in vers if v]
        label = family + (f" {'·'.join('_' + v for v in sorted(vers))} 버전" if vers else "") + suffix
        parts.append(tpl.replace("\x00", label))
    return ". ".join(parts) + ("." if parts else "")


def render_evidence_sentence(comparisons):
    """판정 목록(하루 또는 여러 날) → 근거 문장. 근거_요약과 알림 비교근거가 함께 쓴다."""
    by_day = OrderedDict()
    for c in sorted(comparisons, key=lambda x: x["day"]):
        by_day.setdefault(c["day"], []).append(c)
    texts = OrderedDict((d, _render_day(cs)) for d, cs in by_day.items())
    if len(texts) <= 1:
        return next(iter(texts.values()), "")
    if len(set(texts.values())) == 1:
        return f"({len(texts)}일 모두 같음) " + next(iter(texts.values()))
    return " / ".join(f"{d}: {t}" for d, t in texts.items())


def short_status(c):
    """CSV 칸에 넣는 짧은 상태. 합산 비교면 앞에 표시."""
    return (c["label_suffix"].strip("()") + " " if c["label_suffix"] and c["api_state"] == "값 있음" else "") + _short(
        c
    )


def _short(c):
    st = c["api_state"]
    if st == "값 있음":
        m, v, p = c["match"], c["api_value"], c["provided_value"]
        s = {
            "일치": "같음",
            "1,000배": "발전량 1,000배",
            None: f"API에만 있음({num(v)})",
            "API 0": f"API 0 / 제공 {num(p)}" if p is not None else "",
            "다름": f"발전량 다름({num(v)} / 제공 {num(p)})" if p is not None else "",
        }[m]
        if c["capacity_match"] is False:
            s += f", 용량 {num(c['api_capacity'])} / 제공 {num(c['provided_capacity'])}"
        return s
    return {
        "미반환": "미반환(수집본에 행 없음)",
        "대상 기간 밖": "대상 기간 밖(임시 범위)" if c["provisional"] else "대상 기간 밖",
        "범위 미확정": "확인 불가: 적용 범위 미확정",
        "수집 미완료": "확인 불가: 수집 미완료",
        "API 오류 응답": f"확인 불가: API 오류({c['code']})",
        "설비 미지원": "설비 미지원",
    }[st]


def limitation_notes(comparisons):
    """판정 상태에 붙는 고정 한계 문장. 새 해석은 하지 않는다."""
    notes = []
    if any(
        c["provided_state"] in ("행 없음", "값 결측") and c["api_state"] == "값 있음" and c["api_value"] == 0
        for c in comparisons
    ):
        notes.append("API의 0 기록만으로 실제 발전이 없었다고 확정할 수 없음")
    if any(
        c["provided_state"] in ("행 없음", "값 결측") and c["api_state"] == "값 있음" and c["api_value"] != 0
        for c in comparisons
    ):
        notes.append("API에서 확인된 값은 근거로만 기록하며 평가용 01에 반영하지 않음")
    if any(c["match"] in ("다름", "API 0") for c in comparisons):
        notes.append("출처 간 값이 다르며 어느 값이 맞는지 판정하지 않음(평가에는 01 사용)")
    seen = OrderedDict()
    for c in comparisons:
        if c["api_state"] in UNAVAILABLE and _shown(c):
            label = c["family"] + (f" _{c['version']} 버전" if c["version"] else "") + c["label_suffix"]
            seen.setdefault((label, c["api_state"], c["unavailable_reason"]), None)
    for label, st, reason in seen:
        notes.append(f"{label}: {short_status_name(st)}({reason})")
    if any(c["fallback"] for c in comparisons):
        notes.append("최신 재점검이 실패해 과거 정상 수집본 기준으로 표시함")
    return notes


def short_status_name(st):
    return {
        "대상 기간 밖": "대상 기간 밖",
        "범위 미확정": "적용 범위 미확정으로 확인 불가",
        "수집 미완료": "수집 미완료로 확인 불가",
        "API 오류 응답": "API 오류 응답으로 확인 불가",
        "설비 미지원": "설비 미지원",
    }[st]


class EvidenceSources:
    """원본 파일데이터 API(버전별)와 일별 실적 API를 검증된 수집본에서 읽어 (설비, 일자)별 판정을 만든다."""

    A = "원본 파일데이터 API"
    D = "일별 실적 API"

    def __init__(self, raw_root, f01, period):
        self.f01 = f01
        scopes = default_scopes(*period)
        self.selection = {k: select_valid_run(raw_root, scopes[k]) for k in ("filedata_gen", "solargen")}
        self.V = {}  # 버전 → (설비ID 또는 SB_PAIR, 일자) → (용량, 발전량)
        self.scope = {}  # 버전 → 적용 범위 설정
        self.scope_warnings = {}  # 버전 → 설정 범위 밖 반환 행 수·예시
        a = self.selection["filedata_gen"]["selected"]
        if a:
            for v, rows in odcloud_rows(a).items():
                names = NAME_2023 if v == "20231231" else NAME
                d = {}
                for r in rows:
                    fid = names.get(r["발전설비"])
                    if fid:
                        d[(fid, r["연월일"])] = (Decimal(r["설비용량"]), Decimal(r["발전량"]))
                self.V[v] = d
                sc = self.scope[v] = FILEDATA_GEN_SCOPE.get(v, _NO_SCOPE)
                outside = sorted(r["연월일"] for r in rows if self._scope_of(sc, r["연월일"]) == "out")
                if outside:
                    self.scope_warnings[v] = {
                        "rows_outside_scope": len(outside),
                        "first": outside[0],
                        "last": outside[-1],
                    }
        self.sg, self.sg_cells = {}, {}
        s = self.selection["solargen"]["selected"]
        if s:
            items, self.sg_dup, self.sg_hour_bad = solargen_items(s)
            self.sg = {SG_UNIT[u]: ds for u, ds in items.items() if u in SG_UNIT}
            self.sg_cells = {(SG_UNIT[u], ym): cell for (u, ym), cell in s["cells"].items() if u in SG_UNIT}

    @staticmethod
    def _scope_of(sc, day):
        """'in'(확정 범위 안) / 'out'(범위 밖) / 'unknown'(포함 여부 미확정)"""
        if sc["end"] is not None and day > sc["end"]:
            return "out"
        if sc["start"] is not None and day < sc["start"]:
            return "out"
        if sc["confirmed"] and sc["start"] is not None and sc["end"] is not None:
            return "in"
        return "unknown"

    def _collection(self, key, cell_state="ok", code=None, reason=None, provisional=False):
        sel = self.selection[key]
        s = sel["selected"]
        if s is None:
            return {"state": "incomplete", "reason": "정상 수집본 없음: " + "; ".join(sel["latest_reasons"][:3])}
        return {
            "state": cell_state,
            "code": code,
            "reason": reason,
            "run_id": s["run_id"],
            "provisional": provisional,
            "collected_at": s["collected_at"],
            "fallback": sel["status"] == "fallback",
        }

    def _provided(self, fid, day, field):
        r = self.f01.get((fid, day))
        return {
            "state": provided_state(r, field),
            "value": number(r[field]) if r else None,
            "capacity": number(r["설비용량_kW"]) if r else None,
        }

    def compare(self, fid, day):
        """(설비, 일자) → 출처별 판정 목록: 원본 파일데이터 API 버전들(최신순) → 일별 실적 API."""
        out = []
        prov_raw = self._provided(fid, day, "발전량_원본_kWh")
        if not self.V:
            out.append(
                compare_source_presence(
                    fid,
                    day,
                    prov_raw,
                    None,
                    self._collection("filedata_gen"),
                    {"family": self.A, "compared_to": "제공 원본"},
                )
            )
        for v in sorted(self.V, reverse=True):
            out.append(self._compare_version(v, fid, day, prov_raw))
        out.append(self._compare_solargen(fid, day))
        return out

    def _compare_version(self, v, fid, day, prov_raw):
        sc = self.scope[v]
        src = {"family": self.A, "version": v, "compared_to": "제공 원본", "scope": sc}
        prov, key = prov_raw, (fid, day)
        if v == "20231231" and fid in ("SB-PV01", "SB-PV02"):  # 이 버전은 신보령 2기를 합산 기록
            src.update(compared_to="제공 원본 합산", label_suffix="(SB-PV01+02 합산)")
            parts = [self._provided(i, day, "발전량_원본_kWh") for i in ("SB-PV01", "SB-PV02")]
            prov = (
                {"state": prov_raw["state"], "value": None, "capacity": None}
                if any(p["value"] is None for p in parts)
                else {
                    "state": prov_raw["state"],
                    "value": sum(p["value"] for p in parts),
                    "capacity": sum(p["capacity"] for p in parts),
                }
            )
            key = (SB_PAIR, day)
        x = self.V[v].get(key)
        if x is not None:  # 행이 있으면 범위와 상관없이 비교(범위 밖이면 scope_warnings에 기록됨)
            return compare_source_presence(
                fid, day, prov, {"value": x[1], "capacity": x[0]}, self._collection("filedata_gen"), src
            )
        where = self._scope_of(sc, day)
        rng = f"_{v} 적용 범위 {sc['start'] or '시작일 미기재'}~{sc['end'] or '종료일 미기재'}" + (
            "" if sc["confirmed"] else " (임시 설정)"
        )
        if where == "out":
            return compare_source_presence(
                fid,
                day,
                prov,
                None,
                self._collection("filedata_gen", "out_of_scope", reason=rng, provisional=not sc["confirmed"]),
                src,
            )
        if v == "20231231" and fid not in NAME_2023.values() and fid not in ("SB-PV01", "SB-PV02"):
            return compare_source_presence(
                fid,
                day,
                prov,
                None,
                self._collection("filedata_gen", "unsupported", reason="_20231231 버전에 대상 설비 없음"),
                src,
            )
        if where == "in":
            return compare_source_presence(fid, day, prov, None, self._collection("filedata_gen"), src)
        return compare_source_presence(
            fid, day, prov, None, self._collection("filedata_gen", "scope_unconfirmed", reason=rng), src
        )

    def _compare_solargen(self, fid, day):
        src = {"family": self.D, "compared_to": "01"}
        prov = self._provided(fid, day, "발전량_kWh")
        if self.selection["solargen"]["selected"] is None:
            return compare_source_presence(fid, day, prov, None, self._collection("solargen"), src)
        if fid not in set(SG_UNIT.values()):
            return compare_source_presence(
                fid, day, prov, None, self._collection("solargen", "unsupported", reason="코드표에 대상 설비 없음"), src
            )
        cell = self.sg_cells.get((fid, day[:7].replace("-", "")))
        if cell is None:
            return compare_source_presence(
                fid, day, prov, None, self._collection("solargen", "out_of_scope", reason="수집 요청 범위 밖"), src
            )
        if cell["state"] != "ok":
            return compare_source_presence(
                fid,
                day,
                prov,
                None,
                self._collection("solargen", cell["state"], code=cell["code"], reason=cell.get("msg") or cell["state"]),
                src,
            )
        x = self.sg.get(fid, {}).get(day)
        row = (
            None
            if x is None
            else {
                "value": Decimal(x["qsum"]),
                "hours_nonzero": sum(Decimal(x[f"q{i:02d}"] or "0") != 0 for i in range(1, 25)),
            }
        )
        return compare_source_presence(fid, day, prov, row, self._collection("solargen"), src)
