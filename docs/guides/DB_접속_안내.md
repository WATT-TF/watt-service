# WATT DB 접속 안내 (팀원용)

> **새 저장소 경로 안내 (2026-10-27):** 이 문서는 이전 저장소(WATT_SERVICE) 기준으로 쓰였다. 경로 대응: `DB/` → `data/db/`, `METADATA/` → `data/evidence/`(생성기 `data/src/watt_data/evidence/build.py`), `watt_common` → `watt_data.evidence`, `scripts/db_*.sql` → `infra/db/`, `scripts/*.sh·*.py` → `infra/scripts/`, `docs/결정로그/` → `docs/decisions/legacy/`. 검증 기록(`results/`, `HANDOVER*.md`)은 옮기지 않았다(이전 저장소 참고).


- 작성: 인프라(양세윤), 2026-10-26
- 상태: **통합 서버(양세윤 GPU 노트북)의 팀원 접속(SSH 터널)을 열었다(2026-10-28).** 접속 방식은 [DEC-20261028-01](../decisions/DEC-20261028-01-공용-서버-SSH-터널-접속.md)(제안), DB 운영 방식·계정은 [legacy DEC-20261026-06](../decisions/legacy/DEC-20261026-06-통합DB-운영과-계정.md)을 따른다. 서버 주소·SSH 계정·비밀번호는 인프라가 따로 전달한다. 이 문서에는 적지 않는다.
- 2026-10-26 변경: 공용 DB에 `<서버 주소>:5432`로 바로 접속하던 안내를 **SSH 터널**로 바꿨다(LAN에는 SSH 포트만 연다).
- 2026-10-28 변경: 터널 개통. 2.2절의 `[계획]` 표시를 뺐다.
- 2026-11-01 변경: 터널로 넘길 수 있는 곳을 DB(5432)·**시연 웹(8080)**으로 바꿨다. MinIO(9000·9001)는 1차에 쓰지 않아 뺐다. 2.2절 설정에서 `19000` 줄 두 개를 지우고 `18080` 줄을 넣는다.
- 문의: 인프라 양세윤

## 1. 어떤 DB에 붙나

| DB | 위치 | 언제 쓰나 |
|---|---|---|
| `watt_poc` | 통합 서버(양세윤 GPU 노트북) **하나만** | 화면·API 연결, 팀 확인, 시연. 공용이라 함부로 바꾸지 않는다 |
| `watt_local` | 각자 PC | 적재·재적재 시험, 마이그레이션 시험, Ouroboros 실행. 망가져도 된다 |

- 서버에 사람별 개인 DB는 만들지 않는다. 실험은 자기 PC의 로컬 DB에서 한다(3절).
- 공용 DB에 직접 SQL로 데이터를 고치지 않는다. 적재·활성화는 공용 적재 절차로만 하고, 초기화는 인프라만 한다.

## 2. 공용 DB(`watt_poc`)에 접속하기

### 2.1 내 역할에 맞는 계정

| 역할 | 계정 | 할 수 있는 것 |
|---|---|---|
| 조회만 (UI, 데이터 확인, LLM) | `watt_readonly` | 모든 스키마 읽기. 쓰기는 막혀 있다 |
| 백엔드 API·worker 개발 | `watt_app` | 데이터 영역 읽기, `app`은 표마다 다르다(질의 이력 `app.qa_history`는 추가·조회만, 문서 `app.documents`는 추가·조회와 삭제 표시 `deleted_at` 수정만, 사용자 `app.users`는 조회만), `rag` 읽기·쓰기, `lg` 사용. 테이블 생성·구조 변경은 불가(인프라가 실행: `app`은 `make db-app-schema`, `rag`는 리뷰한 Alembic) |
| 데이터 적재 | `watt_loader` | 공용 적재 절차에서만 사용. 데이터 스키마의 주인이라 그 안에서 구조 변경도 할 수 있으므로 평소 조회에 쓰지 않는다. 새 스키마는 만들 수 없다 |

관리자 계정(`watt`)은 인프라만 쓴다.

### 2.2 SSH 터널 켜기

공용 DB와 시연 웹은 통합 서버의 `127.0.0.1`에서만 열려 있다. 팀원 PC는 SSH 터널로 들어간다. 터널은 길만 열어 주고, DB 비밀번호는 따로 필요하다. MinIO는 1차에 쓰지 않아 터널로 열지 않는다(5절).

1. 키를 만든다(처음 한 번). **공개 키(`~/.ssh/id_ed25519.pub`)만** 인프라에 보낸다. 개인 키는 보내지 않는다.

```bash
ssh-keygen -t ed25519 -C "<이름>-watt"
```

2. `~/.ssh/config`에 아래를 넣는다. `<서버 주소>`는 인프라가 알려 준다.

WSL2 노트북:

