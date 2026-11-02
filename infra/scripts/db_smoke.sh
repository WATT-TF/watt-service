#!/usr/bin/env bash
# make smoke: 데이터 영역 계정 분리 확인(DEC-20261026-06 3-B, data/db/admin/README.md 3절 6단계와 7절 보완).
#
#   bash infra/scripts/db_smoke.sh [load_id]      # load_id를 빼면 가장 최근 적재
#
# 1. 권한 점검(관리자, infra/db/db_privilege_check.sql + app 표 app_privilege_check.sql)
# 2. 적재 판정(watt_readonly, infra/scripts/db_verify_gate.py)
# 3. watt_app·watt_readonly가 데이터 영역을 읽을 수 있음
# 4. watt_app·watt_readonly가 데이터 영역에 쓰기·구조 변경을 못 함(permission denied여야 통과).
#    시도는 조건이 거짓인 문장과 ROLLBACK이라 권한이 있어도 행은 바뀌지 않는다.
# 5. (replay 스키마가 있을 때만) watt_loader·watt_app·watt_readonly 가 replay 를 바꾸지 못하고, watt_replay 가 데이터 영역을 읽지 못함.
# 6. (app 표가 있을 때만) watt_app 이 이력을 고치거나 지우지 못하고 사용자 목록을 바꾸지 못함, watt_readonly 는 app 에 쓰지 못하고
#    비밀번호 해시를 읽지 못함. 문서(app.documents)는 watt_app 이 삭제 표시(deleted_at)만 바꿀 수 있음(되어야 하는 확인 포함).
#    보고서 실행 기록(app.report_events)은 두 계정 모두 고치거나 지우지 못함.
# DB 계약 테스트(data/db/test_db_contract.py)는 여기서 돌리지 않는다(미실행으로 표시). 이 스크립트는 psql 전용 컨테이너만 쓰고,
# 계약 테스트는 호스트의 uv 환경(psycopg, DEC-20261026-11)에서 watt_app으로 따로 돌린다(data/db/admin/README.md 3절 7단계).
set -euo pipefail

compose=${COMPOSE:-docker compose}
root=$(cd "$(dirname "$0")/../.." && pwd)  # infra/scripts/ → 저장소 루트
cd "$root"
load_id=${1:-}

# shellcheck disable=SC2016  # $변수는 컨테이너 안에서 펼친다
psql_as() {
  local user=$1 pw=$2; shift 2
  $compose run --rm --no-deps -T db-tool sh -c \
    "PGPASSWORD=\$(printenv $pw) exec psql -X -q -At -v ON_ERROR_STOP=1 -U $user \"\$@\"" psql "$@"
}

