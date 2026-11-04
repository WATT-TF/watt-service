# ai/ — watt_ai (담당: 강건재·이주영)

> 권장 모델: **Opus** (채점 경로·프롬프트·도구 정의). 공개 20건 실행·요약만 `/run-public`(Sonnet).

질의를 해석해 data의 계산 함수를 호출하고, 06 스키마 답을 만든다. **import 가능: `watt_contracts`, `watt_data`.**

## 구조

| 위치 | 채점 경로 | 내용 |
|---|---|---|
| `src/watt_ai/core/cli.py` | O | `run_batch.py` 본체. 입출력만(입력 1줄 JSONL → 답 JSON 1개, 종료 코드·stderr JSON 계약). `answer`·`AnswerError`는 `service`에서 다시 내보낸다(백엔드 진입점) |
| `src/watt_ai/core/service.py` | O | 채점 경로 조립: 제공 데이터·LLM 계획기(주)·규칙 계획기(예비)·인자 검증 → `pipeline.run`, 실패 → 종료 코드(3·5·6·7·8) |
| `src/watt_ai/core/planning/rules.py` | O | 규칙 기반 해석기(이전 `planner.py`). **P1부터 예비 경로**(LLM이 유효한 도구 계획을 못 낼 때만). 지원 기간은 `watt_data.query.selection`의 `SUPPORTED_START/END`를 쓴다 (DEC-20261027-03) |
| `src/watt_ai/core/hints.py` | O | 결정론적 헬퍼: 설비 별칭 → 설비 ID, 질문 속 기간 표현 → 시작·끝 날짜. 규칙 해석기와 LLM 힌트·인자 검증이 같이 쓴다 |
| `src/watt_ai/core/answers.py` | O | 계산 결과 → 06 스키마 답. 스키마·수치 추적·caveat 적용 검증 |
| `src/watt_ai/core/config.py` | O | 환경변수(LLM_*)를 읽는 유일한 곳 |
| `src/watt_ai/ext/` | X | 확장 경로(RAG·임베딩·추적). core에서 import 금지 |
| `src/watt_ai/eval/` | X | 공개 20건 일괄 실행·누출 검사. core에서 import 금지 |
| `serving/embed/` | X | 임베딩 서버(KURE-v1, 확장 경로 compose `work` profile) |
| `Dockerfile` | — | `grading` 타깃: core 의존성만 담은 채점 이미지 |

## 목표 모듈 구조 (P1에서 분리)

```
watt_ai/core/
├─ cli.py            입출력만: 입력 JSONL 파싱 → service.answer → 답 JSON 쓰기·종료 코드
├─ service.py        조립: Frames·계획기(LLM 주 + 규칙 예비)·인자 검증 → pipeline, PipelineError → 종료 코드
├─ pipeline.py       흐름 제어: 계획 → 실행 → 재계획 1회 → 예비 경로 1회 → 판정 → 조립 → 검증, 시도 기록(Trace)
├─ attempts.py       계획 시도 기록(Attempt·Trace, 추적 로그 재료)
├─ stage_timing.py   처리 단계 시간(도구·응답·검증, `Trace.timing` → 검증로그 L3). 기록만, `logs/`·답 JSON에는 넣지 않음
├─ count_check.py   실행 후 판정: 최종 계획이 "N기" 설비를 다 계산했는지(빠지면 차단)
├─ substitution.py   예비 경로 대체 판정: 규칙 호출이 오류 호출의 요청 부분(도구·지표·기간·설비)을 전부 대신하는지
├─ hints.py          결정론적 헬퍼: 설비 별칭 → ID 후보, "N기" 해석
├─ hints_period.py   결정론적 헬퍼: 기간 파싱
├─ planning/
│  ├─ base.py        Planner Protocol, ToolCall 타입
│  ├─ llm.py         LLM 도구 계획(주 경로). 실패는 PlanUnavailable.reason = connection·timeout·bad_response·empty_plan
│  ├─ arg_check.py   LLM 계획 인자 검증(힌트와 어긋난 설비·기간·본부 범위, 힌트와 어긋난 refuse만 계획). 재계획 기회가 남은 LLM 계획에만, 지적만으로 차단하지 않음
│  ├─ timed.py       계획 LLM 호출 시간 측정 감싸개(`llm_latency_ms`)
│  ├─ tool_defs.py   LLM 도구 정의 = registry.declarations() 복사본(구현된 도구만)
│  ├─ rules.py       규칙 해석기(예비 경로, 이전 planner.py)
│  ├─ scope_vocab.py 범위 밖 어휘 한 곳(규칙 해석기·인자 검증·학습 데이터 생성 공용)
│  └─ rules_plan.py  규칙 해석 결과 → 도구 호출 계획(`RulesPlanner`, 지표 → 도구 표 `BUILDERS`)
├─ llm/client.py     OpenAI 호환 클라이언트(공급자 교체 = 어댑터 추가). 실패는 LLMError.reason = connection·timeout·bad_response
├─ llm/reply.py      응답 message → 도구 호출 목록(순수 함수)
├─ execution.py      ToolCall → watt_data.query 레지스트리 실행
├─ assembly.py       ToolResult 병합 → 06 답(figures·evidence·status)
├─ derived.py        파생 차·비율 figure(같은 종류 호출 정확히 2개, 계산은 data 순수 함수)
├─ contribution.py   기여 분석 figure(월별 시계열 정산액·발전량·SMP 각 1개, 계산은 data 순수 함수)
├─ figures.py        figure 한 줄 타입
├─ summary.py        템플릿 3문장 요약(status별 문장 구성)
├─ summary_basis.py  요약의 계산 기준 절(산식·누락/포함 설비·조건·관측 기준·도구 안내)
├─ summary_format.py 요약 표시 형식(단위별 자릿수·쉼표·기간 표기)
├─ composer.py       LLM 서술(확장용 구성, `LLM_COMPOSER_MODEL` 지정 시만 — 채점용은 템플릿, DEC-20261103-02): 숫자 가린 템플릿 요약을 다시 쓰고, 검증 실패면 템플릿
├─ narration.py      서술 숫자 가림·복원(`[[n]]` 자리표시자, 항목 이름·기호·주장 어휘가 템플릿과 다르면 버림). 순수 함수
├─ refusal_text.py   거부 사유·대안 문장(제공 데이터 메타정보에서만)
├─ answers.py        06 검증 진입점(스키마·수치 추적·caveat 일관성 묶음)
├─ trace.py          요약 숫자 추적(계산 수치 반올림 일치·기간/설비는 요청 인자·evidence·데이터 기간)
├─ caveat_check.py   caveat 일관성(status·figures와 모순, 판정기 caveat와 일치)
├─ validation_context.py  요청 인자·Frames에서 추적 재료(TraceContext) 조립
├─ block_reason.py  답을 내지 못한 사유(코드·문장, stderr·로그 공용). 예외 원문은 넣지 않는다
├─ runlog.py         logs/ JSONL(문항당 1줄, `<output>/logs/run.jsonl`). `cli`에서만 부른다
├─ config.py         환경변수
└─ prompts/          plan_v1.md 등(버전 관리)
```

