# 시연 앱 새 PC에서 세우기 (확장 경로)

- 작성: 인프라(양세윤), 2026-11-03 · 갱신 2026-11-04(모델을 [DEC-20261103-02](../decisions/DEC-20261103-02-LLM-서술-대-템플릿-채택.md) 확장용 구성으로) · task P1-I03
- 무엇: 화면(web)·API(api)·DB(postgres)·MinIO를 **새 PC에 처음부터** 세운다. 설정과 순서는 11/03 공용 시연 서버 배포와 같고, 모델은 11/04 공용 서버와 같다
- 채점 경로(`run_batch.py`, DB 없음)는 이 문서가 아니라 [README](../../README.md) "평가자 실행 방법"을 따른다
- 이 문서대로 하면 **이 PC에 빈 DB를 새로 만들고 제공 데이터로 채운다.** 다른 서버에 접속하지 않고, 공용 서버의 계정·질의 이력·보고서는 오지 않는다
- 검증: 2026-11-03 빈 DB부터 이 문서 명령 그대로(포트만 바꿔 별도 compose 프로젝트로) 끝까지 확인. 브라우저 화면 확인은 API 호출로 대신함. 모델(1·2·7절)은 2026-11-04 공용 시연 서버에서 같은 `.env` 값으로 확인(질문 1건 서술 채택, 두 모델 동시 적재)
- 명령은 모두 저장소 루트에서 bash(Linux·macOS·WSL)로 친다. 비밀번호·키는 화면에 찍지 않고 `.env`에만 둔다(`.env`는 커밋하지 않는다)

## 0. 시연 앱과 같은 설정

| 항목 | 값 | 어디서 정하나 |
|---|---|---|
| 로그인 | session 모드 + 공개 가입(화면 `/signup`), 관리자 계정 `dev` | 2절 `.env`, 4절 |
| 리플레이 | 켬, 시작 기준일 **2025-10-01** → 공개 상한 2025-09-30, 알림 27건 | 5절 |
| 서비스 적재 | `60b74f21…`(제공 데이터가 같으면 같은 값이 나온다) | 3절 |
| 자동 주간 보고서 | 4건(2025-09-01·09-08·09-15·09-22 시작 주) | 8절 |
| 질의 모델 | Ollama. 도구 계획 `watt-mistral-lora:12b-q4km-ctx8192` + 답 요약 서술 `watt-gemma4-e2b-g20`(GPU 20층), 계획기 `rule` | 1절 모델 만들기, 2절 `.env` |

- 채점용(`run_batch.py`)은 같은 도구 계획 모델에 서술 없이 템플릿이다. 그쪽은 README를 따른다
- 계획기 `llm`(9절)은 선택이다. 11/04 공용 시연 서버는 `rule`

## 1. 준비

