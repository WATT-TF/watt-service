-- 관리자 작업(DEC-20261026-06 3-B): 조회 계정에 데이터 영역 읽기 권한을 준다(db-grants).
--
--   psql "$ADMIN_DATABASE_URL" -X -v loader_role=watt_loader -v app_role=watt_app -v readonly_role=watt_readonly \
--        -f data/db/admin/grant_data_read.sql
--
-- - prepare_data_schemas.sql 뒤에, 첫 적재 전이나 후에 실행한다. 반복 실행해도 결과가 같다.
-- - 이미 있는 표: GRANT SELECT. 앞으로 적재 계정이 만들 표: ALTER DEFAULT PRIVILEGES FOR ROLE <적재 계정>.
--   기본 권한은 표를 실제로 만드는 역할(적재 계정)에 걸어야 하며, 이미 있는 표에는 소급하지 않는다.
-- - 조회 계정에는 USAGE·SELECT만 준다. 쓰기·DDL 권한은 주지 않는다.
-- - 스키마 목록은 data/db/etl.py DATA_SCHEMAS와 같아야 한다(data/db/test_admin_sql.py가 확인).
\set ON_ERROR_STOP on
\if :{?loader_role}
\else
  \set loader_role watt_loader
\endif
\if :{?app_role}
\else
  \set app_role watt_app
\endif
\if :{?readonly_role}
\else
  \set readonly_role watt_readonly
\endif

BEGIN;
SELECT pg_advisory_xact_lock(87001401);
GRANT USAGE ON SCHEMA pipeline, provided, metadata, monitoring TO :"app_role", :"readonly_role";
GRANT SELECT ON ALL TABLES IN SCHEMA pipeline, provided, metadata, monitoring TO :"app_role", :"readonly_role";
ALTER DEFAULT PRIVILEGES FOR ROLE :"loader_role" IN SCHEMA pipeline, provided, metadata, monitoring
  GRANT SELECT ON TABLES TO :"app_role", :"readonly_role";
COMMIT;
\echo grant_data_read 완료
