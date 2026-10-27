---
model: sonnet
description: 바뀐 영역을 찾아 필요한 검사를 돌리고 통과/실패/미실행으로 보고한다
argument-hint: "[비교 기준 브랜치, 기본 origin/main]"
---

기준: `${ARGUMENTS:-origin/main}`

1. `git diff --name-only <기준>...HEAD` 와 `git status --short` 로 바뀐 파일을 모으고 영역(contracts·data·ai·be·fe·infra·docs)별로 나눈다.
2. 항상 실행:
   - `uv run python infra/checks/check_repo.py`
   - `uv run python infra/checks/check_architecture.py`
3. 파이썬 영역(contracts·data·ai·be)이 바뀌었으면:
   - `uv run ruff check .` 와 `uv run ruff format --check .`
   - 바뀐 영역의 `uv run pytest <영역>/tests`. contracts가 바뀌었으면 전체 `uv run pytest`.
4. 채점 경로(`run_batch.py`, `ai/src/watt_ai/core/`, `data/src/watt_data/query/`, `data/src/watt_data/paths.py`, `contracts/`)가 바뀌었으면:
   - 제공 원본이 있으면 `uv run python -m watt_ai.eval.run_public --report out/public-$(date +%H%M%S).json` 을 돌리고 status 분포·오류 수·누출 검사 결과를 적는다. 원본이 없으면 "미실행(원본 없음)"으로 적는다.
5. fe가 바뀌었으면 `npm --prefix fe run lint` 와 `npm --prefix fe run build`.

마지막에 표 하나로 보고한다: | 검사 | 결과(통과/실패/미실행) | 비고 |. 실패는 원인 한 줄과 해당 파일:줄을 적는다. 돌리지 않은 검사를 통과로 적지 않는다.
