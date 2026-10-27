# ai/ — watt_ai (담당: AI)

질의를 해석해 data의 계산 함수를 호출하고, 06 스키마 답을 만든다. **import 가능: `watt_contracts`, `watt_data`.**

## 구조

| 위치 | 채점 경로 | 내용 |
|---|---|---|
| `src/watt_ai/core/cli.py` | O | `run_batch.py` 본체(입력 1줄 JSONL → 답 JSON 1개, 종료 코드·stderr JSON 계약)와 `answer(query_id, question)`(백엔드가 같은 프로세스에서 부르는 진입점) |
| `src/watt_ai/core/planner.py` | O | 질의 → 구조화 계획(설비·기간·지표·연산·묶음) |
| `src/watt_ai/core/answers.py` | O | 계산 결과 → 06 스키마 답. 스키마·수치 추적·caveat 적용 검증 |
| `src/watt_ai/core/config.py` | O | 환경변수(LLM_*)를 읽는 유일한 곳 |
| `src/watt_ai/ext/` | X | 확장 경로(RAG·임베딩·추적). core에서 import 금지 |
| `src/watt_ai/eval/` | X | 공개 20건 일괄 실행·누출 검사. core에서 import 금지 |
| `serving/embed/` | X | 임베딩 서버(KURE-v1, 확장 경로 compose `work` profile) |
| `Dockerfile` | — | `grading` 타깃: core 의존성만 담은 채점 이미지 |

## 규칙

- **core는 숫자를 만들지 않는다.** 숫자는 `watt_data.query` 결과에서만 온다. LLM이 쓴 문장 속 숫자는 `figures`에 있는 값이어야 한다(`answers.py`가 검사).
- **질의 문구·ID 분기 금지.** 설비명은 00 설비마스터에서, 기간·지표 어휘는 일반 규칙으로 해석한다. 특정 공개 질문에 맞춘 정규식·예외 처리를 넣지 않는다.
- LLM 호출은 `config.py`가 읽은 환경변수로만 한다. 프롬프트는 버전을 붙여 `core/prompts/`에 두고 `meta.prompt_version`에 기록한다.
- 채점 경로를 바꾸면 `uv run python -m watt_ai.eval.run_public --report out/public.json`으로 공개 20건을 돌려 분포를 PR에 적는다.
- 공개 질문 원문·정답을 테스트 기대값으로 쓰지 않는다. 테스트는 합성 질의(패러프레이즈)와 독립 계산으로 만든다. `eval/leakage.py`가 검사한다.
