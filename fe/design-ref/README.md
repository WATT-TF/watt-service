# 보령 태양광 PoC 화면 UI 키트 v1.0

React 화면(질의·상세 답변·이력·리포트)을 에임위드 디자인 결에 맞춰 만들 수 있도록, 사내 디자인 시스템에서 이 PoC 화면에 필요한 부분만 추린 키트입니다. 자세한 규칙과 예시는 `사용가이드.html`을 브라우저로 열어 확인하세요.

- 배포: 2026.10.21, ㈜에임위드
- 대상: 보령 태양광 근거형 질의응답 PoC 교육생 팀

## 구성

| 파일 | 내용 |
|---|---|
| `tokens.css` | 색(라이트·다크), 서체 크기, 간격, 모서리, 그림자 변수. 모두 `--poc-`로 시작 |
| `poc-ui.css` | 부품 클래스: 화면 틀, 카드, 버튼, 입력, 상태 칩, 데이터 한계 배지, 표, 근거 목록 |
| `examples/labels.js` | 상태·데이터 한계 코드의 국문 라벨, 숫자·날짜 형식 함수 |
| `examples/AnswerCard.jsx` | 06 스키마 JSON 한 건을 상세 답변 카드로 그리는 React 예시 |
| `사용가이드.html` | 사용 조건, 설치, 색·서체, 부품, 화면 예시, 차트, 화면 문구, 점검표 |

## 빠른 시작

```bash
npm i pretendard lucide-react
```

```js
// src/main.jsx
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "./styles/tokens.css";
import "./styles/poc-ui.css";
```

```html
<body class="poc-app">
```

다크 테마는 OS 설정을 따르며, `document.documentElement.dataset.theme = "dark"`로 바꿀 수 있습니다.

## 사용 조건

1. 이 PoC 화면에만 씁니다. 다른 프로젝트에 쓰거나 다시 배포하지 않습니다.
2. 화면에 회사·제품 로고와 제품명을 넣지 않습니다. 머리글에는 과제명 "보령 태양광 근거형 질의응답 PoC"를 글자로 씁니다(「11_산출물 권리 및 공개 가이드라인」).
3. 화면 캡처·데모 영상을 포함한 외부 공개는 12/1 이후, 에임위드가 통지한 범위 안에서만 합니다.
4. React 화면은 10/27 2회차 관문을 통과한 뒤 시작합니다. 화면은 채점과 무관합니다.
5. 토큰 값을 바꾸지 않습니다. 필요한 색이 없으면 상시 채널(디스코드)에 요청합니다.

## 라이선스 참고

- Pretendard: SIL Open Font License 1.1 (npm 패키지 `pretendard`)
- lucide-react: ISC License
