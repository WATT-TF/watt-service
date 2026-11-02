"""생성 전 검사 — 입력 검사와 04 행별 대조(v2.1 2-2절). 걸리면 `ReportCheckFailed`로 생성을 멈춘다.

입력 검사(input_check)
- 설비·날짜 중복 없음(01·04), 날짜 중복 없음(02·03). 중복을 조용히 고르지 않는다.
- 종료일 뒤 행 없음(미래 자료 차단, 잘라 둔 것을 한 번 더 확인).
- 계산에 쓴 모든 날짜에 03 행과 `SMP_주간평균_07to18` 값이 있다. SMP는 README에 결측 규칙이 없고 값을 만들 수 없다(07 원칙 ②).
- 발전량 빈 칸은 0으로 합계에 넣으므로 막지 않는다(README 66행). 숫자가 아닌 값은 막는다.
- 행 수: 기대 설비-일(첫 기록일 이후) − 실제 행 = 누락. 이 값을 집계 연결 검사가 본문과 맞춘다.

04 행별 대조(row_check_04) — 제공 파일 간 정합성 확인
- 계산에 쓴 01 행 집합 = 04 행 집합(설비·날짜).
- 행마다 04 발전량 = 01 발전량, 04 SMP = 03 SMP, Decimal(01 발전량 × 03 SMP)을 **짝수 반올림**한 정수 = 04 추정정산액.
  허용 오차 없음(제공 6,506행이 모두 이 규칙으로 정확히 맞는다는 것을 11/01에 확인했다).
- 불일치는 "데이터 오류"가 아니라 "제공 파일 간 값 차이"로 적는다(11 가이드라인 3절).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

from .. import paths
from .errors import ReportCheckFailed
from .inputs import ReportData
from .period import Window

LIST_LIMIT = 20  # 실패 상세에 남기는 설비·날짜 수 상한
LABELS = {
    "input_check": "입력 검사(중복·SMP 값·결합키·행 수)",
    "row_check_04": "04 행별 대조(짝수 반올림 정확 일치)",
    "csv_hash": "제공 CSV 해시 대조",
    "future_data_block": "미래 자료 차단",
}


@dataclass(frozen=True)
class Scope:
    """검사 범위: 보고서 설비와 계산에 쓴 기간(이번 기간 + 비교할 수 있는 비교 기간)."""

    facility_ids: tuple[str, ...]
    first_days: Mapping[str, date]
    windows: tuple[Window, ...]
    until: date

    def dates(self) -> list[date]:
        return sorted({d for w in self.windows for d in w.dates()})

    def expected_keys(self) -> set[tuple[str, date]]:
        return {(f, d) for f in self.facility_ids for d in self.dates() if d >= self.first_days[f]}

    def used(self, facility_id: str, day: date) -> bool:
        return facility_id in self.facility_ids and any(w.contains(day) for w in self.windows)

    def missing(self, data: ReportData) -> int:
        """기대 설비-일 − 실제 행(행 없는 날은 보간하지 않고 센다)."""
        recorded = {(r.facility_id, r.day) for r in data.generation if self.used(r.facility_id, r.day)}
        return len(self.expected_keys() - recorded)


def _keys(pairs: Iterable[tuple[str, date]]) -> list[dict]:
    return [{"facility_id": f, "date": d.isoformat()} for f, d in sorted(pairs, key=lambda x: (x[1], x[0]))][
        :LIST_LIMIT
    ]


def _dupes(keys: Iterable) -> list:
    return sorted(k for k, n in Counter(keys).items() if n > 1)


def _dec(text: str) -> Decimal | None:
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def entry(check: str, result: str, detail: dict | None) -> dict:
    return {"check": check, "label": LABELS[check], "result": result, "detail": detail}


def input_check(data: ReportData, scope: Scope) -> dict:
    stage = "input_check"
    for name, keys in (
        ("01", ((r.facility_id, r.day) for r in data.generation)),
        ("04", ((r.facility_id, r.day) for r in data.integrated)),
    ):
        if dup := _dupes(keys):
            raise ReportCheckFailed(stage, "duplicate_rows", {"file": name, "keys": _keys(dup)})
    for name, days in (("02", (r.day for r in data.weather)), ("03", (r.day for r in data.smp))):
        if dup := _dupes(days):
            raise ReportCheckFailed(stage, "duplicate_rows", {"file": name, "dates": [d.isoformat() for d in dup]})
    late = [
        r.day
        for rows in (data.generation, data.weather, data.smp, data.integrated)
        for r in rows
        if r.day > scope.until
    ]
    if late:
        raise ReportCheckFailed(
            stage, "rows_after_end", {"until": scope.until.isoformat(), "first": min(late).isoformat()}
        )
    smp = {r.day: r for r in data.smp}
    missing = [d for d in scope.dates() if d not in smp or not smp[d].daytime_mean_text]
    if missing:
        raise ReportCheckFailed(stage, "smp_missing", {"dates": [d.isoformat() for d in missing][:LIST_LIMIT]})
    invalid = [d for d in scope.dates() if smp[d].daytime_mean is None]
    if invalid:
        raise ReportCheckFailed(stage, "smp_invalid", {"dates": [d.isoformat() for d in invalid][:LIST_LIMIT]})
    used = [r for r in data.generation if scope.used(r.facility_id, r.day)]
    bad_numbers = [(r.facility_id, r.day) for r in used if r.kwh is None and r.kwh_text]
    if bad_numbers:
        raise ReportCheckFailed(stage, "generation_invalid", {"keys": _keys(bad_numbers)})
    expected = scope.expected_keys()
    recorded = {(r.facility_id, r.day) for r in used}
    if recorded - expected:  # 첫 기록일 이전 행은 정의상 없다. 있으면 입력이 잘못됐다
        raise ReportCheckFailed(stage, "join_key_invalid", {"keys": _keys(recorded - expected)})
    return entry(
        stage,
        "pass",
        {
            "rows": len(used),
            "expected_rows": len(expected),
            "missing_rows": len(expected - recorded),
            "duplicate_keys": 0,
            "smp_missing_days": 0,
            "blank_generation_rows": sum(1 for r in used if not r.kwh_text),
        },
    )


def _settlement(kwh: Decimal | None, smp: Decimal) -> Decimal:
    return ((kwh or Decimal(0)) * smp).quantize(Decimal(1), ROUND_HALF_EVEN)


def row_check_04(data: ReportData, scope: Scope) -> dict:
    stage = "row_check_04"
    gen = {(r.facility_id, r.day): r for r in data.generation if scope.used(r.facility_id, r.day)}
    rows04 = {(r.facility_id, r.day): r for r in data.integrated if scope.used(r.facility_id, r.day)}
    if gen.keys() != rows04.keys():
        raise ReportCheckFailed(
            stage,
            "row_set_mismatch",
            {"only_in_01": _keys(gen.keys() - rows04.keys()), "only_in_04": _keys(rows04.keys() - gen.keys())},
        )
    smp = {r.day: r for r in data.smp}
    mismatches: list[dict] = []
    max_diff = Decimal(0)
    for key in sorted(gen, key=lambda k: (k[1], k[0])):
        g, i, s = gen[key], rows04[key], smp[key[1]]
        fields = []
        if _dec(i.kwh_text) != g.kwh:
            fields.append("발전량")
        if _dec(i.smp_text) != s.daytime_mean:
            fields.append("SMP")
        actual = _dec(i.settlement_text)
        expected = _settlement(g.kwh, s.daytime_mean)  # type: ignore[arg-type]
        if actual != expected:
            fields.append("추정정산액")
            if actual is not None:
                max_diff = max(max_diff, abs(actual - expected))
        if fields:
            mismatches.append({"facility_id": key[0], "date": key[1].isoformat(), "fields": fields})
    if mismatches:
        raise ReportCheckFailed(
            stage,
            "row_mismatch",
            {
                "rows": len(gen),
                "mismatched": len(mismatches),
                "max_abs_diff_won": float(max_diff),
                "items": mismatches[:LIST_LIMIT],
                "note": "제공 파일 간 값 차이",
            },
        )
    return entry(stage, "pass", {"rows": len(gen), "mismatched": 0, "max_abs_diff_won": 0})


def csv_hash(data: ReportData, used_files: Sequence[str]) -> dict:
    """쓴 파일의 SHA-256을 저장소 `data/provided/SHA256SUMS`와 비교한다. 생성을 막지는 않고 결과만 남긴다."""
    try:
        expected = paths.expected_checksums()
    except OSError:
        return entry("csv_hash", "not_run", {"reason": "SHA256SUMS 없음"})
    files = {
        name: ("unlisted" if name not in expected else "ok" if expected[name] == data.file_sha256[name] else "mismatch")
        for name in used_files
    }
    result = "pass" if all(v == "ok" for v in files.values()) else "fail"
    return entry("csv_hash", result, {"files": files})


def future_data_block(data: ReportData, end: date, data_until: date) -> dict:
    ok = data.until == end and end <= data_until
    detail = {"cut_at": data.until.isoformat() if data.until else None, "data_until": data_until.isoformat()}
    return entry("future_data_block", "pass" if ok else "fail", detail)
