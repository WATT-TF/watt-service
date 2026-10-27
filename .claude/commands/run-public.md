---
model: sonnet
description: 공개 질문 20건을 채점 경로로 실행하고 이전 결과와 비교한다
argument-hint: "[비교할 이전 리포트 경로(선택)]"
---

1. 제공 원본 확인: `uv run python -m watt_data.paths --verify`. 실패하면 멈추고 무엇이 없는지 알린다.
2. 실행: `uv run python -m watt_ai.eval.run_public --report out/public-<시각>.json`
3. 리포트에서 요약한다:
   - status 분포(answered·partial·refused)와 오류(not_implemented·invalid_input·timeout·other_error) 수
   - 문항별 status·data_caveats 표 (질문 원문은 길면 앞 30자만)
   - 누출 검사(`leakage_audit.passed`)와 findings
   - 평균·최대 latency
4. `$ARGUMENTS`로 이전 리포트가 주어졌으면 문항별로 status·figures 값·caveat 변화만 뽑아 보여 준다.

리포트 파일은 커밋하지 않는다(`out/`은 gitignore). 정답 비교가 없으면 "정답표 없음(unverified)"으로 적고 정확하다고 단정하지 않는다.
