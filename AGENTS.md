# 코딩 에이전트 안내 (Codex 등)

이 저장소의 규칙은 Claude Code와 같은 파일을 쓴다. 작업 전에 반드시 읽는다.

1. 루트 [`CLAUDE.md`](CLAUDE.md) — 과제 불변 규칙, 저장소 지도, 명령, 작업 방식
2. 작업하는 폴더의 `CLAUDE.md` — `data/`, `ai/`, `be/`, `fe/`, `infra/`
3. 담당자별 사용법: [`docs/guides/하네스_사용법.md`](docs/guides/하네스_사용법.md)
4. 변경 후 `make check` (영역 경계·위생 검사 + ruff + pytest). 결과는 통과·실패·미실행으로 나눠 보고한다.

push·PR 병합·공용 DB 작업은 지시받은 범위에서만 한다.
