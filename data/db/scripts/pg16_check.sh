#!/usr/bin/env bash
# PostgreSQL 16 임시 컨테이너로 적재 패키지를 검증한다. 운영 DB에는 연결하지 않는다.
# 사용: data/db/scripts/pg16_check.sh '/경로/교육생 PoC용 자료' [data/evidence/results] [로그 경로]
#   로그 기본값: data/db/out/pg16_check_<UTC시각>_<PID>.log (git이 추적하지 않는 생성물 위치)
#   로그 파일이 이미 있으면 ETL·DB·컨테이너 작업을 시작하기 전에 중단한다.
#   커밋된 data/db/results/pg16_check.log 같은 기존 검증 기록을 덮어쓰지 않기 위해서다.
# 필요: docker(postgres:16 이미지), python3, psycopg가 있는 Python(DB_PY, 미설정이면 data/db/.venv/bin/python. scripts/db_python.sh)
#   Python 확인에 실패하면 로그·컨테이너를 만들기 전에 종료코드 2로 멈춘다.
#   9단계 동등성 테스트에는 첫째·둘째 인자(원본·근거 폴더)를 WATT_POC_INPUT·EVIDENCE_RESULTS로 넘긴다.
#   9단계의 repository.py·test_db_contract.py는 watt_data.evidence를 import 한다. psycopg만 든 venv에서도 되도록
#   data/src를 PYTHONPATH 앞에 붙인다(시작 전 확인과 9단계에만. 1단계 etl.py는 표준 라이브러리만 쓴다).
#   10단계 홈 요약(비상 경로) 시험은 날짜 경계 상수를 watt_data.query에서 읽어 contracts/src와 jsonschema가 더 필요하다.
#   DB_PY에서 jsonschema를 불러올 수 없으면 10단계만 건너뛰지 않고 실패로 멈춘다(scripts/db_python.sh 준비 예 참고).
set -euo pipefail
DB_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PROVIDED="${1:?제공 데이터 폴더(00~04)}"
EVIDENCE="${2:-$DB_DIR/../evidence/results}"
LOG="${3:-$DB_DIR/out/pg16_check_$(date -u +%Y%m%dT%H%M%SZ)_$$.log}"
. "$DB_DIR/scripts/db_python.sh"
resolve_db_python "$DB_DIR" || exit 2
PY="$DB_PYTHON"
PYPATH="$(cd "$DB_DIR/../src" && pwd)${PYTHONPATH:+:$PYTHONPATH}"
if ! PYTHONPATH="$PYPATH" "$PY" -c 'import watt_data.evidence.alert_query' >/dev/null 2>&1; then
  echo "중단: '$PY'에서 watt_data.evidence를 불러올 수 없음(PYTHONPATH=$PYPATH). Python 3.12 이상인지 확인한다" >&2
  exit 2
fi
mkdir -p "$(dirname "$LOG")"
# 로그는 새 파일로만 만든다(noclobber). 이미 있거나 만들 수 없으면 아무 작업도 하지 않고 끝낸다.
if [ -e "$LOG" ] || ! ( set -o noclobber; : > "$LOG" ) 2>/dev/null; then
  echo "중단: 로그 파일이 이미 있거나 새로 만들 수 없어 덮어쓰지 않음: $LOG (세 번째 인자로 새 경로 지정)" >&2
  exit 2
fi
OUT="$(mktemp -d)"
PW="$(python3 -c 'import secrets;print(secrets.token_hex(12))')"
C="watt-pg16-check-$$"
exec > >(tee -a "$LOG") 2>&1
cleanup() { docker stop "$C" >/dev/null 2>&1 || true; rm -rf "$OUT"; }
trap cleanup EXIT
fail() { echo "FAIL: $*"; exit 1; }
q() { docker exec "$C" psql -U postgres -X -At -c "$1"; }
run_sql() { docker exec -i -e PGOPTIONS="-c client_min_messages=warning" "$C" psql -U postgres -X -q -v ON_ERROR_STOP=1 "$@" -f -; }

echo "== $(date '+%F %T %Z') PostgreSQL 16 적재 검증"
echo "psycopg Python: $(db_python_info "$PY")"
echo "== 1. ETL 입력 검증·SQL 생성 (DB 연결 없음)"
python3 "$DB_DIR/etl.py" --provided "$PROVIDED" --evidence "$EVIDENCE" --output "$OUT" --emit-sql
LOAD_ID="$(python3 -c "import json;print(json.load(open('$OUT/validation.json'))['load_id'])")"
EBID="$(python3 -c "import json;print(json.load(open('$OUT/validation.json'))['evidence_build_id'])")"
python3 - "$OUT/load.sql" "$OUT/load_tampered.sql" <<'PY'
import sys
s = open(sys.argv[1], encoding='utf-8').read()
i = s.index('INSERT INTO expected_rows VALUES'); j = s.index("','", i) + 3   # 첫 기대 행 해시의 첫 글자
open(sys.argv[2], 'w', encoding='utf-8').write(s[:j] + ('1' if s[j] == '0' else '0') + s[j + 1:])
PY

