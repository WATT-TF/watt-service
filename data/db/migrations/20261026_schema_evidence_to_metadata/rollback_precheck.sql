-- 역방향 사전 점검(읽기 전용): metadata → evidence 되돌리기 가능 여부. 아무것도 바꾸지 않는다.
-- psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/rollback_precheck.sql
-- 오류가 나면 바로 멈추고 종료코드 3을 낸다(포함 파일에서만 켜면 psql이 바깥 파일을 계속 실행하므로 여기서 켠다).
\set ON_ERROR_STOP on
\set src metadata
\set dst evidence
\set mode check
\ir run.sql
