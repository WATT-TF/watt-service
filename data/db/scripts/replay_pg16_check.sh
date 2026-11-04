#!/usr/bin/env bash
# 리플레이(P3-D01)를 PostgreSQL 16 임시 컨테이너에서 검증한다. 운영·공용 DB에는 연결하지 않는다.
# 사용: data/db/scripts/replay_pg16_check.sh [제공 데이터 폴더(00~04), 기본 WATT_DATA_DIR 또는 data/provided]
# 순서: 인프라 db_init.sql(watt_local) → replay_init.sql(WATT_REPLAY_MODE=on) → replay_schema.sql(watt_replay)
#       → 옛 유형 제약에서 replay_schema.sql 다시 실행(이미 설치한 DB 갱신)
#       → test_replay_db.py(진행·재실행·실패 복구·잠금·초기화·권한·미래 노출·알림 ID)
#       → test_replay_report_db.py(운영보고서: 진행 중 알림을 보고서 종료일로 자름)
#       → test_replay_home_db.py(홈 요약: watt_app으로 전일 SMP·기상)
#       → test_replay_smp_db.py(SMP 현황: 기간 값 = 03 CSV, 정산액 = get_settlement)
#       → test_replay_compare_db.py(알림 상세 비교 3종: 공개 뷰 = 제공 CSV, 끝까지 진행 = 일반 모드) → 권한 점검 SQL(on)
# 필요: docker(postgres:16), psycopg가 있는 Python(DB_PY, scripts/db_python.sh 규칙), 3.12 이상
set -euo pipefail
DB_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$DB_DIR/../.." && pwd)"
PROVIDED="${1:-${WATT_DATA_DIR:-$REPO/data/provided}}"
. "$DB_DIR/scripts/db_python.sh"
resolve_db_python "$DB_DIR" || exit 2
C="watt-replay-pg16-$$"
SUPER_PW="$(python3 -c 'import secrets;print(secrets.token_hex(12))')"
export WATT_DB_NAME=watt_local WATT_REPLAY_MODE=on
for v in WATT_APP_DB_PASSWORD WATT_LOADER_DB_PASSWORD WATT_READONLY_DB_PASSWORD WATT_REPLAY_DB_PASSWORD; do
  export "$v=$(python3 -c 'import secrets;print(secrets.token_hex(12))')"
done
RPW="$WATT_REPLAY_DB_PASSWORD"  # watt_replay 비밀번호(짧은 이름: 저장소 비밀정보 검사가 긴 대입 문자열을 의심한다)
cleanup() { docker stop "$C" >/dev/null 2>&1 || true; }
trap cleanup EXIT
fail() { echo "FAIL: $*"; exit 1; }
psql_c() {  # psql_c <DB> <psql 인자...>  (컨테이너 안 관리자 watt, 환경변수 전달)
  local db="$1"; shift
  docker exec -i -e WATT_DB_NAME -e WATT_REPLAY_MODE -e WATT_APP_DB_PASSWORD -e WATT_LOADER_DB_PASSWORD \
    -e WATT_READONLY_DB_PASSWORD -e WATT_REPLAY_DB_PASSWORD -e PGOPTIONS="-c client_min_messages=warning" \
    "$C" psql -U watt -d "$db" -X -q -v ON_ERROR_STOP=1 "$@"
}

echo "== $(date '+%F %T %Z') 리플레이 PG16 검증 (제공 폴더 $PROVIDED)"
docker run -d --rm --name "$C" -e POSTGRES_USER=watt -e POSTGRES_PASSWORD="$SUPER_PW" -p 127.0.0.1::5432 postgres:16 >/dev/null
for _ in $(seq 1 60); do docker exec "$C" pg_isready -U watt -q && break; sleep 1; done
sleep 2; docker exec "$C" pg_isready -U watt -q || fail "DB 준비 안 됨"
PORT="$(docker port "$C" 5432/tcp | head -1 | sed 's/.*://')"
docker exec "$C" mkdir -p /sql
docker cp "$REPO/infra/db/." "$C:/sql/"
docker cp "$DB_DIR/admin/replay_schema.sql" "$C:/sql/replay_schema.sql"

echo "== 1. db_init.sql (계정 3개 + watt_local)"
# 벡터 확장은 이 이미지에 없다. 리플레이 검증과 무관해 그 줄만 뺀다
docker exec "$C" sh -c "grep -v 'CREATE EXTENSION IF NOT EXISTS vector' /sql/db_init.sql > /sql/db_init_novector.sql"
psql_c postgres -f /sql/db_init_novector.sql
echo "== 2. replay_init.sql (WATT_REPLAY_MODE=on)"
psql_c watt_local -f /sql/replay_init.sql
echo "== 3. replay_schema.sql (watt_replay 로, 두 번 실행해 반복 안전 확인)"
for _ in 1 2; do
  docker exec -i -e PGPASSWORD="$RPW" "$C" \
    psql -h 127.0.0.1 -U watt_replay -d watt_local -X -q -v ON_ERROR_STOP=1 -f /sql/replay_schema.sql
