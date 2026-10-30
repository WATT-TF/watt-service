-- app 표 권한 점검(관리자). make db-app-schema 끝과 make smoke 에서 실행한다. app 표가 아직 없으면 건너뛴다.
-- 책임 소재 제한이 풀렸는지 본다: db-init 을 다시 돌리거나 손으로 GRANT 해서 생길 수 있다.
--   watt_app: qa_history 추가·조회만, users 조회만 / watt_readonly: 조회만, users 비밀번호 해시는 못 봄
DO $$
DECLARE
  problems text[] := '{}';
  priv text;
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
  FOREACH priv IN ARRAY ARRAY['UPDATE', 'DELETE', 'TRUNCATE'] LOOP
    IF has_table_privilege('watt_app', 'app.qa_history', priv) THEN
      problems := problems || format('watt_app: qa_history %s 가능', priv);
    END IF;
  END LOOP;
  FOREACH priv IN ARRAY ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE'] LOOP
    IF has_table_privilege('watt_app', 'app.users', priv) THEN
      problems := problems || format('watt_app: users %s 가능', priv);
    END IF;
    IF has_table_privilege('watt_readonly', 'app.qa_history', priv) OR has_table_privilege('watt_readonly', 'app.users', priv) THEN
      problems := problems || format('watt_readonly: app 표 %s 가능', priv);
    END IF;
  END LOOP;
  IF has_column_privilege('watt_readonly', 'app.users', 'password_hash', 'SELECT') THEN
    problems := problems || 'watt_readonly: users.password_hash 읽기 가능'::text;
  END IF;
  IF cardinality(problems) > 0 THEN
    RAISE EXCEPTION 'APP_PRIVILEGE_CHECK_FAILED: %', array_to_string(problems, '; ');
  END IF;
  RAISE NOTICE 'APP_PRIVILEGE_CHECK_OK';
END $$;
