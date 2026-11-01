"""템플릿 한 번 채우기: 설비 대상·기간·숫자를 고르고, 쓴 별칭을 기록한다(홀드아웃 판정용).

정답 인자 규칙: 개별 설비는 설비 ID, 본부·설치유형은 선언에 적힌 정식 이름, 전체 설비는 `facility_ids` 생략.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from .periods import PeriodMention, sample_future, sample_outside, sample_period
from .vocab import Facility, Vocabulary, headquarters_short

_TRAILING_NUMBER = re.compile(r"^(.*?)(\d+)$")
_ALL_FACILITY_TEXT = ("", "전체 설비", "모든 설비", "전 설비")
_OWN_WINDOW_RATE = 0.8  # 개별 설비 질의가 그 설비 데이터 기간 안을 묻는 비율(나머지는 늦게 시작한 설비 사례 포함)
_PREFER_RATE = 0.7  # 평가 생성 시 홀드아웃 별칭을 고르는 비율


@dataclass(frozen=True)
class Target:
    text: str
    ids: list[str] | None
    window: tuple[date, date] | None = None


@dataclass
class SlotSampler:
    vocab: Vocabulary
    rng: random.Random
    aliases: Mapping[str, Sequence[str]]  # 설비 ID → 이번 분할에서 쓸 수 있는 별칭
    prefer: Mapping[str, Sequence[str]] = field(default_factory=dict)  # 평가 분할: 우선 고를 홀드아웃 별칭
    used_aliases: list[tuple[str, str]] = field(default_factory=list)

    def choice(self, seq):
        return self.rng.choice(seq)

    # ── 설비 ────────────────────────────────────────────────────────────
    def _alias(self, facility: Facility) -> str:
        preferred = self.prefer.get(facility.facility_id, ())
        pool = preferred if preferred and self.rng.random() < _PREFER_RATE else self.aliases[facility.facility_id]
        alias = self.rng.choice(list(pool))
        self.used_aliases.append((facility.facility_id, alias))
        return alias

    def _pick_facilities(self, k: int) -> list[Facility]:
        facilities = list(self.vocab.facilities)
        if self.prefer and self.rng.random() < _PREFER_RATE:
            favored = [f for f in facilities if self.prefer.get(f.facility_id)]
            first = self.rng.choice(favored)
            rest = [f for f in facilities if f is not first]
            return [first, *self.rng.sample(rest, k - 1)]
        return self.rng.sample(facilities, k)

    def facility(self) -> Target:
        (chosen,) = self._pick_facilities(1)
        return Target(self._alias(chosen), [chosen.facility_id], (chosen.first_day, chosen.last_day))

    def facilities(self, k: int = 2) -> list[Target]:
        chosen = self._pick_facilities(k)
        return [Target(self._alias(f), [f.facility_id], (f.first_day, f.last_day)) for f in chosen]

    def headquarters(self) -> tuple[str, str]:
        """(질의 표현, 정식 본부명)."""
        hq = self.rng.choice(self.vocab.headquarters)
        return self.rng.choice((hq, f"{headquarters_short(hq)}본부")), hq

    def group(self) -> Target:
        if self.rng.random() < 0.6:
            text, hq = self.headquarters()
            return Target(text, [hq])
        kind = self.rng.choice(self.vocab.install_types)
        return Target(self.rng.choice((f"{kind} 설비", f"{kind} 태양광")), [kind])

    def everything(self) -> Target:
        return Target(self.rng.choice(_ALL_FACILITY_TEXT), None)

    def target(self, *, allow_all: bool = True) -> Target:
        """개별 설비 55%·본부/설치유형 25%·전체 20%. 전체를 뺄 때는 개별 70%·묶음 30%."""
        roll = self.rng.random()
        if not allow_all:
            return self.facility() if roll < 0.7 else self.group()
        if roll < 0.55:
            return self.facility()
        return self.group() if roll < 0.8 else self.everything()

    def ghost_facility(self) -> str:
        """마스터에 없는 설비 이름: 본부 이름·설비 ID 형식은 그대로 두고 그 본부에 없는 번호를 붙인다."""
        hq = self.rng.choice(self.vocab.headquarters)
        ids = [f.facility_id for f in self.vocab.facilities if f.headquarters == hq]
        numbered = [(m.group(1), m.group(2)) for i in ids if (m := _TRAILING_NUMBER.match(i))]
        used = {int(number) for _, number in numbered}
        n = self.rng.choice([k for k in range(1, max(used, default=0) + 4) if k not in used])
        short = headquarters_short(hq)
        options = [f"{short} #{n} 태양광", f"{short} {n}호 태양광"]
        if numbered:
            prefix, number = numbered[0]
            options.append(f"{prefix}{n:0{len(number)}d}")
        return self.rng.choice(options)

    # ── 기간·숫자 ──────────────────────────────────────────────────────
    def period(self, span: str = "any", window: tuple[date, date] | None = None) -> PeriodMention:
        lo, hi = self.vocab.supported
        if window and self.rng.random() < _OWN_WINDOW_RATE:
            lo, hi = max(lo, window[0]), min(hi, window[1])
        try:
            return sample_period(self.rng, lo, hi, span)
        except ValueError:
            return sample_period(self.rng, *self.vocab.supported, span)

    def period_in(self, lo: date, hi: date, span: str = "any") -> PeriodMention:
        return sample_period(self.rng, lo, hi, span)

    def outside_period(self) -> PeriodMention:
        return sample_outside(self.rng, self.vocab.supported)

    def future_period(self) -> PeriodMention:
        return sample_future(self.rng, self.vocab.supported)

    def number(self, choices: Sequence[int]) -> int:
        return self.rng.choice(list(choices))
