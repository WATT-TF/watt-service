#!/usr/bin/env bash
# make db-load: 데이터 영역 적재(DEC-20261026-06 3-B, data/db/admin/README.md 3절 3~6단계).
#
#   bash infra/scripts/db_load.sh <원본 00~04 폴더> <출력 폴더(새 폴더)>
#
# 순서: 권한 점검(관리자) → ETL(--schema-mode precreated, 연결 없음) → precheck.sql(watt_loader)
#       → load.sql(watt_loader, 한 트랜잭션) → 판정(watt_readonly, infra/scripts/db_verify_gate.py)
# - db-init·db-prepare·db-grants를 먼저 실행한다. 검토 표시(REVIEWED)와 activate.sql은 하지 않는다(사람이 검토 뒤).
# - 출력 폴더에 validation.json·load.sql·precheck.sql과 실행 기록 db-load.log를 남긴다(out/ 아래는 git 무시).
# - 같은 load_id로 다시 적재해도 행이 바뀌지 않는다(load.sql이 확인). 대상 DB는 .env의 WATT_DB_NAME.
set -euo pipefail

input=${1:?원본 00~04 폴더(WATT_POC_INPUT)를 지정하세요}
out=${2:?출력 폴더를 지정하세요}
compose=${COMPOSE:-docker compose}
root=$(cd "$(dirname "$0")/../.." && pwd)  # infra/scripts/ → 저장소 루트
cd "$root"

if [[ -e "$out" ]]; then
  echo "DB_LOAD_FAILED: 출력 폴더가 이미 있음: $out (새 폴더를 쓴다)" >&2
  exit 2
fi
case "$out" in
  out/db-load/*) ;;
  *) echo "DB_LOAD_FAILED: 출력 폴더는 out/db-load/ 아래여야 한다(db-tool 컨테이너에 그 경로만 마운트): $out" >&2; exit 2 ;;
esac
mkdir -p "$out"
exec > >(tee -a "$out/db-load.log") 2>&1

# shellcheck disable=SC2016  # $변수는 컨테이너 안에서 펼친다
psql_as() {
  local user=$1 pw=$2; shift 2
  $compose run --rm --no-deps -T db-tool sh -c \
    "PGPASSWORD=\$(printenv $pw) exec psql -X -q -v ON_ERROR_STOP=1 -U $user \"\$@\"" psql "$@"
}

echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ) db-load 시작, 출력 $out, 커밋 $(git rev-parse --short HEAD)"
echo "== 1. 권한 점검(관리자)"
psql_as watt POSTGRES_PASSWORD -f /work/infra/db/db_privilege_check.sql

echo "== 2. ETL(연결 없음, --schema-mode precreated)"
uv run python data/db/etl.py --provided "$input" --evidence data/evidence/results --output "$out" --emit-sql --schema-mode precreated
if grep -q 'CREATE SCHEMA' "$out/load.sql"; then
  echo "DB_LOAD_FAILED: load.sql에 CREATE SCHEMA가 있음(사전 생성 모드가 아님)" >&2
  exit 1
fi
rel=${out#out/db-load/}

echo "== 3. precheck.sql(watt_loader, 읽기 전용)"
psql_as watt_loader WATT_LOADER_DB_PASSWORD -f "/work/load/$rel/precheck.sql"

echo "== 4. load.sql(watt_loader)"
psql_as watt_loader WATT_LOADER_DB_PASSWORD -f "/work/load/$rel/load.sql"

echo "== 5. 판정(watt_readonly)"
uv run python infra/scripts/db_verify_gate.py --load-dir "$out" --compose "$compose"
echo "DB_LOAD_OK: $(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["load_id"])' "$out/validation.json")"
