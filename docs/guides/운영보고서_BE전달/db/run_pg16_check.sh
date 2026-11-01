#!/usr/bin/env bash
# report_db_change.sql 을 임시 PG16 컨테이너에서 시험한다. 기존 postgres 컨테이너(:5432)는 건드리지 않는다.
# 사용: run_pg16_check.sh <app_schema.sql 원본> <app_privilege_check.sql 원본> <패치한 app_privilege_check.sql>
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SCHEMA=$1; CHECK_ORIG=$2; CHECK_NEW=$3
NAME=watt-report-pgcheck; PORT=55439
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker run -d --name "$NAME" -e POSTGRES_USER=watt -e POSTGRES_PASSWORD=pgcheck -e POSTGRES_DB=watt_poc \
  -p 127.0.0.1:$PORT:5432 postgres:16 >/dev/null
for _ in $(seq 1 60); do docker exec "$NAME" pg_isready -U watt -d watt_poc >/dev/null 2>&1 && break; sleep 1; done
sleep 2
as() { local user=$1 pass=$2; shift 2; PGPASSWORD=$pass psql -X -q -h 127.0.0.1 -p $PORT -U "$user" -d watt_poc "$@"; }
W() { as watt pgcheck "$@"; }

echo "== 서버: $(W -tAc 'SHOW server_version')"
echo "== 준비: 역할·스키마(db_init 대신)"
W -v ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE watt_app LOGIN PASSWORD 'app';
CREATE ROLE watt_readonly LOGIN PASSWORD 'ro';
CREATE SCHEMA app AUTHORIZATION watt;
GRANT USAGE ON SCHEMA app TO watt_app, watt_readonly;
SQL
echo "== main 의 app_schema.sql 적용(원래 권한 점검 포함)"
cp "$CHECK_ORIG" /tmp/app_privilege_check.sql.$$ ; mkdir -p /tmp/orig.$$ && cp "$SCHEMA" /tmp/orig.$$/app_schema.sql && cp "$CHECK_ORIG" /tmp/orig.$$/app_privilege_check.sql
W -v ON_ERROR_STOP=1 -f /tmp/orig.$$/app_schema.sql 2>&1 | grep -E 'APP_PRIVILEGE|ERROR' || true
echo "== 기존 설치본 흉내: 사용자 1명, 스크랩 1건, 키 없는 옛 자동 보고서 2건"
W -v ON_ERROR_STOP=1 <<'SQL'
INSERT INTO app.users (login_id, name, team, password_hash) VALUES ('tester', '시험', '팀', 'x');
INSERT INTO app.documents (category, format, title, author_user_id, author_name, author_team, data_basis, source, body)
VALUES ('question', 'scrap', '옛 스크랩', 1, '시험', '팀', '{}', '{"type":"queries"}', '{}');
INSERT INTO app.documents (category, format, report_kind, title, author_name, is_auto, data_basis, source, body)
VALUES ('question', 'report', 'monthly', '옛 자동 보고서 A', 'WATT AGENT', true, '{}', '{"type":"old"}', '{}'),
       ('question', 'report', 'monthly', '옛 자동 보고서 B', 'WATT AGENT', true, '{}', '{"type":"old"}', '{}');
SQL
echo "== report_db_change.sql 1회차·2회차(반복 실행)"
W -v ON_ERROR_STOP=1 -f "$HERE/report_db_change.sql" && echo "1회차 OK"
W -v ON_ERROR_STOP=1 -f "$HERE/report_db_change.sql" && echo "2회차 OK"
echo "== 원래 권한 점검(패치 전) — report_events INSERT 때문에 실패해야 정상"
W -v ON_ERROR_STOP=1 -f "$CHECK_ORIG" 2>&1 | grep -oE 'APP_PRIVILEGE_CHECK_[A-Z]+[^;]*report_events[^;]*|APP_PRIVILEGE_CHECK_OK' | head -3 || true
echo "== 패치한 권한 점검"
W -v ON_ERROR_STOP=1 -f "$CHECK_NEW" 2>&1 | grep -E 'APP_PRIVILEGE' || true
echo "== 시험 T1~T8·T11 (watt_app)"
as watt_app app -v step=app -v step_is_app=true -v step_is_ro=false -f "$HERE/pg16_check.sql" 2>&1
echo "== 시험 T9 (watt_readonly)"
as watt_readonly ro -v step=ro -v step_is_app=false -v step_is_ro=true -f "$HERE/pg16_check.sql" 2>&1
echo "== 시험 T10 동시 생성: A 가 키 K4 를 넣고 3초 붙잡는 동안 B 가 같은 키로 넣기"
( as watt_app app -v ON_ERROR_STOP=1 -c "BEGIN" -c "INSERT INTO app.documents (category, format, report_kind, title, author_name, is_auto, data_basis, source, body) VALUES ('report','report','weekly','A',  'WATT AGENT', true, '{}', jsonb_build_object('report_key', repeat('d',64)), '{}') RETURNING 'A inserted id '||id" -c "SELECT pg_sleep(3)" -c "COMMIT" >/tmp/t10a.$$ 2>&1 ) &
sleep 1
START=$(date +%s.%N)
B=$(as watt_app app -tA -v ON_ERROR_STOP=1 -c "INSERT INTO app.documents (category, format, report_kind, title, author_name, is_auto, data_basis, source, body) VALUES ('report','report','weekly','B','WATT AGENT', true, '{}', jsonb_build_object('report_key', repeat('d',64)), '{}') ON CONFLICT DO NOTHING RETURNING id")
END=$(date +%s.%N); wait
echo "A: $(grep -o 'A inserted id [0-9]*' /tmp/t10a.$$)"
echo "B 반환 행: '${B}' (빈 값이어야 함), B 대기 $(python3 -c "print(round($END-$START,1))")초"
echo "K4 문서 수: $(W -tAc "SELECT count(*) FROM app.documents WHERE source->>'report_key' = repeat('d',64)") (1 이어야 함)"
echo "== 데이터가 있는 상태에서 report_db_change.sql 3회차 + 패치한 점검"
W -v ON_ERROR_STOP=1 -f "$HERE/report_db_change.sql" && echo "3회차 OK"
W -v ON_ERROR_STOP=1 -f "$CHECK_NEW" 2>&1 | grep -E 'APP_PRIVILEGE' || true
echo "== 제약·인덱스 확인"
W -tA -c "SELECT conname, convalidated FROM pg_constraint WHERE conrelid = 'app.documents'::regclass AND conname IN ('documents_category_check','documents_auto_report_key') ORDER BY 1" \
      -c "SELECT indexname FROM pg_indexes WHERE schemaname='app' AND indexname='documents_auto_report_key_uq'"
rm -rf /tmp/orig.$$ /tmp/t10a.$$ /tmp/app_privilege_check.sql.$$
echo "== 끝(컨테이너 삭제)"
