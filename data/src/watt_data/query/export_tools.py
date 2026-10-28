"""도구 선언 JSON 내보내기(ai 도구 정의·gemma v4.1 학습 공용).

uv run python -m watt_data.query.export_tools            # 표준 출력
uv run python -m watt_data.query.export_tools --out tools.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .registry import declarations


def render() -> str:
    return json.dumps(declarations(), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="쓸 파일(생략하면 표준 출력)")
    options = parser.parse_args(argv)
    text = render()
    if options.out:
        options.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