## 규칙

- **core는 숫자를 만들지 않는다.** 숫자는 `watt_data.query` 결과에서만 온다. LLM이 쓴 문장 속 숫자는 `figures`에 있는 값이어야 한다(`answers.py`가 검사).
- **질의 문구·ID 분기 금지.** 설비명은 00 설비마스터에서, 기간·지표 어휘는 일반 규칙으로 해석한다. 특정 공개 질문에 맞춘 정규식·예외 처리를 넣지 않는다.
- LLM 호출은 `config.py`가 읽은 환경변수로만 한다. 프롬프트는 버전을 붙여 `core/prompts/`에 두고 `meta.prompt_version`에 기록한다.
- 채점 경로를 바꾸면 `uv run python -m watt_ai.eval.run_public --report out/public.json`으로 공개 20건을 돌려 분포를 PR에 적는다. 문항별 로그는 리포트 옆 `out/public.run.jsonl`에 모인다.
- 공개 질문 원문·정답을 테스트 기대값으로 쓰지 않는다. 테스트는 합성 질의(패러프레이즈)와 독립 계산으로 만든다. `eval/leakage.py`가 검사한다.

## 작업 절차

**도구 연결·질의 해석 변경**
1. 필요한 계산이 `watt_data.query`에 없으면 data 담당에게 요청한다(ai에서 직접 계산하지 않는다).
2. 도구 정의(이름·인자 스키마·설명)와 질의 → 도구 계획을 `core/`에 둔다. 복합 질의는 도구를 여러 번 부르고 figures·evidence를 합친다.
3. LLM은 `config.llm_settings().model_for("tool"|"composer"|"verifier")`로만 고른다. 프롬프트 파일은 `core/prompts/<이름>_v<번호>.md`, 바꾸면 버전을 올린다.
4. 합성 패러프레이즈 테스트(공개 질문 원문 금지)를 추가하고 `make check`.
5. `/run-public`으로 공개 20건 분포·오류·응답시간을 PR에 적는다. 채점 경로 PR은 `rule-auditor`로 판정기준 점검, 수치가 바뀌었으면 `data-verifier`로 재계산 대조.

**모델 비교**: 같은 커밋·같은 프롬프트로 모델만 바꿔 `run_public`을 돌리고 정확도·한계·거부·스키마 통과·평균 응답시간을 한 표로 남긴다(리포트용, 멘토 요구). 표는 `make score REPORTS="out/public-a.json out/public-b.json"`로 만든다. 모델은 리포트의 `recorded_models`(응답에 기록된 값)로 확인하고, `single_version`이 거짓이거나 비교 불가로 나온 리포트는 비교에 쓰지 않는다.
