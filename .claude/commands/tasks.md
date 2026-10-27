---
model: sonnet
description: phase task 현황 — 착수 가능·진행 중(열린 PR)·막힘·완료를 담당자·단계별로 보여 준다
argument-hint: "[담당자 이름 | P1 | P2 | P3] (생략 시 전체)"
---

필터: `$ARGUMENTS`

1. `docs/phases/P*.md`의 task 표를 읽는다(필터가 이름이면 담당 칸에 포함된 행, 단계면 그 파일).
2. 열린 PR 목록(`gh pr list --state open --json number,title,isDraft,author,url`)에서 제목의 `[P?-??]` ID를 뽑아 task와 연결한다.
3. 각 task를 분류한다.
   - **진행 중**: 상태 `대기` + 연결된 열린 PR 있음 (Draft 여부 표시)
   - **착수 가능**: 상태 `대기`, 열린 PR 없음, 선행 모두 `완료`
   - **막힘**: 상태 `대기`, 선행 중 미완료 있음 → 막고 있는 선행 ID와 그 담당
   - **완료** / **보류**
4. 표 하나로 출력: | 분류 | ID | 담당 | 할 일(앞 40자) | 기한 | PR·막는 선행 |. 기한이 오늘(Asia/Seoul) 이전인데 완료가 아닌 행은 "기한 초과"로 표시.
5. 마지막 줄에 단계별 완료율(완료/전체)과, 지금 가장 많은 task를 막고 있는 선행 task 1~3개를 적는다.

파일을 수정하지 않는다.
