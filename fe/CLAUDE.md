# fe/ (담당: FE)

> 권장 모델: 화면 구성 **설계**는 Opus, UI 키트를 따르는 화면 구현은 Sonnet.

React + Vite(JSX). 백엔드와는 HTTP(`/api`)로만 통신하고, 엔드포인트·본문 형식은 `contracts/api/openapi.json`(자동 생성)을 따른다.

- 화면 시안·사용가이드는 `design-ref/`(에임위드 UI 키트 v1.0, 이 PoC 화면에만 사용). 색·간격은 `src/styles/tokens.css`·`poc-ui.css` 변수만 쓴다.
- 화면에 회사·제품 로고와 제품명을 넣지 않는다. 머리글은 과제명 "보령 태양광 근거형 질의응답 PoC"(11 산출물 가이드라인).
- 개발: `npm --prefix fe install` → `make api`(백엔드) + `make web`(Vite, /api 프록시).
- 답 카드는 `status`(answered·partial·refused)와 `data_caveats`를 반드시 표시한다. 수치는 `figures` 값을 그대로 쓰고 화면에서 다시 계산하지 않는다.
- `npm run lint`, `npm run build`가 통과해야 PR을 올린다.

## 작업 절차

**화면 추가**
1. `design-ref/`의 시안(질의·상세 답변·이력·리포트·상태별 카드)과 `사용가이드.html` 규칙을 먼저 본다.
2. API 형식은 `contracts/api/openapi.json`을 따른다. 필요한 필드가 없으면 be 담당에게 요청한다(화면에서 계산·가공해 숫자를 만들지 않는다).
3. 답 화면에는 status·data_caveats·근거를 항상 보이고, "이 답이 어떻게 나왔는지"(도구 호출·검증 결과)로 가는 경로를 둔다(멘토 필수 요구).
4. `npm run lint`·`npm run build` 통과 후 PR, 화면 캡처를 PR 본문에 붙인다.