```
Host watt-server
    HostName <서버 주소>
    Port 2222
    User watt-tunnel
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    LocalForward 127.0.0.1:15432 127.0.0.1:5432
    LocalForward 172.17.0.1:15432 127.0.0.1:5432
    LocalForward 127.0.0.1:18080 127.0.0.1:8080
    ServerAliveInterval 30
    ServerAliveCountMax 3
    ExitOnForwardFailure yes
```

맥: 위와 같되 `172.17.0.1` 줄을 뺀다.

3. 쓸 때마다 터널을 켠다. 켜 둔 창은 닫지 않는다.

```bash
ssh -N watt-server
```

- 처음 접속할 때 서버 키 지문이 나오면 인프라가 알려 준 값과 같은지 확인한다.
- `172.17.0.1` 줄은 내 도커 컨테이너에서 공용 DB를 쓰기 위한 것이다. 도커가 꺼져 있으면 터널이 바로 끝나므로 도커를 먼저 켠다.
- 터널을 `0.0.0.0`으로 열지 않는다. 내 노트북을 거쳐 다른 사람이 공용 DB에 닿을 수 있다.
- 15432·18080을 쓰는 이유: 내 PC의 로컬 DB(5432)·웹(8080)과 겹치지 않게.
- 시연 웹: 터널을 켠 채 브라우저에서 `http://localhost:18080`. 공용 앱은 로그인 모드(`session`)라 화면에서 회원가입하거나 전달받은 계정으로 들어간다. 가입한 계정과 질문 기록은 공용 DB에 남는다. 터널 안이라 HTTP여도 오가는 내용은 암호화된다.

### 2.3 접속 정보와 도구별 설정

| 항목 | 값 |
|---|---|
| 호스트 | `127.0.0.1` (터널을 켠 상태에서) |
| 포트 | `15432` |
| DB | `watt_poc` |
| 사용자 | 2.1의 계정 |
| 비밀번호 | 인프라가 따로 전달 |

- 비밀번호는 저장소·채팅방·문서에 남기지 않는다. 자기 PC의 `.env`(커밋 금지)에만 둔다.

**pgAdmin**: Servers 오른쪽 클릭 → Register → Server

| 탭 | 칸 | 값 |
|---|---|---|
| General | Name | 아무 이름 (예: `WATT 공용`) |
| Connection | Host name/address | `127.0.0.1` (pgAdmin을 Docker로 띄웠으면 `host.docker.internal`) |
| Connection | Port | `15432` |
| Connection | Maintenance database | `watt_poc` |
| Connection | Username / Password | 2.1의 계정 / 전달받은 비밀번호 |

**psql**

```bash
psql "postgresql://watt_readonly@127.0.0.1:15432/watt_poc"
```

비밀번호는 프롬프트에서 입력한다. 명령줄 URL에 비밀번호를 넣으면 셸 기록에 남는다.

**코드 (`DATABASE_URL`)**: 자기 `.env`에 둔다.

```dotenv
DATABASE_URL=postgresql://watt_app:<비밀번호>@127.0.0.1:15432/watt_poc
```

- 내 PC의 도커 컨테이너에서 공용 DB를 쓰면 호스트를 `host.docker.internal:15432`로 쓴다(compose에 `extra_hosts: host-gateway` 필요).
- 통합 서버의 compose 안에서 도는 api·worker는 호스트를 `postgres`(서비스 이름)로 쓴다.
- 비밀번호에 `@`·`:`·`/`가 있으면 URL 인코딩이 필요하다. 인프라는 영문·숫자로만 발급한다.

### 2.4 스키마

| 스키마 | 내용 | 만드는 쪽 |
|---|---|---|
| `provided`·`metadata`·`monitoring`·`pipeline` | 데이터 영역(제공 데이터, 근거, 알림, 적재 이력) | 스키마는 관리자가 미리 만들고([`data/db/admin/`](../../data/db/admin/README.md)), 표는 데이터 파트 적재 SQL(`--schema-mode precreated`)이 만든다 |
| `app` | 서비스 데이터(사용자 `app.users`·질의 이력 `app.qa_history`·스크랩·보고서 `app.documents`) | 인프라가 `make db-app-schema`([`infra/db/app_schema.sql`](../../infra/db/app_schema.sql))로 만든다(`make db-init` 뒤) |
| `rag` | 문서 조각·임베딩(`vector(1024)`) | 백엔드 Alembic |
| `lg` | LangGraph 대화 상태 | 체크포인터 `setup()` |

데이터 영역 스키마 이름(`evidence` → `metadata`)은 [DEC-20261026-05](../decisions/legacy/DEC-20261026-05-DB스키마-metadata-이름변경.md)(제안)에 따른다. 로컬 DB(`watt_local`)는 적재 전에는 데이터 영역이 비어 있다. 공용 DB(`watt_poc`)에 무엇이 적재됐는지는 `pipeline.loads`로, 서비스에 쓰는 적재는 `pipeline.active_load`로 확인한다.