# 권한으로 막혀야 통과. BEGIN READ WRITE: watt_readonly의 읽기 전용 기본값이 아니라 권한으로 막히는지 본다.
# ROLLBACK 이라 권한이 있어도 행은 바뀌지 않는다
failed=0
expect_denied() {
  local user=${1%%:*} pw=${1#*:} stmt=$2 err
  if err=$(psql_as "$user" "$pw" -c "BEGIN READ WRITE; $stmt; ROLLBACK;" 2>&1); then
    echo "SMOKE_FAILED: $user 가 실행함: $stmt"; failed=1
  elif grep -q 'permission denied' <<<"$err"; then
    echo "$user: 차단됨(permission denied): $stmt"
  else
    echo "SMOKE_FAILED: $user 가 권한이 아닌 다른 이유로 실패: $stmt :: $err"; failed=1
  fi
}

# 실행되어야 통과(허용한 쓰기가 실제로 되는지). 조건이 거짓인 문장과 ROLLBACK 이라 행은 바뀌지 않는다
expect_allowed() {
  local user=${1%%:*} pw=${1#*:} stmt=$2 err
  if err=$(psql_as "$user" "$pw" -c "BEGIN READ WRITE; $stmt; ROLLBACK;" 2>&1); then
    echo "$user: 허용됨: $stmt"
  else
    echo "SMOKE_FAILED: $user 가 실행하지 못함: $stmt :: $err"; failed=1
  fi
}

echo "== 1. 권한 점검(관리자)"
psql_as watt POSTGRES_PASSWORD -f /work/infra/db/db_privilege_check.sql
# app 표(사용자·질의 이력)의 책임 소재 제한. 표가 없으면 건너뛴다(APP_PRIVILEGE_CHECK_SKIP)
psql_as watt POSTGRES_PASSWORD -f /work/infra/db/app_privilege_check.sql

echo "== 2. 적재 판정(watt_readonly)"
if [[ -n "$load_id" ]]; then
  uv run python infra/scripts/db_verify_gate.py --load-id "$load_id" --compose "$compose"
else
  uv run python infra/scripts/db_verify_gate.py --latest --compose "$compose"
fi

echo "== 3. 데이터 영역 읽기"
for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
  user=${spec%%:*} pw=${spec#*:}
  n=$(psql_as "$user" "$pw" -c 'SELECT count(*) FROM provided.generation_daily')
  echo "$user: provided.generation_daily ${n}행 읽기 성공"
done

echo "== 4. 데이터 영역 쓰기 차단"
attempts=(
  "DELETE FROM provided.generation_daily WHERE false"
  "UPDATE pipeline.loads SET status = status WHERE false"
  "INSERT INTO monitoring.alerts SELECT * FROM monitoring.alerts WHERE false"
  "TRUNCATE metadata.gen_evidence_daily"
  "CREATE TABLE metadata.smoke_should_fail (i int)"
)
for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
  for stmt in "${attempts[@]}"; do expect_denied "$spec" "$stmt"; done
done
(( failed == 0 )) || exit 1

# 5. 리플레이 영역(P3-I03). 1번 점검이 통과했으므로 replay 스키마가 있으면 WATT_REPLAY_MODE=on 이다
if [[ $(psql_as watt POSTGRES_PASSWORD -c "SELECT to_regnamespace('replay') IS NOT NULL") == t ]]; then
  echo "== 5. 리플레이 영역 차단(on)"
  for spec in watt_loader:WATT_LOADER_DB_PASSWORD watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
    expect_denied "$spec" "CREATE TABLE replay.smoke_should_fail (i int)"
  done
  # watt_app·watt_readonly 는 replay 표에 직접 쓰지 못한다(요청은 replay.request_step 함수로만)
  mapfile -t replay_tables < <(psql_as watt POSTGRES_PASSWORD -c \
    "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables WHERE schemaname = 'replay' ORDER BY 1")
  for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
    for t in "${replay_tables[@]}"; do
      expect_denied "$spec" "DELETE FROM $t WHERE false"
      expect_denied "$spec" "TRUNCATE $t"
    done
  done
  # watt_replay 는 데이터 영역을 읽지 못한다
  for stmt in "SELECT 1 FROM provided.generation_daily LIMIT 1" "SELECT 1 FROM pipeline.loads LIMIT 1" \
              "SELECT 1 FROM monitoring.alerts LIMIT 1" "SELECT 1 FROM metadata.gen_evidence_daily LIMIT 1"; do
    expect_denied watt_replay:WATT_REPLAY_DB_PASSWORD "$stmt"
  done
  (( failed == 0 )) || exit 1
else
  echo "== 5. 리플레이 영역: 이 DB에 replay 없음(WATT_REPLAY_MODE=off), 건너뜀"
fi

# 6. app 표(사용자·질의 이력, make db-app-schema). 1번 app 점검을 실제 문장으로 한 번 더 확인한다
if [[ $(psql_as watt POSTGRES_PASSWORD -c "SELECT to_regclass('app.qa_history') IS NOT NULL AND to_regclass('app.users') IS NOT NULL") == t ]]; then
  echo "== 6. app 표 쓰기 차단"
  # OVERRIDING SYSTEM VALUE: id 가 GENERATED ALWAYS 라 이것 없이는 권한 확인 전에 다른 오류가 난다
  app_attempts=(
    "UPDATE app.qa_history SET question = question WHERE false"
    "DELETE FROM app.qa_history WHERE false"
    "TRUNCATE app.qa_history"
    "INSERT INTO app.users OVERRIDING SYSTEM VALUE SELECT * FROM app.users WHERE false"
    "UPDATE app.users SET active = active WHERE false"
    "DELETE FROM app.users WHERE false"
    "CREATE TABLE app.smoke_should_fail (i int)"
  )
  for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
    for stmt in "${app_attempts[@]}"; do expect_denied "$spec" "$stmt"; done
  done
  expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD \
    "INSERT INTO app.qa_history OVERRIDING SYSTEM VALUE SELECT * FROM app.qa_history WHERE false"
  expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD "SELECT password_hash FROM app.users LIMIT 0"
  # 공개 가입(P3-B05): watt_app 은 가입 열 넷만 추가한다. active·session_version 을 정해 넣지 못하고, 읽기 전용은 추가 못 함
  expect_allowed watt_app:WATT_APP_DB_PASSWORD \
    "INSERT INTO app.users (login_id, name, team, password_hash) SELECT login_id, name, team, password_hash FROM app.users WHERE false"
  expect_denied watt_app:WATT_APP_DB_PASSWORD \
    "INSERT INTO app.users (login_id, name, password_hash, active) SELECT login_id, name, password_hash, active FROM app.users WHERE false"
  expect_denied watt_app:WATT_APP_DB_PASSWORD \
    "INSERT INTO app.users (login_id, name, password_hash, session_version) SELECT login_id, name, password_hash, session_version FROM app.users WHERE false"
  expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD \
    "INSERT INTO app.users (login_id, name, password_hash) SELECT login_id, name, login_id FROM app.users WHERE false"
  # 문서(스크랩·보고서): watt_app 은 추가와 삭제 표시(deleted_at)만, 다른 열 수정·삭제·비우기는 못 함
  if [[ $(psql_as watt POSTGRES_PASSWORD -c "SELECT to_regclass('app.documents') IS NOT NULL") == t ]]; then
    doc_attempts=(
      "UPDATE app.documents SET title = title WHERE false"
      "UPDATE app.documents SET body = body WHERE false"
      "DELETE FROM app.documents WHERE false"
      "TRUNCATE app.documents"
    )
    for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
      for stmt in "${doc_attempts[@]}"; do expect_denied "$spec" "$stmt"; done
    done
    expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD \
      "INSERT INTO app.documents OVERRIDING SYSTEM VALUE SELECT * FROM app.documents WHERE false"
    expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD "UPDATE app.documents SET deleted_at = deleted_at WHERE false"
    expect_allowed watt_app:WATT_APP_DB_PASSWORD "UPDATE app.documents SET deleted_at = deleted_at WHERE false"
  else
    echo "app.documents: 아직 없음(이 표가 들어가기 전 db-app-schema), 문서 확인 건너뜀"
  fi
  # 보고서 실행 기록: 두 계정 모두 고치거나 지우지 못함(추가만 하는 기록), 읽기 계정은 추가도 못 함
  if [[ $(psql_as watt POSTGRES_PASSWORD -c "SELECT to_regclass('app.report_events') IS NOT NULL") == t ]]; then
    event_attempts=(
      "UPDATE app.report_events SET message = message WHERE false"
      "DELETE FROM app.report_events WHERE false"
      "TRUNCATE app.report_events"
    )
    for spec in watt_app:WATT_APP_DB_PASSWORD watt_readonly:WATT_READONLY_DB_PASSWORD; do
      for stmt in "${event_attempts[@]}"; do expect_denied "$spec" "$stmt"; done
    done
    expect_denied watt_readonly:WATT_READONLY_DB_PASSWORD \
      "INSERT INTO app.report_events OVERRIDING SYSTEM VALUE SELECT * FROM app.report_events WHERE false"
  else
    echo "app.report_events: 아직 없음(이 표가 들어가기 전 db-app-schema), 보고서 기록 확인 건너뜀"
  fi
  (( failed == 0 )) || exit 1
else
  echo "== 6. app 표: 아직 없음(make db-app-schema 전), 건너뜀"
fi

echo "DB 계약 테스트(data/db/test_db_contract.py): 미실행(smoke 범위 밖. watt_app으로 uv run python -m unittest discover -s data/db -p test_db_contract.py, data/db/admin/README.md 3절 7단계)"
echo "SMOKE_OK"
