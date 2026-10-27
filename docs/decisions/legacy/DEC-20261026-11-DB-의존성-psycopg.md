# DEC-20261026-11 — DB 의존성(psycopg 3)을 `pyproject.toml`의 `db` 그룹으로 추가
- 상태: **논의 중**. 데이터(어채은)·인프라(양세윤) 합의 완료(2026-10-26, 사용자 전달: D안). `CONTRIBUTING.md` 수정 범위 표의 "공통 실행 명령·검사 규칙" 확인 주체(인프라 리드·규칙 작성자)가 OK해 병합을 진행한다. 백엔드·LLM·UI 확인 기록이 없어 결정로그 상태값 `승인`으로는 적지 않는다. 선행 조건(아래 `tests/test_db_python.py` 수정)은 PR #15로 충족했다(`main` `c68fd78`). 구현은 PR #16(`work/infra-deps` → `work/infra`)
- 제안자 / Jira 일감: 양세윤(인프라 결정 리드) / 미정
- 작성일: 2026-10-26
- 관련 이슈 / 작업 문서: [통합 개발 안내](../개발통합/README.md) 9절 16번("psycopg가 `pyproject.toml`에 없음"), [인프라 개발 안내](../개발통합/인계/인프라.md) 2절·8절 5번·11절 4번, `DB/repository.py`(psycopg 3), `DB/test_db_contract.py`, `DB/scripts/db_python.sh`(`DB_PY`), `Dockerfile`(`grading` 단계)
- 영향을 받는 분야·작업자: 인프라(양세윤, 의존성·이미지), 데이터(어채은, DB 코드·DB 테스트 작성자), 백엔드(담당 확정 대기, `DB/repository.py` 사용 예정), LLM·UI(`uv sync` 결과에 패키지 3개가 늘어남)

## 결정이 필요한 이유

`DB/repository.py`와 DB 계약 테스트(`DB/test_db_contract.py`)는 psycopg 3을 쓰는데, `pyproject.toml`에는 없다. 지금은 각자 저장소 밖에 가상환경을 따로 만들어 `DB_PY`로 지정한다. 그래서 다음 문제가 있다.

| 문제 | 내용 |
|---|---|
| 준비 방법이 사람마다 다름 | psycopg 버전이 고정되지 않는다. 데이터 쪽 기록은 3.2.3, 다른 환경은 그때그때 최신 |
| 백엔드가 쓸 의존성이 없음 | 백엔드는 `DB/repository.py`로 DB를 읽는다. 백엔드 작업이 시작되면 어차피 넣어야 한다 |
| CI의 DB 검증 준비 | CI에 DB 검증을 넣으려면(인프라 개발 안내 8절 5번) 고정된 의존성이 먼저 있어야 한다 |

지금은 백엔드·LLM·UI가 아직 `uv.lock`을 바꾸지 않았다. 지금 넣으면 lock 파일 충돌 없이 한 번에 바꿀 수 있다.

## 선택지와 영향

| 항목 | A. 그대로(저장소 밖 venv, `DB_PY`) | B. 기본 의존성(`[project].dependencies`) | C. 선택 의존성(`[project.optional-dependencies] db`) | **D. 의존성 그룹 `db` + `dev`가 포함 (제안)** |
|---|---|---|---|---|
| 개발자 `uv sync --locked` | 없음 | 설치 | 없음(`--extra db` 필요) | **설치** |
| 채점 이미지(`Dockerfile` `grading`, `--no-dev`) | 없음 | **설치됨**(채점 경로에 DB 라이브러리를 두지 않는 원칙과 어긋남) | 없음 | **없음**(지금과 같음) |
| 나중 백엔드 이미지 | 따로 설치 | 설치 | `--extra db` | `--no-dev --group db` |
| 버전 고정 | 없음 | `uv.lock` | `uv.lock` | `uv.lock` |
| 판단 | 문제 그대로 | 채점 이미지가 바뀌어 제외 | 개발자가 플래그를 잊으면 빠짐. 패키지 배포용 기능이라 이 저장소와 맞지 않음 | **제안** |

### D안 내용 (`work/infra-deps`)

```toml
[dependency-groups]
db = ["psycopg[binary]>=3.2,<3.3"]
dev = [{ include-group = "db" }]
```