## 3. 내 PC에 로컬 DB 띄우기

필요한 것: Docker(맥은 Docker Desktop, Windows는 WSL2 + Docker), `make`.

```bash
cp .env.example .env
```

`.env`에서 최소한 아래 세 비밀번호를 채운다. 영문·숫자로 아무 값이나 넣으면 된다(로컬 전용). `WATT_DB_NAME`은 비워 두면 `watt_local`이다.

```dotenv
WATT_APP_DB_PASSWORD=<아무 값>
WATT_LOADER_DB_PASSWORD=<아무 값>
WATT_READONLY_DB_PASSWORD=<아무 값>
```

```bash
make up
```

```bash
make db-init
```

- `make up`: postgres와 MinIO를 띄우고 버킷을 만든다.
- `make db-init`: 계정 3개와 **서비스 영역**(`app`·`rag`·`lg`) 스키마·권한을 만든다. 데이터 영역(`provided`·`metadata`·`monitoring`·`pipeline`) 스키마는 만들지 않는다. 여러 번 실행해도 결과가 같다.
- 접속: 호스트 `127.0.0.1`, 포트 `5432`, DB `watt_local`. 관리자로 보려면 `make db-psql`.
- 처음부터 다시 하려면 `docker compose --profile app down -v` 후 `make up`. **로컬 DB의 데이터가 모두 지워진다.**

### 3.1 로컬 DB에 데이터 넣기 (데이터 영역, DEC-20261026-06 3-B)

원본 00~04가 필요하다(통합 개발 안내 4.4절, 컨플루언스). 해시를 확인한 폴더를 `.env`의 `WATT_POC_INPUT`에 적는다. 경로에 공백이 없는 WSL 폴더를 권한다.

```bash
make db-prepare
```

```bash
make db-grants
```

```bash
make db-load
```

```bash
make smoke
```

| 명령 | 하는 일 | 실행 계정 |
|---|---|---|
| `make db-prepare` | 데이터 스키마 4개를 만들고 주인을 `watt_loader`로 지정(`data/db/admin/prepare_data_schemas.sql`). `watt_loader`에 DB CREATE는 주지 않는다 | 관리자 |
| `make db-grants` | 권한 점검 → `watt_app`·`watt_readonly`에 데이터 읽기 권한(`data/db/admin/grant_data_read.sql`, 앞으로 만들 표 포함) → 권한 점검 | 관리자 |
| `make db-load` | 권한 점검 → ETL(`--schema-mode precreated`) → `precheck.sql` → `load.sql` → 판정. 기록은 `out/db-load/<UTC시각>/db-load.log` | 관리자(점검), `watt_loader`(적재), `watt_readonly`(판정) |
| `make db-verify` | 적재 판정만. `LOAD_ID=…`를 주거나 빼면 최근 적재 | `watt_readonly` |
| `make smoke` | 권한 점검 + 판정 + `watt_app`·`watt_readonly`가 데이터를 읽을 수 있고 쓰기·구조 변경은 막히는지 | 각 계정 |
| `make db-replay-init` | 리플레이(P3-D01)용 `watt_replay` 계정과 빈 `replay` 스키마. `.env`에 `WATT_REPLAY_MODE=on`·`WATT_REPLAY_DB_PASSWORD`가 있을 때만 실행된다. db-init과 따로라 다른 계정 비밀번호·권한은 바꾸지 않는다(`infra/db/replay_init.sql`) | 관리자 |

