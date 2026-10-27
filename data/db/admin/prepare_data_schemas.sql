-- 관리자 작업(DEC-20261026-06 3-B): 데이터 영역 스키마를 적재 계정 소유로 미리 만든다.
--
--   psql "$ADMIN_DATABASE_URL" -X -v loader_role=watt_loader -f data/db/admin/prepare_data_schemas.sql
--
-- - 관리자(DB 소유자이면서 적재 계정의 멤버이거나 superuser)가 실행한다. 적재 계정은 실행하지 않는다.
-- - 적재 계정 확인: 존재, NOSUPERUSER·NOCREATEDB·NOCREATEROLE, DB CREATE 권한 없음. 어긋나면 아무것도 바꾸지 않고 종료코드 3.
-- - 스키마가 없으면 적재 계정 소유로 만든다. 이미 있으면 소유자가 적재 계정인지 확인만 한다.
--   소유자가 다르면 소유권을 바꾸지 않고 중단한다(누가 왜 만들었는지 관리자가 확인).
-- - 적재 계정에 DB CONNECT·TEMP를 준다(적재의 행 해시 검증과 activate.sql이 임시 표를 쓴다). DB CREATE는 주지 않는다.
-- - 반복 실행해도 결과가 같다. 표·행은 만들거나 바꾸지 않는다. 표는 적재 계정이 etl.py --schema-mode precreated의 load.sql로 만든다.
-- - 스키마 목록은 data/db/etl.py DATA_SCHEMAS와 같아야 한다(data/db/test_admin_sql.py가 확인).
\set ON_ERROR_STOP on
\if :{?loader_role}
\else
  \set loader_role watt_loader
\endif

BEGIN;
SELECT pg_advisory_xact_lock(87001401);
SELECT set_config('watt.loader_role', :'loader_role', true);

DO $prepare$
DECLARE
  loader text := current_setting('watt.loader_role');
  r pg_roles%ROWTYPE;
  s text;
  owner_name text;
BEGIN
  SELECT * INTO r FROM pg_roles WHERE rolname = loader;
  IF NOT FOUND THEN
    RAISE EXCEPTION '적재 계정 %이 없습니다. 계정은 인프라 초기화(db_init)에서 만든다', loader;
  END IF;
  IF r.rolsuper OR r.rolcreatedb OR r.rolcreaterole THEN
    RAISE EXCEPTION '적재 계정 %은 NOSUPERUSER·NOCREATEDB·NOCREATEROLE이어야 합니다(super=% createdb=% createrole=%)',
      loader, r.rolsuper, r.rolcreatedb, r.rolcreaterole;
  END IF;
  IF has_database_privilege(loader, current_database(), 'CREATE') THEN
    RAISE EXCEPTION '적재 계정 %에 DB % CREATE 권한이 있습니다. 3-B는 DB CREATE 없이 운영한다. 관리자가 권한 출처(직접·PUBLIC)를 확인해 회수한 뒤 다시 실행한다',
      loader, current_database();
  END IF;
  FOREACH s IN ARRAY ARRAY['pipeline', 'provided', 'metadata', 'monitoring'] LOOP
    SELECT pg_get_userbyid(nspowner) INTO owner_name FROM pg_namespace WHERE nspname = s;
    IF NOT FOUND THEN
      EXECUTE format('CREATE SCHEMA %I AUTHORIZATION %I', s, loader);
      RAISE NOTICE '스키마 % 생성(소유자 %)', s, loader;
    ELSIF owner_name <> loader THEN
      RAISE EXCEPTION '스키마 %의 소유자가 %입니다(기대 %). 소유권을 자동으로 바꾸지 않습니다', s, owner_name, loader;
    ELSE
      RAISE NOTICE '스키마 % 있음(소유자 %)', s, loader;
    END IF;
  END LOOP;
  EXECUTE format('GRANT CONNECT, TEMP ON DATABASE %I TO %I', current_database(), loader);
END $prepare$;

SELECT n.nspname AS schema, pg_get_userbyid(n.nspowner) AS owner
  FROM pg_namespace n
 WHERE n.nspname IN ('pipeline', 'provided', 'metadata', 'monitoring')
 ORDER BY n.nspname;
SELECT :'loader_role' AS loader,
       has_database_privilege(:'loader_role', current_database(), 'CONNECT') AS db_connect,
       has_database_privilege(:'loader_role', current_database(), 'TEMP') AS db_temp,
       has_database_privilege(:'loader_role', current_database(), 'CREATE') AS db_create;
COMMIT;
\echo prepare_data_schemas 완료
