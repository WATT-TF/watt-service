"""OpenAPI 스키마를 contracts/api/openapi.json 으로 내보낸다. fe 는 이 파일만 본다.

uv run --package watt-be python -m watt_be.export_openapi
"""

from __future__ import annotations

import json
from pathlib import Path

from .app import create_app

TARGET = Path(__file__).resolve().parents[3] / "contracts" / "api" / "openapi.json"


def main() -> int:
    schema = create_app().openapi()
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {TARGET.relative_to(TARGET.parents[2])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