- 모두 여러 번 실행해도 결과가 같다. 같은 원본으로 `make db-load`를 다시 하면 같은 `load_id`라 행이 바뀌지 않는다.
- 권한 점검(`infra/db/db_privilege_check.sql`)은 적재 계정에 DB CREATE·관리 속성이 생기거나, 조회 계정에 데이터 쓰기·구조 권한이 있으면(직접·PUBLIC·상속 모두) `DB_PRIVILEGE_CHECK_FAILED`로 멈춘다. 관리자가 원인을 확인할 때까지 넘어가지 않는다.
- 같은 점검이 리플레이 영역도 본다(`infra/db/replay_privilege_check.sql`). `WATT_REPLAY_MODE=off`(기본)이면 이 DB에 `replay` 스키마가 없어야 하고, `on`이면 계정·스키마가 모두 있어야 하며 `watt_app`은 `replay` 표에 직접 쓰지 못하고 요청 함수 `replay.request_step` 하나만 실행할 수 있다. `replay` 안의 표·함수는 모두 `watt_replay` 소유여야 하므로 관리자로 SQL을 돌릴 때는 맨 앞에 `SET ROLE watt_replay;`를 둔다(SECURITY DEFINER 함수는 주인 권한으로 실행된다). SECURITY DEFINER 함수의 `search_path`는 끝이 `pg_temp`여야 한다. 어긋나면 `REPLAY_PRIVILEGE_CHECK_FAILED`. 리플레이 잠금 키는 `87001402`(적재·활성화 `87001401`과 다름)
- app 표 점검(`infra/db/app_privilege_check.sql`, `make db-app-schema` 끝과 smoke)은 표마다 정한 권한만 있는지 본다. `watt_app`은 이력 추가·조회, 문서 추가·조회와 `deleted_at` 열 수정, 사용자 조회만, `watt_readonly`는 조회만(비밀번호 해시 제외), 그 밖의 `app` 표는 두 계정 모두 조회까지만이다. 열 단위 쓰기 부여와 `app` 기본 권한(새 표에 자동 부여)도 잡는다. 쓰기가 필요한 새 표는 `app_schema.sql`과 점검 파일에 표마다 적는다. 어긋나면 `APP_PRIVILEGE_CHECK_FAILED`. smoke 6단계는 같은 제한을 실제 문장으로 한 번 더 확인하고, 문서 삭제 표시는 실제로 되는지도 본다. 문서 삭제는 DB가 행을 가리지 않으므로(열 권한) 본인 문서만·자동 보고서 제외는 be 쿼리 조건으로 막는다
- 판정(`infra/scripts/db_verify_gate.py`)은 `data/db/verify.sql`을 실행해 남기고, 적재 행 1건·`VALIDATED`·"0행이어야 함" 쿼리 4개가 모두 0행이 아니면 `DB_VERIFY_FAILED`로 멈춘다.
- 검토 표시(`REVIEWED`)와 서비스 지정(`data/db/activate.sql`)은 사람이 검토한 뒤에 따로 한다([`data/db/admin/README.md`](../../data/db/admin/README.md) 3절 8·9단계). 공용 DB(`watt_poc`)에는 인프라가 공용 적재 절차로만 실행한다.

## 4. 접속이 안 될 때

| 증상 | 확인할 것 |
|---|---|
| `Connection refused` / 시간 초과 (공용) | 터널(`ssh -N watt-server`)이 켜져 있는지 먼저 확인. 노트북이 잠들거나 Wi-Fi가 바뀌면 끊긴다. 터널이 안 켜지면 서버가 켜져 있는지 인프라에 문의 |
| 터널을 켤 때 `Address already in use` / `cannot listen to port` | 15432·18080을 다른 프로그램이 쓰는 중이거나 터널이 이미 켜져 있다. `172.17.0.1` 줄에서 나면 도커를 먼저 켠다 |
| 터널을 켤 때 `Permission denied (publickey)` | 공개 키가 서버에 등록됐는지 인프라에 확인 |
| 터널을 켤 때 `kex_exchange_identification: Connection closed by remote host` | 서버까지는 닿았지만 서버 쪽 포트 전달이 끊긴 상태다(서버 재부팅 뒤 흔함). 내 PC 문제가 아니니 인프라에 알린다 |
| `Connection refused` (로컬) | `make up`을 했는지, `docker compose --profile app ps`에서 postgres가 healthy인지 |
| `password authentication failed` | 계정 이름과 비밀번호. 로컬은 `.env` 값, 공용은 전달받은 값 |
| `database "watt_poc" does not exist` (로컬) | 로컬 DB 이름은 `watt_local`이다 |
| `permission denied` | 계정 권한 밖의 작업이다(2.1). 필요한 권한은 인프라에 요청 |
| `cannot execute ... in a read-only transaction` | `watt_readonly`는 읽기 전용이다 |
| 로컬 5432 포트가 이미 쓰임 | `.env`에 `POSTGRES_PORT=5433` 등으로 바꾸고 `make up` |
| pgAdmin을 Docker로 띄움 (로컬) | 호스트를 `host.docker.internal`로 |

## 5. 파일 저장소(MinIO)

- 로컬: 웹 콘솔 `http://127.0.0.1:9001`, 계정은 `.env`의 `MINIO_ROOT_USER`·`MINIO_ROOT_PASSWORD`(비우면 로컬 기본값). 버킷 `docs`·`reports`·`raw`, 모두 버전 관리가 켜져 있다.
- 공용 서버: **1차에는 쓰지 않는다.** 터널로 열지 않는다(2026-11-01부터, [DEC-20261028-01](../decisions/DEC-20261028-01-공용-서버-SSH-터널-접속.md) 변경 이력). 쓰게 되면 용도별 계정(앱용·조회용)과 함께 다시 연다 [계획]. 구성은 [DEC-20261026-07](../decisions/legacy/DEC-20261026-07-MinIO-이미지와-버킷.md)(제안).
