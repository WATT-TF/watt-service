"""리플레이 명령행.

  WATT_REPLAY_DATABASE_URL=postgresql://watt_replay:…@호스트:포트/DB \\
  uv run --package watt-data --extra db python -m watt_data.replay status
  … python -m watt_data.replay reset --start 2024-12-01     # 새 세대, 2024-11-30까지 공개
  … python -m watt_data.replay advance --to 2024-12-16      # 기준일 12-16, 12-15까지 공개

제공 파일은 `WATT_DATA_DIR`(없으면 data/provided/)에서 읽는다. 결과는 표준 출력에 JSON 한 개.
종료코드: 0 성공(할 일 없음 포함) · 1 예상 못 한 오류(연결 등) · 2 인자·상태 오류(아무것도 바꾸지 않음) ·
3 잠금 사용 중(다른 실행) · 4 진행 중 실패(끝난 날은 남고, 다시 실행하면 이어서 진행).
접속 주소는 출력하지 않는다(비밀번호가 들어 있다).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date

from .. import paths
from . import runner, source, store

ENV_URL = "WATT_REPLAY_DATABASE_URL"
EXIT_ERROR, EXIT_STATE, EXIT_LOCK, EXIT_RUN = 1, 2, 3, 4


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m watt_data.replay", description="제공 데이터 리플레이(가상 기준일 진행)"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="세대·기준일·공개 상한·마지막 실행")
    adv = sub.add_parser("advance", help="목표 기준일 D까지 진행(D-1까지 공개)")
    adv.add_argument("--to", required=True, type=date.fromisoformat, metavar="YYYY-MM-DD")
    rst = sub.add_parser("reset", help="새 세대를 만들고 시작 기준일 전날까지 공개")
    rst.add_argument("--start", required=True, type=date.fromisoformat, metavar="YYYY-MM-DD")
    return parser


def _fail(code: int, message: str) -> int:
    print(f"REPLAY_FAILED: {message}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    url = os.environ.get(ENV_URL, "").strip()
    if not url:
        return _fail(EXIT_STATE, f"{ENV_URL} 가 비어 있다(watt_replay 접속 주소)")
    import psycopg  # 확장 경로 전용 의존성(watt-data[db])

    try:
        provided = None if args.command == "status" else source.load()
    except (paths.ProvidedDataError, ValueError) as exc:
        return _fail(EXIT_STATE, f"제공 파일: {exc}")
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.Error as exc:
        return _fail(EXIT_ERROR, f"접속 실패: {type(exc).__name__}: {exc}")
    with conn:
        try:
            if provided is None:
                result = store.status(conn)
            elif args.command == "reset":
                result = runner.reset(conn, provided, args.start)
            else:
                result = runner.advance(conn, provided, args.to)
        except store.ReplayStateError as exc:
            return _fail(EXIT_STATE, str(exc))
        except store.ReplayLockBusy as exc:
            return _fail(EXIT_LOCK, str(exc))
        except Exception as exc:
            return _fail(EXIT_ERROR if provided is None else EXIT_RUN, f"{type(exc).__name__}: {exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
