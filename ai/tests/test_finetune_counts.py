"""개수 표현("N기") 정답 집합: 마스터에서 계산, 등재/전체 구분, 모호한 표현 제외. 설비는 합성 표를 쓴다."""

from datetime import date

import pytest

from watt_ai.ext.finetune.counts import baseline_ids, count_sets, kind_of
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


def _vocab(infos_spec):
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"][:2]
    hqs = {"a": hq_a, "b": hq_b}
    infos = [FacilityInfo(fid, f"{fid} 이름", project, hqs[h], "지상형") for fid, project, h in infos_spec]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def vocab():
    return _vocab(
        [
            ("AA-X01", "가 #1", "a"),
            ("AA-X02", "가 #2", "a"),
            ("AA-X05", "", "a"),  # 미등재
            ("AA-X06", "", "a"),  # 미등재
            ("BB-X01", "나", "b"),
            ("BB-X02", "나 #2", "b"),
        ]
    )


def test_sets_are_computed_from_the_master_registration(vocab):
    by_kind = {(s.kind, s.headquarters): s for s in count_sets(vocab)}
    hq_a, hq_b = vocab.headquarters
    assert by_kind["hq_registered", hq_a].ids == ("AA-X01", "AA-X02")
    assert by_kind["hq_all", hq_a].ids == ("AA-X01", "AA-X02", "AA-X05", "AA-X06")  # 미등재 포함
    assert by_kind["hq_all", hq_b].ids == ("BB-X01", "BB-X02")  # 등재 = 전체이면 하나만
    assert ("hq_registered", hq_b) not in by_kind
    assert by_kind["total_registered", None].ids == ("AA-X01", "AA-X02", "BB-X01", "BB-X02")
    assert by_kind["total_all", None].n == 6


def test_phrases_carry_the_count_and_no_unconfirmed_scope(vocab):
    sets = {(s.kind, s.headquarters): s for s in count_sets(vocab)}
    hq_a, _ = vocab.headquarters
    assert "4기 중" in sets["total_registered", None].phrases()
    assert any("·" in p and p.endswith("4기") for p in sets["total_registered", None].phrases())
    assert not any("·" in p for p in sets["total_all", None].phrases())  # 본부 나열은 등재 합계에만
    assert all(p.split()[-1] != "전체" or p.split()[0] != "전체" for p in sets["total_all", None].phrases())
    assert sets["hq_registered", hq_a].phrases()[0].endswith("2기")


def test_expression_pointing_at_two_sets_is_dropped():
    # 본부 A 등재 2기 = 본부 B 전체 2기이지만 표현에 본부가 들어가 모호하지 않다. 본부 없는 "2기"가 두 집합이면 뺀다.
    v = _vocab([("AA-X01", "가", "a"), ("AA-X02", "", "a"), ("BB-X01", "나", "b")])
    totals = [s for s in count_sets(v) if s.headquarters is None]
    assert {s.kind for s in totals} == {"total_registered", "total_all"}  # 2기 / 3기: 서로 다른 N이라 둘 다 남는다
    same_n = _vocab([("AA-X01", "가", "a"), ("BB-X01", "나", "b")])
    assert [s.kind for s in count_sets(same_n) if s.headquarters is None] == ["total_all"]


def test_kind_of_and_baseline(vocab):
    sets = count_sets(vocab)
    hq_a, _ = vocab.headquarters
    assert kind_of(sets, ["AA-X01", "AA-X02"]) == "hq_registered"
    assert kind_of(sets, ["AA-X01"]) is None
    registered = next(s for s in sets if s.kind == "hq_registered")
    assert baseline_ids(vocab, registered) == {
        "AA-X01",
        "AA-X02",
        "AA-X05",
        "AA-X06",
    }  # 본부 이름으로 답하면 4기가 된다
    assert baseline_ids(vocab, next(s for s in sets if s.kind == "total_all")) == {
        f.facility_id for f in vocab.facilities
    }
