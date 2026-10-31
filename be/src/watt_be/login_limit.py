"""로그인 실패 횟수 제한(무차별 대입 늦추기). api 프로세스 메모리에만 둔다(시연 규모, 재기동하면 초기화).

같은 login_id 로 WINDOW_S 안에 MAX_FAILURES 번 틀리면 그 창이 끝날 때까지 로그인을 막는다.
"""

from __future__ import annotations

import math
import threading
from collections import defaultdict, deque

MAX_FAILURES = 5
WINDOW_S = 60  # 시연 중 누가 틀려도 계정이 오래 잠기지 않게 짧게(분당 5회 = 시간당 300회 상한)


class LoginLimiter:
    def __init__(self, max_failures: int = MAX_FAILURES, window_s: float = WINDOW_S) -> None:
        self._max = max_failures
        self._window = window_s
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def blocked(self, login_id: str, now: float) -> bool:
        return self.retry_after(login_id, now) > 0

    def retry_after(self, login_id: str, now: float) -> int:
        """막혀 있으면 풀릴 때까지 남은 초(올림, 최소 1), 아니면 0. 429 응답의 Retry-After 로 쓴다."""
        with self._lock:
            recent = self._trim(login_id, now)
            if len(recent) < self._max:
                return 0
            return max(1, math.ceil(recent[-self._max] + self._window - now))

    def record_failure(self, login_id: str, now: float) -> None:
        with self._lock:
            self._trim(login_id, now).append(now)

    def reset(self, login_id: str) -> None:
        with self._lock:
            self._failures.pop(login_id, None)

    def _trim(self, login_id: str, now: float) -> deque[float]:
        recent = self._failures[login_id]
        while recent and now - recent[0] >= self._window:
            recent.popleft()
        return recent
