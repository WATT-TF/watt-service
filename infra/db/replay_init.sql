-- make db-replay-init: 리플레이(P3-D01)용 계정 watt_replay 와 빈 replay 스키마. 관리자(watt)가 대상 DB에서 실행한다. 반복 실행 안전.
--
-- - db-init 과 따로 둔다. db_init.sql 은 실행할 때마다 기존 계정 3개의 비밀번호·권한을 .env 값으로 다시 지정하므로,
--   공용 DB에서 리플레이를 켜려고 db-init 을 다시 돌리지 않게 하기 위해서다.
-- - 이 파일은 watt_replay 하나만 다룬다. 다른 계정의 비밀번호·권한은 바꾸지 않는다.
-- - WATT_REPLAY_MODE=on 이고 WATT_REPLAY_DB_PASSWORD 가 있을 때만 실행한다. off 로 되돌리는 것(계정·스키마 삭제)은 자동으로 하지 않는다.
-- - replay 표·요청 함수(replay.request_step)는 데이터 쪽 SQL(data/db/admin/, P3-D01)이 watt_replay 로 만든다.
--   리플레이 잠금 키는 87001402 다(적재·활성화가 쓰는 87001401 과 다르게 해서 서로 막지 않는다).
-- - 끝에 db_privilege_check.sql 로 확인한다(replay 검사는 replay_privilege_check.sql).
-- - 계정·권한은 DB 계약이다. 공용 DB(watt_poc) 적용은 결정로그 승인 뒤에 한다.

\set ON_ERROR_STOP on
\getenv replay_mode WATT_REPLAY_MODE
\getenv replay_pw WATT_REPLAY_DB_PASSWORD
\if :{?replay_mode}
\else
  \set replay_mode ''
\endif
\if :{?replay_pw}
\else
  \set replay_pw ''
\endif

SELECT :'replay_mode' = 'on' AS mode_on, :'replay_pw' <> '' AS pw_ok \gset
\if :mode_on
\else
  DO $$ BEGIN RAISE EXCEPTION 'REPLAY_INIT_FAILED: .env 에 WATT_REPLAY_MODE=on 일 때만 실행한다'; END $$;
\endif
\if :pw_ok
\else
  DO $$ BEGIN RAISE EXCEPTION 'REPLAY_INIT_FAILED: .env 에 WATT_REPLAY_DB_PASSWORD 를 지정해야 한다'; END $$;
\endif

BEGIN;

-- ── 계정 (클러스터 공통) ──────────────────────────────────
SELECT 'CREATE ROLE watt_replay'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'watt_replay') \gexec
ALTER ROLE watt_replay LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'replay_pw';
-- 나중에 만드는 함수도 PUBLIC 이 실행하지 못하게(요청 함수는 데이터 SQL 이 watt_app 에만 준다)
ALTER DEFAULT PRIVILEGES FOR ROLE watt_replay REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- ── replay 스키마 (이 DB) ─────────────────────────────────
-- watt_replay 는 DB CREATE 가 없으므로 관리자가 빈 스키마를 만들어 넘겨준다
CREATE SCHEMA IF NOT EXISTS replay AUTHORIZATION watt_replay;
ALTER SCHEMA replay OWNER TO watt_replay;
REVOKE ALL ON SCHEMA replay FROM PUBLIC, watt_loader;
-- watt_app 의 USAGE(요청 함수·상태 조회)는 데이터 SQL 이 준다. 여기서는 구조 변경만 막는다
REVOKE CREATE ON SCHEMA replay FROM watt_app, watt_readonly;

-- ── 다른 스키마에서 watt_replay 회수 ──────────────────────
-- 이전 실행에서 잘못 준 직접 권한을 거둔다. PUBLIC·상속으로 받은 권한은 점검 SQL 이 잡는다
SELECT format('REVOKE ALL ON SCHEMA %1$I FROM watt_replay', nspname),
       format('REVOKE ALL ON ALL TABLES IN SCHEMA %1$I FROM watt_replay', nspname),
       format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %1$I FROM watt_replay', nspname),
       format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %1$I FROM watt_replay', nspname)
  FROM pg_namespace
 WHERE nspname NOT LIKE 'pg\_%' AND nspname NOT IN ('information_schema', 'public', 'replay')
 ORDER BY nspname \gexec
SELECT format('REVOKE CREATE ON DATABASE %I FROM watt_replay', current_database()) \gexec

COMMIT;

\ir db_privilege_check.sql
