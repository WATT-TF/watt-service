-- make db-init: pgvector 확장, 서비스 스키마(app·rag·lg), 계정 3개(watt_loader·watt_app·watt_readonly), 서비스 영역 권한.
--
-- - 관리자 watt로 실행한다. 반복 실행해도 결과가 같다(비밀번호는 매번 .env 값으로 다시 지정).
-- - 데이터 영역 스키마는 관리자가 data/db/admin/prepare_data_schemas.sql로 loader 소유로 준비한다.
--   이 파일은 해당 SQL을 호출하지 않는다. 적재는 --schema-mode precreated로 생성한 SQL을 쓴다.
--   그 권한은 적재 뒤 db-grants 단계에서 준다(이 파일 범위 밖).
-- - 입력은 환경변수: WATT_DB_NAME, WATT_APP_DB_PASSWORD, WATT_LOADER_DB_PASSWORD, WATT_READONLY_DB_PASSWORD.
-- - 계정·권한은 DB 계약이다. 공용 DB(watt_poc) 적용은 결정로그 승인 뒤에 한다.

\set ON_ERROR_STOP on
\getenv db_name WATT_DB_NAME
\getenv app_pw WATT_APP_DB_PASSWORD
\getenv loader_pw WATT_LOADER_DB_PASSWORD
\getenv readonly_pw WATT_READONLY_DB_PASSWORD

-- ── 입력 확인 ─────────────────────────────────────────────
SELECT coalesce(:'db_name' ~ '^watt_(poc|local|dev_[a-z0-9_]+)$', false) AS db_name_ok,
       coalesce(:'app_pw', '') <> '' AND coalesce(:'loader_pw', '') <> ''
         AND coalesce(:'readonly_pw', '') <> '' AS passwords_ok \gset
\if :db_name_ok
\else
  DO $$ BEGIN RAISE EXCEPTION 'WATT_DB_NAME은 watt_poc(공용), watt_local(각자 PC) 또는 watt_dev_<이름>(소문자·숫자·_)이어야 합니다'; END $$;
\endif
\if :passwords_ok
\else
  DO $$ BEGIN RAISE EXCEPTION '.env에 WATT_APP_DB_PASSWORD, WATT_LOADER_DB_PASSWORD, WATT_READONLY_DB_PASSWORD를 지정해야 합니다'; END $$;
\endif

-- ── 계정 (클러스터 공통) ──────────────────────────────────
SELECT format('CREATE ROLE %I', r)
  FROM unnest(ARRAY['watt_loader', 'watt_app', 'watt_readonly']) AS r
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec

ALTER ROLE watt_loader   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'loader_pw';
ALTER ROLE watt_app      LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'app_pw';
ALTER ROLE watt_readonly LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'readonly_pw';
-- 조회 계정은 트랜잭션 기본값도 읽기 전용
ALTER ROLE watt_readonly SET default_transaction_read_only = on;

-- ── 대상 DB ───────────────────────────────────────────────
SELECT format('CREATE DATABASE %I OWNER watt', :'db_name')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name') \gexec

\connect :"db_name"

-- ── 확장 ──────────────────────────────────────────────────
-- pgvector(rag 임베딩 vector(1024)). public에 두어 모든 계정이 vector 타입을 쓸 수 있다.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

-- ── 서비스 스키마 ─────────────────────────────────────────
-- app·rag: 주인 watt. 구조 변경은 관리자가 한다: app 은 app_schema.sql(make db-app-schema), rag 는 Alembic(생성 SQL 리뷰 후).
-- lg: 주인 watt_app(B안). LangGraph 체크포인터가 setup()으로 테이블을 직접 만든다.
CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION watt;
CREATE SCHEMA IF NOT EXISTS rag AUTHORIZATION watt;
CREATE SCHEMA IF NOT EXISTS lg AUTHORIZATION watt_app;
ALTER SCHEMA app OWNER TO watt;
ALTER SCHEMA rag OWNER TO watt;
ALTER SCHEMA lg OWNER TO watt_app;

-- ── 권한: app·rag ─────────────────────────────────────────
-- watt_app: 읽기·쓰기(구조 변경 없음), watt_readonly: 읽기, watt_loader: 없음
-- app 표의 권한은 여기서 주지 않는다. app_schema.sql(make db-app-schema)이 표마다 정한다
-- (이력 추가만·사용자 조회만·읽기 계정에 비밀번호 해시 숨김). db-init 을 다시 돌려도 그 제한이 풀리지 않게 하고,
-- 기본 권한(ALTER DEFAULT PRIVILEGES)도 rag 에만 둔다. app 에 두면 app_schema.sql 을 거치지 않은 새 표가 처음부터 수정·삭제 가능해진다.
GRANT USAGE ON SCHEMA app, rag TO watt_app, watt_readonly;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA rag TO watt_app;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA rag TO watt_app;
GRANT SELECT ON ALL TABLES IN SCHEMA rag TO watt_readonly;
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA rag
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO watt_app;
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA rag
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO watt_app;
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA rag
  GRANT SELECT ON TABLES TO watt_readonly;
-- 예전 db-init 이 app 에 남긴 기본 권한을 거둔다(반복 실행 안전, app_schema.sql 도 같은 회수를 한다)
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA app REVOKE ALL ON TABLES FROM watt_app, watt_readonly;
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA app REVOKE ALL ON SEQUENCES FROM watt_app, watt_readonly;

-- ── 권한: lg ──────────────────────────────────────────────
-- 주인 watt_app은 모든 권한. watt_readonly: 읽기, watt_loader: 없음
GRANT USAGE ON SCHEMA lg TO watt_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA lg TO watt_readonly;
ALTER DEFAULT PRIVILEGES FOR ROLE watt_app IN SCHEMA lg
  GRANT SELECT ON TABLES TO watt_readonly;

-- 적재 계정은 서비스 영역에 권한이 없다(이전 실행에서 잘못 준 것이 있어도 회수)
REVOKE ALL ON SCHEMA app, rag, lg FROM watt_loader;
REVOKE ALL ON ALL TABLES IN SCHEMA app, rag, lg FROM watt_loader;

\echo db-init 완료: :db_name
