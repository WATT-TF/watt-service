# be/ — watt_be (담당: Infra/BE)

FastAPI 백엔드. **import 가능: `watt_contracts`, `watt_data`, `watt_ai`.**

- ai는 `watt_be.ports.AgentPort` 인터페이스로만 호출한다. 지금은 같은 프로세스(`InProcessAgent`), 서비스 분리 시 HTTP 어댑터로 교체한다.
- 응답 본문은 `watt_contracts`의 06 스키마를 그대로 쓴다. API 스키마(OpenAPI)는 `uv run python -m watt_be.export_openapi`로 `contracts/api/`에 내보내고 fe가 그것만 본다.
- DB 스키마 소유: `app`(질의 이력·피드백). 데이터 스키마는 읽기 전용 계정으로 조회한다.
- 설정은 `watt_be.settings`(환경변수)에서만 읽는다.
