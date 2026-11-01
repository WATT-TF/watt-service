-- 리플레이 영역 권한 점검. db_privilege_check.sql 끝에서 불린다(make db-grants·db-load·smoke·db-replay-init).
--
-- - 관리자 watt로 대상 DB에 접속해 실행한다. 아무것도 바꾸지 않는다. 문제가 하나라도 있으면 종료코드 3.
-- - 설치 여부는 .env 의 WATT_REPLAY_MODE(on·off, 기본 off)로 정한다. 자동 판정은 하지 않는다
--   (watt_replay 계정은 클러스터 공통, replay 스키마는 DB별이라 다른 DB용 계정만 있어도 설치로 오판하기 때문).
--   · off: 이 DB에 replay 스키마가 없어야 한다(있으면 설정 오류). 계정이 있는지는 보지 않는다.
--   · on: 계정과 스키마가 모두 있어야 하고(반만 설치된 상태를 놓치지 않게) 아래를 검사한다.
--     watt_replay 속성·DB CREATE 없음, replay 스키마와 그 안의 객체(표·시퀀스·뷰·색인 등)·함수 주인 모두 watt_replay
--     (관리자가 만든 SECURITY DEFINER 함수는 watt_app 이 불러도 superuser 로 돈다. 데이터 쪽 SQL은 SET ROLE watt_replay),
--     watt_app·watt_readonly: replay CREATE·표 쓰기(열 단위 부여 포함) 없음, 함수 실행은 watt_app 의 request_step 하나만,
--     watt_loader: replay 접근 없음, watt_replay: 다른 스키마 접근 없음,
--     replay 함수: PUBLIC 실행 없음, SECURITY DEFINER 면 search_path 고정이고 끝이 pg_temp
--     (pg_temp 를 안 적으면 표 이름을 임시 스키마에서 먼저 찾는다).
\set ON_ERROR_STOP on
\getenv replay_mode WATT_REPLAY_MODE
\if :{?replay_mode}
\else
  \set replay_mode ''
\endif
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

SELECT set_config('watt.replay_mode', coalesce(nullif(:'replay_mode', ''), 'off'), false),
       set_config('watt.loader_role', :'loader_role', false),
       set_config('watt.app_role', :'app_role', false),
       set_config('watt.readonly_role', :'readonly_role', false) \g /dev/null

DO $check$
DECLARE
  mode text := current_setting('watt.replay_mode');
  loader text := current_setting('watt.loader_role');
  app text := current_setting('watt.app_role');
  ro text := current_setting('watt.readonly_role');
  replay_role constant text := 'watt_replay';
  role_name text;
  r pg_roles%ROWTYPE;
  schema_oid oid;
  schema_owner text;
  n record;
  c record;
  f record;
  problems text[] := '{}';
