-- 사전 점검(읽기 전용): evidence → metadata 전환 가능 여부. 아무것도 바꾸지 않는다.
-- psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/precheck.sql
-- 적용할 계정(스키마·표 소유 계정)으로 실행해야 권한 판정이 맞다. 판정 뜻은 inspect.sql 첫머리, 절차는 README.md.
-- 오류가 나면 바로 멈추고 종료코드 3을 낸다(포함 파일에서만 켜면 psql이 바깥 파일을 계속 실행하므로 여기서 켠다).
\set ON_ERROR_STOP on
\set src evidence
\set dst metadata
\set mode check
\ir run.sql
