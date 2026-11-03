-- app 표 권한 점검(관리자). make db-app-schema 끝과 make smoke 에서 실행한다. app 표가 아직 없으면 건너뛴다.
-- 책임 소재 제한이 풀렸는지 본다: db-init 을 다시 돌리거나 손으로 GRANT 해서 생길 수 있다.
--   watt_app: qa_history·report_events 추가·조회만, documents 추가·조회와 deleted_at 열 수정만,
--             users 조회와 공개 가입 열(login_id·name·team·password_hash) 추가만
--   watt_readonly: 조회만, users 비밀번호 해시는 못 봄
--   그 밖의 app 표·뷰: 두 계정 모두 조회까지만. 쓰기가 필요한 새 표는 app_schema.sql 과 이 파일에 표마다 적는다
--   공통: 열 단위 부여(INSERT·UPDATE·REFERENCES)도 쓰기로 본다(documents.deleted_at UPDATE·users 가입 열 INSERT 만 예외),
--         시퀀스 UPDATE 없음, 스키마 app CREATE 없음,
--         app 의 기본 권한(ALTER DEFAULT PRIVILEGES)으로 두 계정에 자동 부여되는 것 없음(새 표가 처음부터 쓰기 가능해지지 않게)
DO $$
DECLARE
  problems text[] := '{}';
  role_name text;
  allowed text[];
  allowed_update_cols text[];
  allowed_insert_cols text[];
  priv text;
  c record;
  col record;
