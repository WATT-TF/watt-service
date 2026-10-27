---
model: opus
description: 팀 결정로그(DEC) 초안을 docs/decisions/에 만든다
argument-hint: "<결정 주제 한 줄>"
---

주제: $ARGUMENTS

1. `docs/decisions/`에서 오늘 날짜(Asia/Seoul) DEC 번호 중 가장 큰 것을 찾아 다음 번호를 정한다. 형식: `DEC-YYYYMMDD-NN-<짧은-주제>.md`.
2. `docs/decisions/TEMPLATE.md`를 그대로 따라 채운다. 모르는 칸(승인자·시각 등)은 추측하지 말고 `미정`으로 둔다.
3. 상태는 `제안`으로 시작한다. 근거가 되는 과제 문서(07 명세서·14 판정기준 등)는 절 번호까지 적는다.
4. `docs/decisions/README.md` 표에 한 줄 추가한다.
5. 파일 경로와, 누가 확인해야 하는지(영향 영역 담당)를 알려 준다. 커밋은 하지 않는다.
