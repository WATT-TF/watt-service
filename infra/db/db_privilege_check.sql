-- make db-grants·db-load·smoke: 데이터 영역 권한 점검(DEC-20261026-06 3-B, data/db/admin/README.md 7절 보완 2·3).
--
-- - 관리자 watt로 대상 DB에 접속해 실행한다. 아무것도 바꾸지 않는다. 문제가 하나라도 있으면 종료코드 3.
-- - 계정 3개(watt_loader·watt_app·watt_readonly): 존재, SUPERUSER·CREATEDB·CREATEROLE·BYPASSRLS 없음, DB CREATE 없음.
--   precheck.sql은 적재 계정의 DB CREATE를 출력만 하므로, 적재 전에 여기서 막는다(보완 2).
-- - 데이터 영역 = 시스템·public·서비스 영역(app·rag·lg)·리플레이(replay)를 뺀 모든 스키마. 스키마 이름을 여기에 적지 않아
--   데이터 파트가 스키마를 늘리거나 바꿔도 점검에서 빠지지 않는다.
--   · 주인은 적재 계정이어야 한다(3-B).
--   · watt_app·watt_readonly: 스키마 CREATE 없음, 표 INSERT·UPDATE·DELETE·TRUNCATE·REFERENCES·TRIGGER 없음
--     (INSERT·UPDATE·REFERENCES 는 열 단위 부여도), 시퀀스 UPDATE 없음. has_*_privilege는 직접 부여·PUBLIC·상속(역할 멤버십)을 모두 반영한다(보완 3).
-- - 적재 계정은 서비스 영역(app·rag·lg)을 쓰지 못해야 한다.
-- - 리플레이 영역(replay, 주인 watt_replay)은 끝에서 replay_privilege_check.sql 이 WATT_REPLAY_MODE 에 따라 따로 본다.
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

SELECT set_config('watt.loader_role', :'loader_role', false),
       set_config('watt.app_role', :'app_role', false),
       set_config('watt.readonly_role', :'readonly_role', false) \g /dev/null

DO $check$
DECLARE
  loader text := current_setting('watt.loader_role');
  app text := current_setting('watt.app_role');
  ro text := current_setting('watt.readonly_role');
  role_name text;
  r pg_roles%ROWTYPE;
  n record;
  c record;
  problems text[] := '{}';
  data_schemas int := 0;
BEGIN
  FOREACH role_name IN ARRAY ARRAY[loader, app, ro] LOOP
    SELECT * INTO r FROM pg_roles WHERE rolname = role_name;
    IF NOT FOUND THEN
      problems := problems || format('계정 %s 없음(make db-init 먼저)', role_name);
      CONTINUE;
    END IF;
    IF r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls THEN
      problems := problems || format('계정 %s 속성: superuser=%s createdb=%s createrole=%s bypassrls=%s',
                                     role_name, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolbypassrls);
    END IF;
    IF has_database_privilege(role_name, current_database(), 'CREATE') THEN
      problems := problems || format('계정 %s에 DB %s CREATE 권한(직접·PUBLIC·상속 중 하나)', role_name, current_database());
    END IF;
  END LOOP;

  IF array_length(problems, 1) IS NULL THEN
    FOR n IN
      SELECT ns.oid, ns.nspname, pg_get_userbyid(ns.nspowner) AS owner
        FROM pg_namespace ns
       WHERE ns.nspname NOT LIKE 'pg\_%' AND ns.nspname NOT IN ('information_schema', 'public', 'app', 'rag', 'lg', 'replay')
       ORDER BY ns.nspname
    LOOP
      data_schemas := data_schemas + 1;
      IF n.owner <> loader THEN
        problems := problems || format('데이터 스키마 %s 주인이 %s(기대 %s)', n.nspname, n.owner, loader);
      END IF;
      FOREACH role_name IN ARRAY ARRAY[app, ro] LOOP
        IF has_schema_privilege(role_name, n.oid, 'CREATE') THEN
          problems := problems || format('%s: 스키마 %s CREATE', role_name, n.nspname);
        END IF;
        FOR c IN SELECT cl.oid, cl.relname, cl.relkind FROM pg_class cl
                  WHERE cl.relnamespace = n.oid AND cl.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') ORDER BY cl.relname
        LOOP
          IF c.relkind = 'S' THEN
            IF has_sequence_privilege(role_name, c.oid, 'UPDATE') THEN
              problems := problems || format('%s: 시퀀스 %s.%s UPDATE', role_name, n.nspname, c.relname);
            END IF;
          ELSIF has_table_privilege(role_name, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                OR has_any_column_privilege(role_name, c.oid, 'INSERT, UPDATE, REFERENCES') THEN
            problems := problems || format('%s: 표 %s.%s 쓰기·구조 권한(열 단위 포함)', role_name, n.nspname, c.relname);
          END IF;
        END LOOP;
      END LOOP;
    END LOOP;

    FOR n IN SELECT ns.oid, ns.nspname FROM pg_namespace ns WHERE ns.nspname IN ('app', 'rag', 'lg') LOOP
      IF has_schema_privilege(loader, n.oid, 'USAGE') OR has_schema_privilege(loader, n.oid, 'CREATE') THEN
        problems := problems || format('%s: 서비스 스키마 %s 접근', loader, n.nspname);
      END IF;
    END LOOP;
  END IF;

  IF array_length(problems, 1) IS NOT NULL THEN
    RAISE EXCEPTION E'DB_PRIVILEGE_CHECK_FAILED: %건. 관리자가 권한 출처를 확인할 때까지 멈춘다\n%',
      array_length(problems, 1), array_to_string(problems, E'\n');
  END IF;
  RAISE NOTICE 'DB_PRIVILEGE_CHECK_OK: DB %, 데이터 스키마 %개', current_database(), data_schemas;
END
$check$;

\ir replay_privilege_check.sql