| 항목 | 값 |
|---|---|
| 버전 범위 | `>=3.2,<3.3`. 데이터 쪽 검증 기록(3.2.3)과 같은 3.2대. lock은 3.2.13 |
| `uv.lock`에 늘어나는 패키지 | `psycopg`, `psycopg-binary`(3.2.13), `tzdata`(Windows에서만 설치) |
| 바뀌지 않는 것 | `CONTRIBUTING.md`의 준비 명령(`uv sync --locked`), 채점 이미지, `DB_PY` 규칙과 PG16 스크립트, `make` 명령 |
| 채점 경로 | Docker 채점(A01 1건)은 `grading` 이미지(`--no-dev`)라 psycopg가 없다. uv 채점(26건)은 팀 노트북의 `uv sync` 환경에서 돌아 psycopg가 **설치돼 있다**. 채점 코드(`run_batch.py`, `wattt/`)는 표준 라이브러리·`jsonschema`·`wattt`만 import하고 psycopg는 import하지 않으므로 결과·응답시간·외부 접속에 영향이 없다. uv 채점 환경도 DB 라이브러리 없이 맞추려면 채점 전에 `uv sync --locked --no-dev`를 쓴다(선택) |
| `DB_PY` | 바꾸지 않는다. 다만 `uv sync --locked` 뒤에는 저장소 가상환경의 Python(`DB_PY=.venv/bin/python`)을 줄 수 있다(아래 검증). 저장소 밖 venv를 따로 만들 필요가 없어진다 |
| DB 계약 테스트 | psycopg가 있어도 `DATABASE_URL`·`LOAD_ID`가 없으면 그대로 skip한다(`DB/test_db_contract.py`). 필수 검사의 "DB 없이 돌리면 계약 테스트 7개 skip" 설명은 그대로 맞다 |

### 선행 조건: `tests/test_db_python.py` 수정 (데이터) → 충족(PR #15)

D안을 적용한 상태에서 [로컬] preflight를 돌리면 **신규 실패 2건**이 생긴다. `tests/test_db_python.py::test_invalid_python_has_no_side_effects[no_module-…]`(PG16 스크립트 2개)다. 이 테스트는 "psycopg가 없는 Python"으로 `sys.executable`(pytest를 돌리는 Python)을 쓰는데, D안에서는 그 Python에 psycopg가 있다. 그래서 스크립트가 멈추지 않는다. 같은 커밋에서 psycopg를 지우면(`uv sync --locked --no-dev`) 10개 모두 통과한다.

`db`를 `dev`에 넣지 않고 선택 그룹으로만 두어도 해결되지 않는다. 한 번 `uv sync --group db`나 `uv run --group db`를 쓰면 psycopg가 가상환경에 남고, `uv run`은 남은 패키지를 지우지 않아 같은 실패가 난다. 원인은 테스트가 실행 환경에 기대는 데 있다.

| 항목 | 내용 |
|---|---|
| 수정 제안 | `no_module` 경우에 `sys.executable` 대신, 테스트 안에서 `python -m venv --without-pip`로 만든 빈 가상환경의 Python을 쓴다. psycopg가 없는지 테스트가 먼저 확인한다. 네트워크는 필요 없다 |
| 확인 | [로컬] 수정한 사본을 psycopg가 있는 환경에서 돌려 10개 모두 통과 |
| 담당 | 데이터(어채은, 테스트 작성자). 검사 규칙을 완화하는 것이 아니라 "psycopg 없는 Python"을 실행 환경과 상관없이 만드는 수정이다 |
| 순서 | 테스트 수정이 먼저 병합된 뒤 이 결정을 적용한다. 그 전까지 이 브랜치의 PR은 draft |
| 결과 | **충족.** PR #15(어채은, `5e09bf0` 테스트·`bacca37` 기록, `main` 병합 `c68fd78`)가 `no_module`에서만 빈 venv를 만들어 쓰도록 고쳤다. 이 브랜치에 `main`을 합친 뒤(`e6de942`) psycopg가 있는 환경에서 10개 모두 통과했다(아래 검증) |

### 검증 ([로컬] WSL2, 2026-10-26, 대상 커밋 `e6de942`)

`WATT_POC_INPUT`에는 해시를 확인한 원본 00~04 폴더를 지정했다. 공용 DB(`watt_poc`)·서버에는 연결하지 않았다.