BEGIN
  IF to_regclass('app.qa_history') IS NULL OR to_regclass('app.users') IS NULL THEN
    RAISE NOTICE 'APP_PRIVILEGE_CHECK_SKIP: app 표 없음(make db-app-schema 전)';
    RETURN;
  END IF;
  IF NOT (has_table_privilege('watt_app', 'app.qa_history', 'SELECT')
          AND has_table_privilege('watt_app', 'app.qa_history', 'INSERT')
          AND has_table_privilege('watt_app', 'app.users', 'SELECT')) THEN
    problems := problems || 'watt_app: qa_history 추가·조회 또는 users 조회 권한 없음'::text;
  END IF;
  -- 공개 가입(P3-B05): 가입 열 넷은 추가할 수 있어야 한다
  FOREACH priv IN ARRAY ARRAY['login_id', 'name', 'team', 'password_hash'] LOOP
    IF NOT has_column_privilege('watt_app', 'app.users', priv, 'INSERT') THEN
      problems := problems || format('watt_app: users.%s 추가(공개 가입) 권한 없음', priv);
    END IF;
  END LOOP;
  -- documents 가 아직 없는 DB(이 표가 들어가기 전 db-app-schema)는 건너뛴다. 있으면 추가·조회와 삭제 표시(deleted_at)가 있어야 한다
  IF to_regclass('app.documents') IS NOT NULL
     AND NOT (has_table_privilege('watt_app', 'app.documents', 'SELECT')
              AND has_table_privilege('watt_app', 'app.documents', 'INSERT')
              AND has_column_privilege('watt_app', 'app.documents', 'deleted_at', 'UPDATE')) THEN
    problems := problems || 'watt_app: documents 추가·조회 또는 deleted_at 수정 권한 없음'::text;
  END IF;

  -- report_events 가 아직 없는 DB 는 건너뛴다. 있으면 watt_app 추가·조회가 있어야 한다(운영보고서 실행 기록)
  IF to_regclass('app.report_events') IS NOT NULL
     AND NOT (has_table_privilege('watt_app', 'app.report_events', 'SELECT')
              AND has_table_privilege('watt_app', 'app.report_events', 'INSERT')) THEN
    problems := problems || 'watt_app: report_events 추가·조회 권한 없음'::text;
  END IF;

  FOREACH role_name IN ARRAY ARRAY['watt_app', 'watt_readonly'] LOOP
    IF has_schema_privilege(role_name, 'app', 'CREATE') THEN
      problems := problems || format('%s: 스키마 app CREATE 가능', role_name);
    END IF;
    FOR c IN SELECT cl.oid, cl.relname, cl.relkind FROM pg_class cl
              WHERE cl.relnamespace = 'app'::regnamespace AND cl.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') ORDER BY cl.relname
    LOOP
      IF c.relkind = 'S' THEN
        IF has_sequence_privilege(role_name, c.oid, 'UPDATE') THEN
          problems := problems || format('%s: 시퀀스 app.%s UPDATE 가능', role_name, c.relname);
        END IF;
        CONTINUE;
      END IF;
      allowed := CASE WHEN role_name = 'watt_app' AND c.relname IN ('qa_history', 'documents', 'report_events') THEN ARRAY['INSERT'] ELSE '{}' END;
      allowed_update_cols := CASE WHEN role_name = 'watt_app' AND c.relname = 'documents' THEN ARRAY['deleted_at'] ELSE '{}' END;
      allowed_insert_cols := CASE WHEN role_name = 'watt_app' AND c.relname = 'users'
                                  THEN ARRAY['login_id', 'name', 'team', 'password_hash'] ELSE '{}' END;
      FOREACH priv IN ARRAY ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'] LOOP
        CONTINUE WHEN priv = ANY (allowed);
        IF has_table_privilege(role_name, c.oid, priv) THEN
          problems := problems || format('%s: app.%s %s 가능', role_name, c.relname, priv);
        ELSIF priv = 'UPDATE' AND cardinality(allowed_update_cols) > 0 THEN
          -- 표 단위 UPDATE 는 위에서 걸렸다. 열 단위는 허용한 열 말고는 하나도 없어야 한다
          FOR col IN SELECT a.attname FROM pg_attribute a
                      WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                        AND a.attname <> ALL (allowed_update_cols)
                        AND has_column_privilege(role_name, c.oid, a.attnum, 'UPDATE')
                      ORDER BY a.attnum
          LOOP
            problems := problems || format('%s: app.%s.%s 열 UPDATE 가능', role_name, c.relname, col.attname);
          END LOOP;
        ELSIF priv = 'INSERT' AND cardinality(allowed_insert_cols) > 0 THEN
          -- 표 단위 INSERT 는 위에서 걸렸다. 열 단위는 가입 열 말고는 하나도 없어야 한다(active·session_version·id 등)
          FOR col IN SELECT a.attname FROM pg_attribute a
                      WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                        AND a.attname <> ALL (allowed_insert_cols)
                        AND has_column_privilege(role_name, c.oid, a.attnum, 'INSERT')
                      ORDER BY a.attnum
          LOOP
            problems := problems || format('%s: app.%s.%s 열 INSERT 가능', role_name, c.relname, col.attname);
          END LOOP;
        ELSIF priv IN ('INSERT', 'UPDATE', 'REFERENCES') AND has_any_column_privilege(role_name, c.oid, priv) THEN
          problems := problems || format('%s: app.%s 열 단위 %s 가능', role_name, c.relname, priv);
        END IF;
      END LOOP;
    END LOOP;
  END LOOP;

  IF has_column_privilege('watt_readonly', 'app.users', 'password_hash', 'SELECT') THEN
    problems := problems || 'watt_readonly: users.password_hash 읽기 가능'::text;
  END IF;

  -- 기본 권한: app 스키마 지정분과 전체(스키마 0) 지정분 모두. db_init.sql 은 rag 에만 기본 권한을 둔다
  FOR c IN SELECT pg_get_userbyid(d.defaclrole) AS creator, pg_get_userbyid(a.grantee) AS grantee, a.privilege_type,
                  CASE WHEN d.defaclnamespace = 0 THEN '모든 스키마' ELSE 'app' END AS scope,
                  CASE d.defaclobjtype WHEN 'r' THEN '표' WHEN 'S' THEN '시퀀스' WHEN 'f' THEN '함수' ELSE d.defaclobjtype::text END AS kind
             FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a
            WHERE (d.defaclnamespace = 'app'::regnamespace OR d.defaclnamespace = 0)
              AND a.grantee IN ('watt_app'::regrole, 'watt_readonly'::regrole)
            ORDER BY 1, 2, 3
  LOOP
    problems := problems || format('기본 권한: %s 가 %s 에 만드는 %s 에 %s %s 자동 부여', c.creator, c.scope, c.kind, c.grantee, c.privilege_type);
  END LOOP;

  IF cardinality(problems) > 0 THEN
    RAISE EXCEPTION 'APP_PRIVILEGE_CHECK_FAILED: %', array_to_string(problems, '; ');
  END IF;
  RAISE NOTICE 'APP_PRIVILEGE_CHECK_OK';
END $$;
