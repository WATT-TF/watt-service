---
model: sonnet
description: 지금 브랜치 작업을 다음 사람이 이어받을 수 있게 인계 요약을 만든다
---

`git log origin/main..HEAD --oneline`, `git diff --stat origin/main...HEAD`, `git status --short`를 보고 아래 형식으로 작성한다. 파일로 저장하지 말고 답변으로만 준다(PR 본문·디스코드에 붙여 넣는 용도).

```
## 인계: <브랜치>
- 목적:
- 한 것: (커밋 기준, 파일 경로 포함)
- 안 한 것 / 남은 것:
- 검증: 통과 … / 실패 … / 미실행 …
- 다른 영역 영향: (contracts·DB 스키마·환경변수 변경 여부)
- 막힌 것·결정 필요: (있으면 /dec 로 남길 항목)
```

확인하지 않은 내용은 쓰지 않는다. 추정은 "추정"이라고 적는다.
