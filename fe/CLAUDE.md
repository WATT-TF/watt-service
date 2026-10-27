# fe/ (담당: FE)

React + Vite. 백엔드와는 HTTP(`/api`)로만 통신하고, 타입은 `contracts/api/openapi.json`에서 생성한다.

- 화면 시안·토큰은 `design-ref/`(이전 저장소 `docs/FE`에서 이동). 색·간격은 `src/styles/tokens.css`만 쓴다.
- 답 카드는 `status`(answered·partial·refused)와 `data_caveats`를 반드시 표시한다. 수치는 `figures` 값을 그대로 쓰고 화면에서 다시 계산하지 않는다.
- `npm run lint`, `npm run build`가 통과해야 PR을 올린다.
