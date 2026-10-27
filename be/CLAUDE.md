# be/ — watt_be (담당: Infra/BE)

> 권장 모델: 엔드포인트·이력 저장 **설계**는 Opus, 정해진 설계대로 구현·테스트는 Sonnet.

FastAPI 백엔드. **import 가능: `watt_contracts`, `watt_data`, `watt_ai`.**

- ai는 `watt_be.ports.AgentPort` 인터페이스로만 호출한다. 지금은 같은 프로세스(`InProcessAgent`), 서비스 분리 시 HTTP 어댑터로 교체한다.
- 응답 본문은 `watt_contracts`의 06 스키마를 그대로 쓴다. API 스키마(OpenAPI)는 `uv run python -m watt_be.export_openapi`로 `contracts/api/`에 내보내고 fe가 그것만 본다.
- DB 스키마 소유: `app`(질의 이력·피드백). 데이터 스키마는 읽기 전용 계정으로 조회한다.
- 설정은 `watt_be.settings`(환경변수)에서만 읽는다.

## 작업 절차

**API 추가·변경**
1. `app.py`에 라우터를 추가한다. ai 호출은 `AgentPort`로만, 응답 본문은 06 스키마를 그대로 쓴다.
2. `be/tests/`에 `FakeAgent`로 테스트(실제 ai 결과는 원본 있을 때만).
3. push하면 `contracts/api/openapi.json`이 자동 갱신된다(로컬은 `make openapi`). fe 담당에게 바뀐 경로·필드를 알린다.

**추적성(멘토 필수 요구)**: 질의·답·보고서는 DB `app` 스키마에 질문, 06 답 전체, 모델·프롬프트 버전, 도구 호출, 검증 결과, 시각을 함께 저장한다. 저장 없이 답만 돌려주는 API를 만들지 않는다.