| 필요 | 확인 |
|---|---|
| Docker + Compose v2 | `docker compose version` |
| [uv](https://docs.astral.sh/uv/) | `uv --version` (Python 3.12는 uv가 맞춘다) |
| GNU make | `make --version` |
| Ollama + 확장용 모델 2개 | 아래 "모델 만들기". `ollama list`에 `watt-mistral-lora:12b-q4km-ctx8192`·`watt-gemma4-e2b-g20` |
| GPU 8GB 이상 | 두 모델이 함께 올라가야 문항마다 모델을 바꿔 싣지 않는다(약 7.5GB) |
| 제공 데이터 「교육생 PoC용 자료」 | 아래 확인 |
| 비어 있는 포트(127.0.0.1) | 5432(DB)·8000(api)·8080(web)·9000·9001(MinIO). 쓰고 있으면 2절에서 `POSTGRES_PORT` 등을 바꾼다 |

**모델 만들기:** [확장용 모델 올리기](확장용_모델_올리기.md) 3·4절을 그대로 한다. 요약하면

- 도구 계획 `watt-mistral-lora:12b-q4km-ctx8192`: GGUF는 저장소에 없다. 팀 HF 비공개 저장소에서 받아(팀 토큰 필요) sha256 `5414b41083f996467460e778c15c351de25f899f99e283d3b1f9b1c6beda7e57`을 확인하고 `ollama create … -f ai/finetune/ollama/watt-mistral-lora.Modelfile`. 다시 만든 태그는 `ollama list` ID가 팀 노트북과 다를 수 있다(같은 모델인지는 sha256으로)
- 서술 `watt-gemma4-e2b-g20`: `ollama pull gemma4:e2b` → `ollama create watt-gemma4-e2b-g20 -f ai/finetune/ollama/watt-gemma4-e2b-g20.Modelfile`(ID `93492bd1fff4`)
- 확인: 가이드 4절대로 두 모델을 불러 `ollama ps`에 둘 다 보이는지(mistral LoRA `31%/69% CPU/GPU`, e2b `100% GPU`). 한쪽만 보이면 VRAM이 모자란 것(가이드 9절)

- **Linux에서 Ollama를 쓸 때:** Ollama 기본 주소는 `127.0.0.1:11434`라 컨테이너(api)가 닿지 못한다. `OLLAMA_HOST=0.0.0.0:11434`로 띄운다(systemd면 `sudo systemctl edit ollama`에 `Environment="OLLAMA_HOST=0.0.0.0:11434"` 뒤 재시작). Docker Desktop(macOS·Windows)은 그대로 된다
- **macOS:** `make smoke`가 bash 4 이상을 쓴다(기본 bash 3.2는 6절에서 실패). `brew install bash`

```bash
uv sync --all-packages
```

- 리플레이 명령(4절)이 DB 라이브러리(psycopg)를 쓰므로 `--all-packages`로 설치한다

제공 데이터를 `data/provided/`에 **원본 그대로** 복사한 뒤:

```bash
uv run python -m watt_data.paths --verify
```

- 끝에 `DATA_OK`. 해시가 다르면 멈춘다(엑셀로 열었다 저장하면 바뀐다)

## 2. `.env` 만들기

```bash
cp .env.example .env
```

비밀번호·세션 키를 만들어 `.env`에 넣는다(값은 출력하지 않는다). 리플레이는 **4절에서 켠다**(처음엔 `off`):

```bash
uv run python - <<'PY'
import pathlib, re, secrets
p = pathlib.Path(".env")
t = p.read_text(encoding="utf-8")
pw = {k: secrets.token_hex(24) for k in (
    "POSTGRES_PASSWORD", "WATT_APP_DB_PASSWORD", "WATT_LOADER_DB_PASSWORD",
    "WATT_READONLY_DB_PASSWORD", "WATT_REPLAY_DB_PASSWORD")}
db = re.search(r"^WATT_DB_NAME=(.*)$", t, re.M).group(1).strip() or "watt_local"
port = re.search(r"^POSTGRES_PORT=(.*)$", t, re.M).group(1).strip() or "5432"
vals = {**pw,
        "WATT_SESSION_SECRET": secrets.token_hex(32),
        "WATT_AUTH_MODE": "session",
        "WATT_REPLAY_MODE": "off",
        "EXT_LLM_MODEL": "watt-mistral-lora:12b-q4km-ctx8192",
        "EXT_LLM_COMPOSER_MODEL": "watt-gemma4-e2b-g20",
        "WATT_REPLAY_DATABASE_URL":
            f"postgresql://watt_replay:{pw['WATT_REPLAY_DB_PASSWORD']}@localhost:{port}/{db}"}
for k, v in vals.items():
    t, n = re.subn(rf"^{k}=.*$", f"{k}={v}", t, flags=re.M)
    if n != 1:
        raise SystemExit(f"ENV_FAILED: .env 에 {k}= 줄이 {n}개")
p.write_text(t, encoding="utf-8")
print("ENV_OK", ", ".join(sorted(vals)))
PY
```

```bash
chmod 600 .env
```

- `ENV_OK …` 한 줄. 포트를 바꿀 거면 **이 명령 전에** `.env`의 `POSTGRES_PORT=`(그리고 `API_PORT`·`WEB_PORT`)를 먼저 채운다
- **DB를 처음 띄운 뒤에는 `POSTGRES_PASSWORD`를 바꾸지 않는다.** 관리자 비밀번호는 DB 볼륨이 처음 만들어질 때 정해진다. 바꿔야 하면 11절로 볼륨까지 지우고 다시
- `WATT_SESSION_SECRET`을 바꾸면 모두 다시 로그인해야 한다
- `.env`를 `set -a; . ./.env`로 셸에 올리지 않는다. 빈 줄(`WATT_DATA_DIR=` 등)이 빈 환경변수로 남아 `make db-load`가 데이터 폴더를 못 찾는다(5절은 괄호로 감싸 그 안에서만 올린다)

## 3. 데이터 적재 (리플레이 끈 상태)

```bash
make db-init
```

```bash
make db-prepare
```

```bash
make db-grants
```

- `db-init`은 postgres 컨테이너를 띄우고 계정 3개(`watt_app`·`watt_loader`·`watt_readonly`)와 DB를 만든다. `db-grants` 끝에 `DB_PRIVILEGE_CHECK_OK`

```bash
make db-load
```

- 끝에 `DB_VERIFY_OK`, `DB_LOAD_OK: 60b74f2188f484e7a17d1be9e6ce3eaadd89b7d5fc35adc66d8445e98ee727d5`. 다른 값이면 제공 데이터나 근거표가 다르다 → 멈추고 1절 `--verify`부터
- `원본 00~04 폴더(WATT_POC_INPUT)를 지정하세요`가 나오면 셸에 빈 `WATT_DATA_DIR`이 남은 것 → 새 터미널에서 다시

검토 표시와 서비스 적재 지정(적재본을 api가 읽게 한다):

```bash
L=60b74f2188f484e7a17d1be9e6ce3eaadd89b7d5fc35adc66d8445e98ee727d5
```

```bash
echo "UPDATE pipeline.loads SET upstream_quality='REVIEWED' WHERE load_id=:'load_id' AND status='VALIDATED';" | docker compose run --rm --no-deps -T db-tool sh -c 'PGPASSWORD=$WATT_LOADER_DB_PASSWORD exec psql -X -q -v ON_ERROR_STOP=1 -U watt_loader -v load_id="$1" -f -' sh "$L"
```

```bash
docker compose run --rm --no-deps -T db-tool sh -c 'PGPASSWORD=$WATT_LOADER_DB_PASSWORD exec psql -X -q -v ON_ERROR_STOP=1 -U watt_loader -v load_id="$1" -f /work/data/db/activate.sql' sh "$L"
```

- "검토 완료한 적재ID가 필요합니다"가 나오면 검토 표시가 안 된 것 → 앞 명령 다시

## 4. 화면용 표와 관리자 계정

```bash
make db-app-schema
```

- 끝에 `APP_PRIVILEGE_CHECK_OK`(사용자·질의 이력·문서·보고서 기록 표 4개, 가입 권한 포함)

```bash
make user-add LOGIN=dev NAME=시연 TEAM=신재생운영팀
```

- 비밀번호를 두 번 묻는다(화면에 안 보임). 7절 확인과 비상 로그인에 쓴다. `USER_ADD_OK: dev (시연, 신재생운영팀)`

## 5. 리플레이 켜기

`.env`의 `WATT_REPLAY_MODE=off`를 `on`으로:

```bash
uv run python -c "import pathlib,re;p=pathlib.Path('.env');t,n=re.subn(r'^WATT_REPLAY_MODE=.*$','WATT_REPLAY_MODE=on',p.read_text(encoding='utf-8'),flags=re.M);assert n==1;p.write_text(t,encoding='utf-8');print('REPLAY_ON')"
```

```bash
make db-replay-init
```

- 끝에 `DB_PRIVILEGE_CHECK_OK`, `REPLAY_PRIVILEGE_CHECK_OK: on`

리플레이 표(`watt_replay` 계정으로):

```bash
docker compose run --rm --no-deps -T db-tool sh -c 'PGPASSWORD=$(printenv WATT_REPLAY_DB_PASSWORD) exec psql -X -q -v ON_ERROR_STOP=1 -U watt_replay -f /work/data/db/admin/replay_schema.sql'
```

첫 세대(시연 기준일):

```bash
(set -a && . ./.env && set +a && uv run python -m watt_data.replay reset --start 2025-10-01)
```

- `replay_generation: 1`, `public_until: 2025-09-30`, `days: 700`, `alerts: 27`
- 괄호 안에서만 `.env`를 올리므로 이 셸에는 남지 않는다

## 6. 점검

```bash
make smoke LOAD_ID=60b74f2188f484e7a17d1be9e6ce3eaadd89b7d5fc35adc66d8445e98ee727d5
```

- 끝에 `SMOKE_OK`(계정별 허용·차단, app 표 쓰기 제한, 리플레이 영역 차단)

## 7. 앱 띄우기와 확인

```bash
docker compose --profile app build api web
```

```bash
make up
```

```bash
make ext-check
```

- `status: ok`, `auth_mode: session`, `db`·`users` ok. `ext_llm`은 `model: watt-mistral-lora:12b-q4km-ctx8192`이고 컨테이너에서 Ollama에 닿으면 ok(1절 Linux 주의)
- 서술 모델이 api에 들어갔는지: `docker compose --profile app exec api printenv LLM_COMPOSER_MODEL` → `watt-gemma4-e2b-g20`
- api가 안 뜨고 `WATT_SESSION_SECRET이 비었거나 짧습니다`면 2절이 빠진 것

로그인 쿠키(비밀번호는 화면·명령 기록에 안 남는다):

```bash
J=$(mktemp) && read -rsp 'dev 비밀번호: ' pw && echo && PW="$pw" python3 -c 'import json,os;print(json.dumps({"login_id":"dev","password":os.environ["PW"]}))' | curl -s -c "$J" -o /dev/null -w '%{http_code}\n' -H 'content-type: application/json' --data-binary @- localhost:8000/api/auth/login; unset pw
```

- `200`

```bash
curl -s -b "$J" localhost:8000/api/status | python3 -c "import json,sys;b=json.load(sys.stdin)['data_basis'];print(b['mode'],b['as_of_date'],b['public_until'],b.get('replay_generation'))"
```

- `replay 2025-10-01 2025-09-30 1`. `normal …`이면 api가 리플레이 설정을 못 받은 것 → `.env` 확인 뒤 `docker compose --profile app up -d api`

```bash
curl -s -b "$J" localhost:8000/api/alarms/summary | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['total'],d['data_scope']['source'])"
```

- `27 replay`

가입 API가 열렸는지(이미 있는 `dev`로 보내서 계정은 만들지 않음):

```bash
curl -s -o /dev/null -w '%{http_code}\n' -H 'content-type: application/json' -d '{"login_id":"dev","name":"확인","password":"check-only-12345"}' localhost:8000/api/auth/register
```

- `409`면 열림. `404`면 dev 모드로 떠 있다 → `.env`의 `WATT_AUTH_MODE` 확인

## 8. 자동 보고서

```bash
make report-backfill ARGS=--dry-run
```

- 만들 주 4개: 2025-09-01·09-08·09-15·09-22 시작 주

```bash
make report-backfill
```

- 주마다 `created`, 끝에 `REPORT_BACKFILL_OK`. 다시 돌리면 `skipped_duplicate`(중복 안 생김)

브라우저 `http://localhost:8080`:

1. 로그인 화면 → "회원가입"으로 새 계정 만들기(가입 계정은 지울 수 없으니 확인용 아이디를 정해서) 또는 `dev`로 로그인
2. 홈 → 질문 1건 → 검증로그 → 실행 정보 "모델"이 `watt-mistral-lora:12b-q4km-ctx8192+watt-gemma4-e2b-g20`, 프롬프트 `plan_v2+compose_v2`. 모델이 내려가 있던 첫 질문은 적재 시간(약 12초)이 더 걸린다
3. 알림 → BR-PV01 2025-09-16 발전량 0 기록 알림 상세(종료 확인)
4. 운영보고서 → 자동 주간 4건 → 하나 열기 → PDF 내려받기
5. 운영보고서 → 월간 `2025-09` 만들기 → PDF(A4 4쪽)

## 9. (선택) 시연 당일처럼 LLM 계획기 쓰기

질의 화면이 규칙 대신 LLM으로 도구를 계획하게 한다. OpenAI 호환 서버(Ollama·vLLM 등)가 있어야 한다. `.env`에서:

| 줄 | 값 |
|---|---|
| `WATT_AGENT_PLANNER` | `llm` |
| `EXT_LLM_BASE_URL` | 모델 서버 주소 + `/v1`(컨테이너에서 본 주소. 같은 PC의 Ollama면 비워 둔다) |
| `EXT_LLM_MODEL` | 서버의 모델 이름 |
| `EXT_PLAN_PROMPT_VERSION` | 모델이 학습한 프롬프트 판(기본 `plan_v2`) |

```bash
docker compose --profile app up -d api
```

- 서버에 닿지 않으면 질문마다 제한 시간(기본 50초)을 기다린 뒤 규칙으로 답한다. 되돌리려면 `WATT_AGENT_PLANNER=` 비우고 같은 명령

## 10. 문제가 생기면

| 증상 | 원인 | 할 것 |
|---|---|---|
| `make db-*`가 비밀번호 오류 | DB 볼륨을 만든 뒤 `.env`의 `POSTGRES_PASSWORD`가 바뀜 | 11절로 지우고 처음부터 |
| `db-grants`·`smoke`가 `replay 스키마가 있다` | 리플레이를 켠 DB인데 `.env`가 `off` | `.env` `WATT_REPLAY_MODE=on` |
| `db-replay-init`이 `on 일 때만 실행` | 5절 첫 명령을 건너뜀 | 5절 처음부터 |
| `/api/status` 503 `replay_unavailable` | 5절 `reset` 전에 api가 떴거나 reset 실패 | 5절 `reset` → `docker compose --profile app up -d api` |
| `ext_llm` 실패 | Ollama가 안 떴거나 모델이 없거나 컨테이너에서 못 닿음 | `ollama list`에 두 모델(1절 모델 만들기), Linux는 1절 `OLLAMA_HOST` |
| 답이 늘 템플릿 문장, 모델 칸에 `+watt-gemma4-e2b-g20` 없음 | `.env`에 `EXT_LLM_COMPOSER_MODEL`이 비었거나 api를 다시 안 띄움 | 2절 확인 → `docker compose --profile app up -d api`. 모델 칸에 붙었는데 템플릿이면 서술이 검사에서 걸린 정상 동작 |
| 질문마다 10초 넘게 더 걸림 | 두 모델이 함께 못 올라가 번갈아 적재 | `ollama ps`, [확장용 모델 올리기](확장용_모델_올리기.md) 9절 |
| 포트 사용 중 | 다른 DB·서비스가 5432·8000·8080을 씀 | `.env`의 `POSTGRES_PORT`·`API_PORT`·`WEB_PORT`(DB 포트는 2절 명령 전에) |
| `make up`이 MinIO 이미지를 못 받음 | 고정한 digest를 Chainguard가 더 내려주지 않음(무료판은 latest만 유지) | 인프라에 보관본(`docker save` tar) 요청 → `docker load -i …` 뒤 다시 |
| macOS `make smoke`가 `mapfile: command not found` | 기본 bash 3.2 | `brew install bash` 뒤 새 터미널 |

## 11. 다 쓰고 지우기

```bash
make down
```

- 컨테이너만 내린다. DB·MinIO 데이터(볼륨)는 남아서 `make up`으로 다시 뜬다

DB까지 지우려면(되돌릴 수 없다):

```bash
docker compose --profile app --profile work down -v
```