echo "== 2. 컨테이너 시작"
docker run -d --rm --name "$C" -e POSTGRES_PASSWORD="$PW" -p 127.0.0.1::5432 postgres:16 >/dev/null
for _ in $(seq 1 60); do docker exec "$C" pg_isready -U postgres -q && break; sleep 1; done
sleep 2; docker exec "$C" pg_isready -U postgres -q || fail "DB 준비 안 됨"
PORT="$(docker port "$C" 5432/tcp | head -1 | sed 's/.*://')"
export DATABASE_URL="postgresql://postgres:$PW@127.0.0.1:$PORT/postgres" LOAD_ID

COUNTS="SELECT (SELECT count(*) FROM pipeline.loads)||'|'||(SELECT count(*) FROM provided.generation_daily)||'|'||(SELECT count(*) FROM metadata.gen_evidence_daily)||'|'||(SELECT count(*) FROM monitoring.alerts)||'|'||(SELECT count(*) FROM monitoring.alert_dates)||'|'||(SELECT count(*) FROM provided.smp_hourly)"

echo "== 3. 빈 DB에 변조 적재 → 실패하고 아무것도 커밋되지 않아야 함"
if run_sql < "$OUT/load_tampered.sql" 2>"$OUT/t1.err"; then fail "변조 적재가 성공함"; fi
grep -o "Load verification failed: [a-z_.]*" "$OUT/t1.err" | head -1
[ "$(q "SELECT to_regclass('pipeline.loads') IS NULL")" = "t" ] || fail "롤백되지 않음(pipeline.loads 존재)"
echo "롤백 확인: pipeline.loads 없음"

echo "== 4. 최초 적재"
START=$(date +%s); run_sql < "$OUT/load.sql"; echo "적재 완료 $(( $(date +%s) - START ))초, load_id=$LOAD_ID"
C1="$(q "$COUNTS")"; echo "행 수(loads|01|근거|알림|해당일자|SMP시간): $C1"
[ "$C1" = "1|6506|6516|49|1152|24840" ] || fail "행 수 다름: $C1"
[ "$(q "SELECT status||'|'||upstream_quality||'|'||evidence_build_id FROM pipeline.loads WHERE load_id='$LOAD_ID'")" = "VALIDATED|UNREVIEWED|$EBID" ] || fail "적재 상태"

echo "== 5. verify.sql"
docker exec -i "$C" psql -U postgres -X -v ON_ERROR_STOP=1 -v load_id="$LOAD_ID" -f - < "$DB_DIR/verify.sql"
for chk in \
  "SELECT count(*) FROM provided.generation_daily WHERE load_id='$LOAD_ID' AND \"발전량_kWh\"=0|31" \
  "SELECT count(*) FROM provided.generation_daily WHERE load_id='$LOAD_ID' AND \"발전량_kWh\" IS NULL|0" \
  "SELECT sum(\"발전량_kWh\") FROM provided.generation_daily WHERE load_id='$LOAD_ID'|24420805.618" \
  "SELECT count(*) FROM metadata.gen_evidence_daily WHERE load_id='$LOAD_ID' AND provided_status='행 없음'|10" \
  "SELECT count(*) FROM provided.generation_daily g LEFT JOIN metadata.gen_evidence_daily e ON e.load_id=g.load_id AND e.facility_id=g.\"설비ID\" AND e.date=g.\"일자\" WHERE g.load_id='$LOAD_ID' AND (e.row_key IS NULL OR e.provided_generation_kwh IS DISTINCT FROM g.\"발전량_kWh\")|0" \
  "SELECT count(*) FROM monitoring.alert_dates d LEFT JOIN metadata.gen_evidence_daily e ON e.load_id=d.load_id AND e.facility_id=d.\"설비ID\" AND e.date=d.\"일자\" WHERE d.load_id='$LOAD_ID' AND e.row_key IS NULL|0" \
  "SELECT count(*) FROM (SELECT a.\"알림ID\" FROM monitoring.alerts a LEFT JOIN monitoring.alert_dates d ON d.load_id=a.load_id AND d.\"알림ID\"=a.\"알림ID\" WHERE a.load_id='$LOAD_ID' GROUP BY a.\"알림ID\",a.\"일수\" HAVING count(d.*)<>a.\"일수\") x|0" \
  "SELECT count(*) FROM monitoring.alerts a JOIN pipeline.loads l USING (load_id) WHERE a.load_id='$LOAD_ID' AND a.evidence_build_id<>l.evidence_build_id|0"; do
  sql="${chk%|*}"; want="${chk##*|}"; got="$(q "$sql")"
  [ "$got" = "$want" ] || fail "검증 쿼리 결과 $got ≠ $want: $sql"