BEGIN
  SELECT ns.oid, pg_get_userbyid(ns.nspowner) INTO schema_oid, schema_owner FROM pg_namespace ns WHERE ns.nspname = 'replay';

  IF mode NOT IN ('on', 'off') THEN
    RAISE EXCEPTION 'REPLAY_PRIVILEGE_CHECK_FAILED: WATT_REPLAY_MODE 는 on·off 중 하나여야 한다(지금 %)', mode;
  END IF;

  IF mode = 'off' THEN
    IF schema_oid IS NOT NULL THEN
      RAISE EXCEPTION 'REPLAY_PRIVILEGE_CHECK_FAILED: WATT_REPLAY_MODE=off 인데 DB %에 replay 스키마가 있다(설정 오류, 검사 우회 방지)',
        current_database();
    END IF;
    RAISE NOTICE 'REPLAY_PRIVILEGE_CHECK_OK: off, DB %에 replay 없음', current_database();
    RETURN;
  END IF;

  SELECT * INTO r FROM pg_roles WHERE rolname = replay_role;
  IF NOT FOUND THEN
    problems := problems || format('계정 %s 없음(make db-replay-init 먼저)', replay_role);
  ELSE
    IF r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls THEN
      problems := problems || format('계정 %s 속성: superuser=%s createdb=%s createrole=%s bypassrls=%s',
                                     replay_role, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolbypassrls);
    END IF;
    IF has_database_privilege(replay_role, current_database(), 'CREATE') THEN
      problems := problems || format('계정 %s에 DB %s CREATE 권한', replay_role, current_database());
    END IF;
  END IF;
  IF schema_oid IS NULL THEN
    problems := problems || format('DB %s에 replay 스키마 없음(make db-replay-init 먼저)', current_database());
  END IF;

  IF array_length(problems, 1) IS NULL THEN
    IF schema_owner <> replay_role THEN
      problems := problems || format('replay 스키마 주인이 %s(기대 %s)', schema_owner, replay_role);
    END IF;

    -- 안의 객체 주인(표·시퀀스·뷰·색인·복합 타입 등 pg_class 전체와 함수)
    FOR c IN SELECT format('replay.%s', cl.relname) AS label, pg_get_userbyid(cl.relowner) AS owner
               FROM pg_class cl WHERE cl.relnamespace = schema_oid
             UNION ALL
             SELECT format('함수 %s', p.oid::regprocedure), pg_get_userbyid(p.proowner)
               FROM pg_proc p WHERE p.pronamespace = schema_oid
             ORDER BY 1
    LOOP
      IF c.owner <> replay_role THEN
        problems := problems || format('%s 주인이 %s(기대 %s, SECURITY DEFINER 면 그 권한으로 실행됨. 만들 때 SET ROLE %s)',
                                       c.label, c.owner, replay_role, replay_role);
      END IF;
    END LOOP;

    FOREACH role_name IN ARRAY ARRAY[app, ro] LOOP
      IF has_schema_privilege(role_name, schema_oid, 'CREATE') THEN
        problems := problems || format('%s: 스키마 replay CREATE', role_name);
      END IF;
      FOR c IN SELECT cl.oid, cl.relname, cl.relkind FROM pg_class cl
                WHERE cl.relnamespace = schema_oid AND cl.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') ORDER BY cl.relname
      LOOP
        IF c.relkind = 'S' THEN
          IF has_sequence_privilege(role_name, c.oid, 'UPDATE') THEN
            problems := problems || format('%s: 시퀀스 replay.%s UPDATE', role_name, c.relname);
          END IF;
        ELSIF has_table_privilege(role_name, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
              OR has_any_column_privilege(role_name, c.oid, 'INSERT, UPDATE, REFERENCES') THEN
          problems := problems || format('%s: 표 replay.%s 쓰기·구조 권한(열 단위 포함, 요청은 함수로만)', role_name, c.relname);
        END IF;
      END LOOP;
    END LOOP;

    IF has_schema_privilege(loader, schema_oid, 'USAGE') OR has_schema_privilege(loader, schema_oid, 'CREATE') THEN
      problems := problems || format('%s: 스키마 replay 접근', loader);
    END IF;

    -- watt_replay → 다른 스키마(데이터 영역·app·rag·lg). public 은 확장 타입용이라 뺀다
    FOR n IN SELECT ns.oid, ns.nspname FROM pg_namespace ns
              WHERE ns.nspname NOT LIKE 'pg\_%' AND ns.nspname NOT IN ('information_schema', 'public', 'replay')
              ORDER BY ns.nspname
    LOOP
      IF has_schema_privilege(replay_role, n.oid, 'USAGE') OR has_schema_privilege(replay_role, n.oid, 'CREATE') THEN
        problems := problems || format('%s: 스키마 %s 접근', replay_role, n.nspname);
      END IF;
    END LOOP;

    -- search_path 값은 proconfig 에 'search_path=a, "b", pg_temp' 꼴로 남는다. 마지막 항목만 본다
    FOR f IN SELECT p.oid, p.proname, p.prosecdef, p.oid::regprocedure::text AS signature,
                    (SELECT substr(cfg, length('search_path=') + 1) FROM unnest(p.proconfig) cfg
                      WHERE cfg LIKE 'search\_path=%') AS search_path,
                    EXISTS (SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                             WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE') AS public_exec
               FROM pg_proc p WHERE p.pronamespace = schema_oid ORDER BY p.proname
    LOOP
      IF f.public_exec THEN
        problems := problems || format('함수 %s: PUBLIC 실행 권한', f.signature);
      END IF;
      IF f.prosecdef AND f.search_path IS NULL THEN
        problems := problems || format('함수 %s: SECURITY DEFINER 인데 search_path 고정 없음', f.signature);
      ELSIF f.prosecdef AND btrim(regexp_replace(f.search_path, '^.*,', ''), ' "') <> 'pg_temp' THEN
        problems := problems || format('함수 %s: SECURITY DEFINER search_path 끝이 pg_temp 아님(지금 %s)', f.signature, f.search_path);
      END IF;
      IF f.proname <> 'request_step' AND has_function_privilege(app, f.oid, 'EXECUTE') THEN
        problems := problems || format('%s: 함수 %s 실행(허용은 request_step 하나)', app, f.signature);
      END IF;
      IF has_function_privilege(ro, f.oid, 'EXECUTE') THEN
        problems := problems || format('%s: 함수 %s 실행', ro, f.signature);
      END IF;
    END LOOP;
  END IF;

  IF array_length(problems, 1) IS NOT NULL THEN
    RAISE EXCEPTION E'REPLAY_PRIVILEGE_CHECK_FAILED: %건. 관리자가 권한 출처를 확인할 때까지 멈춘다\n%',
      array_length(problems, 1), array_to_string(problems, E'\n');
  END IF;
  RAISE NOTICE 'REPLAY_PRIVILEGE_CHECK_OK: on, DB %', current_database();
END
$check$;