| 검사 | 명령 | 결과 |
|---|---|---|
| 설치 | `uv sync --locked` | psycopg 3.2.13 설치 |
| 사전 검사 테스트 | `uv run pytest -q tests/test_db_python.py` | 10 passed |
| preflight | `uv run python scripts/preflight.py` | `PREFLIGHT_OK`(232 passed) |
| DB 테스트 | `uv run python -m unittest discover -s DB -p 'test_*.py'` | 49개 OK, skip 7(계약 테스트, `DATABASE_URL`·`LOAD_ID` 없음. 미실행) |
| 문서 | `uv run python scripts/check_docs.py` | `CHECK_DOCS_OK` errors=0 warnings=0 |
| 채점 이미지와 같은 설치 | `uv sync --locked --no-install-project --no-dev`(저장소 밖 임시 venv) | `import psycopg` 실패(`ModuleNotFoundError`). 채점 이미지에 들어가지 않음 |
| PG16 적재·계약 테스트 | `DB_PY=.venv/bin/python bash DB/scripts/pg16_check.sh '<원본>' METADATA/results '<저장소 밖 새 로그>'` | 9단계 모두 통과, 계약 테스트 8/8, `load_id` `002f1165511c773d3041fef1073a3469d8531c7949249c955d5b9ee64c9e31c7`(데이터 기록과 같음). 컨테이너 증감 0. 로그는 개인 경로가 있어 커밋하지 않음(SHA-256 `b761413a8510372f6bd76a40618d839b5514c750f4d0afc6a0c724ec307bee06`) |

데이터 쪽 기존 기록은 psycopg 3.2.3이고, 이 검증은 lock의 3.2.13이다.

### 이 결정에 넣지 않은 것 (후속)

| 항목 | 이유·시점 |
|---|---|
| `make smoke`에서 DB 계약 테스트 실행 | smoke 동작이 바뀌어 다시 검증해야 한다. CI의 DB 검증과 함께 또는 별도 제안 |
| CI의 DB 검증(인프라 개발 안내 8절 5번) | CI 활성화 결정 뒤 |
| 백엔드 이미지 단계 | 백엔드 담당 확정 뒤. 이 결정의 `db` 그룹을 쓴다 |
| `DB_PY` 기본값 변경 | `DB/`는 데이터 파트 파일이다. 바꾸려면 데이터 리드에게 따로 제안 |
| 통합 개발 안내 9절 16번 상태 갱신 | 문서 담당자가 승인·병합 뒤 갱신 |

## 의견 및 승인
| 분야/역할 | 검토자 | 의견·OK 여부 | 날짜 |
|---|---|---|---|
| 인프라 | 양세윤 | **OK**(제안·결정 리드). D안 | 2026-10-26 |
| 데이터 | 어채은 | **OK**(D안, 사용자 전달). 선행 테스트 수정은 PR #15로 반영 | 2026-10-26 |
| 백엔드 | 담당 확정 대기 | 확인 대기 | |
| LLM | 강건재 / 이주영 | 영향 작음(설치 패키지 3개 늘어남). 확인 대기 | |
| UI | 오희택 | 영향 작음(설치 패키지 3개 늘어남). 확인 대기 | |

## 결정 및 적용
- 결정 내용: D안. psycopg 3(`psycopg[binary]>=3.2,<3.3`)을 `pyproject.toml`의 `db` 의존성 그룹으로 넣고 `dev`가 포함한다. 채점 이미지(`--no-dev`)에는 넣지 않는다(데이터·인프라 합의, 백엔드·LLM·UI 확인 대기)
- 결정 근거: 준비 방법·버전을 `uv.lock`으로 통일하고, 채점 이미지는 그대로 두며, 백엔드·CI가 쓸 의존성을 미리 둔다. 선행 테스트 수정(#15) 뒤 [로컬] 검증 통과
- Confluence 최종 기록 링크: 없음
- Confluence 업로드 날짜: 없음
- 반영할 코드·문서·Seed: `pyproject.toml`, `uv.lock`, [인프라 개발 안내](../개발통합/인계/인프라.md) 2절. 승인 뒤 통합 개발 안내 9절 16번
- 적용 확인자 / 날짜: 양세윤 / 2026-10-26. `work/infra` 반영은 PR #16. `main` 반영은 `work/infra` → `main` PR 뒤 기록
