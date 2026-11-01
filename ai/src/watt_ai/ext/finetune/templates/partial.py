"""제공 기간과 일부만 겹치는 질의(기본 꺼짐, `--include-partial-overlap`으로 켠다).

정답은 요청 기간을 그대로 넘긴 조회 도구 호출로 둔다(data가 제공 범위로 자르고 partial로 표시한다).
refused/partial 판정 규칙이 확정되면 이 정답 형태가 맞는지 확인한 뒤 켠다.
"""

from __future__ import annotations

from ..periods import sample_straddle
from ..slots import SlotSampler
from .base import Filled, call, template, tidy


def _period_args(p) -> dict:
    return {"start_date": p.start, "end_date": p.end}


@template("po_generation", "partial_overlap")
def _po_generation(s: SlotSampler) -> Filled:
    t = s.target()
    p = sample_straddle(s.rng, s.vocab.supported)
    ending = s.choice(("발전량 합계 알려줘", "총 발전량 보여줘"))
    return tidy(f"{p.text} {t.text} {ending}"), [call("get_generation", **_period_args(p), facility_ids=t.ids)]


@template("po_monthly", "partial_overlap")
def _po_monthly(s: SlotSampler) -> Filled:
    t = s.target()
    p = sample_straddle(s.rng, s.vocab.supported)
    return tidy(f"{p.text} {t.text} 월별 발전량"), [
        call("get_monthly_series", metric="발전량", **_period_args(p), facility_ids=t.ids)
    ]


@template("po_smp", "partial_overlap")
def _po_smp(s: SlotSampler) -> Filled:
    p = sample_straddle(s.rng, s.vocab.supported)
    return tidy(f"{p.text} 주간평균 SMP 평균"), [call("get_smp", kind="주간평균", **_period_args(p))]
