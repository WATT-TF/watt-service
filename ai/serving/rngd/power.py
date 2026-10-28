"""벤치마크 중 가속기 전력 표본 수집 (NPU: furiosa-smi, GPU: nvidia-smi).

명령 출력에서 `<숫자> W` 를 찾아 더한다. 여러 장이면 장치별 줄을 합친 값이 된다.
BENCH_POWER_MATCH(정규식)를 주면 그 패턴이 있는 줄만 더한다(예: 'npu[4-7]').
출력 형식은 도구 버전마다 다를 수 있으니 README의 확인 절차로 먼저 본다.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field

WATT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*W\b")

DEFAULT_COMMANDS = {
    "npu": ["furiosa-smi", "info"],
    "gpu": ["nvidia-smi", "--query-gpu=index,power.draw", "--format=csv,noheader"],
}


def parse_watts(text: str, match: str = "") -> float | None:
    """출력 텍스트 → 합계 W. 해당 줄이 없으면 None."""
    pattern = re.compile(match) if match else None
    values = [
        float(m.group(1))
        for line in text.splitlines()
        if pattern is None or pattern.search(line)
        for m in WATT_RE.finditer(line)
    ]
    return sum(values) if values else None


def resolve_command(device: str, override: str = "") -> list[str] | None:
    """BENCH_POWER_CMD > 장치 기본 명령. 실행 파일이 없으면 None(전력 미기록)."""
    cmd = override.split() if override else DEFAULT_COMMANDS.get(device)
    if not cmd or shutil.which(cmd[0]) is None:
        return None
    return cmd


def read_once(cmd: list[str], match: str = "") -> float | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_watts(out, match)


@dataclass
class PowerSampler:
    """`with` 구간 동안 interval초마다 전력을 읽는다. cmd가 None이면 아무것도 하지 않는다."""

    cmd: list[str] | None
    match: str = ""
    interval: float = 1.0
    samples: list[float] = field(default_factory=list)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            value = read_once(self.cmd, self.match)
            if value is not None:
                self.samples.append(value)
            self._stop.wait(self.interval)

    def __enter__(self) -> PowerSampler:
        if self.cmd:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=15)

    def summary(self) -> dict:
        if not self.samples:
            return {"avg_w": None, "max_w": None, "n": 0}
        return {
            "avg_w": round(sum(self.samples) / len(self.samples), 1),
            "max_w": round(max(self.samples), 1),
            "n": len(self.samples),
        }


def idle_watts(cmd: list[str] | None, match: str = "", seconds: float = 3.0) -> float | None:
    """부하 없을 때 기준 전력(짧게 몇 번 읽어 평균)."""
    if not cmd:
        return None
    values = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read_once(cmd, match)
        if value is not None:
            values.append(value)
        time.sleep(1.0)
    return round(sum(values) / len(values), 1) if values else None
