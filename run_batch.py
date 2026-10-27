"""제출용 진입점. 평가자가 저장소 루트에서 실행한다.

    uv run python run_batch.py --input <질문 1건.jsonl> --output <출력 폴더>

본체는 ai/src/watt_ai/core/cli.py 에 있다. 이 파일에는 로직을 넣지 않는다.
"""

from watt_ai.core.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