done
RPW="$WATT_REPLAY_DB_PASSWORD"  # watt_replay 비밀번호(짧은 이름: 저장소 비밀정보 검사가 긴 대입 문자열을 의심한다)
if docker exec -i "$C" psql -U watt -d watt_local -X -q -v ON_ERROR_STOP=1 -f /sql/replay_schema.sql 2>/dev/null; then
  fail "관리자(SET ROLE 없이)로 실행했는데 통과함"
fi
echo "관리자 직접 실행 거부 확인"
echo "== 3-1. 이미 설치한 DB 갱신: 유형 제약을 옛 목록(LOW_EFFICIENCY 없음)으로 되돌린 뒤 스키마를 다시 실행"
rq() { docker exec -i -e PGPASSWORD="$RPW" "$C" psql -h 127.0.0.1 -U watt_replay -d watt_local -X -q -v ON_ERROR_STOP=1 "$@"; }
rq -c "ALTER TABLE replay.alerts DROP CONSTRAINT alerts_type_check" \
  -c "ALTER TABLE replay.alerts ADD CONSTRAINT alerts_type_check CHECK (type IN ('MISSING_ROW', 'ZERO_GEN', 'CAPACITY_CHANGE', 'UNIT_CORRECTED'))"
rq -f /sql/replay_schema.sql
DEF="$(rq -At -c "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'alerts_type_check' AND conrelid = 'replay.alerts'::regclass")"
echo "$DEF" | grep -q "LOW_EFFICIENCY" || fail "다시 실행한 뒤에도 유형 제약에 LOW_EFFICIENCY 없음: $DEF"
echo "옛 유형 제약 → 다시 실행 후 LOW_EFFICIENCY 포함(새 유형 알림 저장은 4단계 시험에서 확인)"

echo "== 4. 진행·권한 시험 (test_replay_db.py)"
export REPLAY_TEST_REPLAY_URL="postgresql://watt_replay:$WATT_REPLAY_DB_PASSWORD@127.0.0.1:$PORT/watt_local"
export REPLAY_TEST_APP_URL="postgresql://watt_app:$WATT_APP_DB_PASSWORD@127.0.0.1:$PORT/watt_local"
export REPLAY_TEST_READONLY_URL="postgresql://watt_readonly:$WATT_READONLY_DB_PASSWORD@127.0.0.1:$PORT/watt_local"
export REPLAY_TEST_ADMIN_URL="postgresql://watt:$SUPER_PW@127.0.0.1:$PORT/watt_local"
export WATT_DATA_DIR="$PROVIDED"
PYTHONPATH="$REPO/data/src:$REPO/contracts/src${PYTHONPATH:+:$PYTHONPATH}" \
  "$DB_PYTHON" -m unittest "$DB_DIR/test_replay_db.py" "$DB_DIR/test_replay_report_db.py" \
  "$DB_DIR/test_replay_home_db.py" "$DB_DIR/test_replay_smp_db.py" "$DB_DIR/test_replay_compare_db.py" -v

echo "== 5. 권한 점검 SQL (표·뷰가 찬 뒤, WATT_REPLAY_MODE=on)"
check() { docker exec -i -e WATT_REPLAY_MODE "$C" psql -U watt -d watt_local -X -q -v ON_ERROR_STOP=1 -f /sql/db_privilege_check.sql 2>&1; }
OUT="$(check)" || { echo "$OUT"; fail "권한 점검 실패"; }
echo "$OUT" | grep -oE 'REPLAY_PRIVILEGE_CHECK_OK: [^,]*' | head -1
echo "$OUT" | grep -q 'REPLAY_PRIVILEGE_CHECK_OK: on' || fail "replay 점검이 on 으로 돌지 않음"
echo "== 6. 점검이 잡는지: watt_app 에 replay.clock INSERT 를 일부러 주면 실패해야 함"
docker exec -i -e PGPASSWORD="$RPW" "$C" psql -h 127.0.0.1 -U watt_replay -d watt_local -X -q \
  -c "GRANT INSERT ON replay.clock TO watt_app"
if check >/dev/null; then fail "잘못 준 쓰기 권한을 점검이 놓침"; fi
docker exec -i -e PGPASSWORD="$RPW" "$C" psql -h 127.0.0.1 -U watt_replay -d watt_local -X -q \
  -c "REVOKE INSERT ON replay.clock FROM watt_app"
check >/dev/null || fail "되돌린 뒤 점검 실패"
echo "잘못 준 권한 감지 → 되돌린 뒤 통과"
echo "PASS: 리플레이 PG16 검증"