done
python3 - "$DB_DIR/expected_generation.json" "$(q "SELECT json_object_agg(f,json_build_array(n,s::text,z)) FROM (SELECT \"설비ID\" f,count(*) n,sum(\"발전량_kWh\") s,count(*) FILTER (WHERE \"발전량_kWh\"=0) z FROM provided.generation_daily WHERE load_id='$LOAD_ID' GROUP BY 1) x")" <<'PY'
import json, sys
from decimal import Decimal
exp, got = json.load(open(sys.argv[1])), json.loads(sys.argv[2])
bad = [k for k, e in exp.items() if [got[k][0], Decimal(got[k][1]), got[k][2]] != [e['rows'], Decimal(e['generation_kwh_sum']), e['zero_rows']]]
print('expected_generation.json 설비별 행 수·합계·0건수:', '일치' if not bad else f'불일치 {bad}')
sys.exit(1 if bad else 0)
PY
echo "검증 쿼리 9개 기대값 일치"

echo "== 6. 같은 파일 재적재 → 행 수 불변"
run_sql < "$OUT/load.sql"; C2="$(q "$COUNTS")"; echo "재적재 후: $C2"
[ "$C2" = "$C1" ] || fail "재적재 후 행 수 변화 $C1 → $C2"

echo "== 7. 적재 후 변조 재적재 → 오류·롤백, 행 수 불변"
if run_sql < "$OUT/load_tampered.sql" 2>"$OUT/t2.err"; then fail "변조 재적재가 성공함"; fi
grep -o "Load verification failed: [a-z_.]*" "$OUT/t2.err" | head -1
C3="$(q "$COUNTS")"; [ "$C3" = "$C1" ] || fail "변조 후 행 수 변화 $C1 → $C3"; echo "롤백 확인: $C3"

echo "== 8. 검토 전 활성화 → 거부"
if run_sql -v load_id="$LOAD_ID" < "$DB_DIR/activate.sql" 2>"$OUT/a.err"; then fail "검토 전 활성화가 성공함"; fi
grep -o "ERROR:.*" "$OUT/a.err" | head -1
[ "$(q "SELECT count(*) FROM pipeline.active_load")" = "0" ] || fail "active_load가 바뀜"

echo "== 9. 파일 ↔ DB 조회 동등성 (알림 49건)"
PYTHONPATH="$PYPATH" WATT_POC_INPUT="$PROVIDED" EVIDENCE_RESULTS="$EVIDENCE" "$PY" -m unittest discover -s "$DB_DIR" -p 'test_db_contract.py' -v 2>&1 | tail -15
PYTHONPATH="$PYPATH" WATT_POC_INPUT="$PROVIDED" EVIDENCE_RESULTS="$EVIDENCE" "$PY" -m unittest discover -s "$DB_DIR" -p 'test_db_contract.py' >/dev/null 2>&1 || fail "동등성 테스트 실패"

echo "== 10. 홈 요약 조회 — 비상 경로 provided.* (P3-D06)"
PYPATH_FULL="$(cd "$DB_DIR/../src" && pwd):$(cd "$DB_DIR/../../contracts/src" && pwd)${PYTHONPATH:+:$PYTHONPATH}"
PYTHONPATH="$PYPATH_FULL" "$PY" -c 'import jsonschema, watt_data.query.selection' 2>/dev/null \
  || fail "10단계: '$PY'에서 jsonschema·watt_contracts를 불러올 수 없음(DB_PY 준비 예 참고)"
PYTHONPATH="$PYPATH_FULL" WATT_POC_INPUT="$PROVIDED" "$PY" -m unittest "$DB_DIR/test_db_home_summary_load.py" -v 2>&1 | tail -8
PYTHONPATH="$PYPATH_FULL" WATT_POC_INPUT="$PROVIDED" "$PY" -m unittest "$DB_DIR/test_db_home_summary_load.py" >/dev/null 2>&1 \
  || fail "홈 요약(비상 경로) 시험 실패"

echo "== 완료: 모든 단계 통과 (load_id=$LOAD_ID, evidence_build_id=$EBID). 컨테이너는 종료 시 삭제됨."
