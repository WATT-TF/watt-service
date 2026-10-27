---
description: phase 문서의 task 하나를 착수한다 (선행 확인 → 브랜치 → Draft PR → 작업 계획)
argument-hint: "<task ID, 예: P1-D02>"
---

대상 task: `$ARGUMENTS`

1. `docs/phases/P*.md`에서 해당 행을 찾는다. 없으면 비슷한 ID를 제시하고 멈춘다.
2. **선행 확인**: 선행 task가 모두 `완료`인지 본다. 아니면 미완료 선행 목록(담당·열린 PR 여부)을 보여 주고 멈춘다. 사용자가 "그래도 진행"이라고 하면 계속한다.
3. **상태 확인**: 이미 `완료`·`보류`면 멈춘다. 같은 ID가 제목에 들어간 열린 PR이 있으면(`gh pr list --search "<ID> in:title"`) 그 PR을 이어서 작업할지 묻는다.
4. **권장 모델 확인**: 영역 `CLAUDE.md`의 권장 모델과 현재 세션 모델이 다르면 한 줄로 알린다.
5. **브랜치**: `git switch main && git pull --ff-only` 후 `<type>/<영역>-<id 소문자>-<짧은-주제>` 생성(예: `feat/data-p1-d02-get-generation`). 결정 task(X)는 `docs/`.
6. **Draft PR**: 빈 커밋 1개(`chore(<영역>): <ID> 착수`) → push → `gh pr create --draft --title "[<ID>] <할 일 요약>"`, 본문에 task 행과 완료 조건을 붙인다. push·PR 생성은 승인 후 실행한다.
7. **작업 계획**: 완료 조건을 체크리스트로 바꿔 제시하고, 영역 `CLAUDE.md` 작업 절차에 따라 구현을 시작한다.
8. **완료 시**(사용자가 마무리를 요청하면): 완료 조건을 하나씩 검증(`/check`, 필요 시 `/run-public`·`data-verifier`·`rule-auditor`) → 같은 PR에서 phase 문서의 해당 행 상태를 `완료`로, 할 일 끝에 PR 번호를 덧붙인다 → `uv run python infra/checks/check_phases.py` 통과 → Ready for review 전환.

결정 task(X)의 산출물은 관련 결정로그의 "확정 결과" 칸과 로드맵·스키마 문서의 🔶 표시 갱신이다. 확정되지 않은 값은 적지 않는다.
