-- report_db_change.sql 시험(임시 PG16). run_pg16_check.sh 가 순서대로 부른다. ON_ERROR_STOP on.
-- 의도한 실패는 DO 블록 안에서 예외를 잡아 "기대한 오류"인지 확인한다(밖으로 새면 시험 실패).
\set ON_ERROR_STOP on

\if :{?step}
\else
  \echo 'step 변수 필요'
  \quit
\endif

\if :step_is_app
-- ===== watt_app 으로 실행 =====
\echo '[T1] 수동 보고서 추가(category=report)'
INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, author_team, is_auto, data_basis, source, body)
VALUES ('report', 'report', 'weekly', '수동 주간', 1, '시험', '팀', false, '{}', '{"type":"report"}', '{}') RETURNING id;

\echo '[T2] 자동 보고서 키 K1 추가'
INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, author_team, is_auto, data_basis, source, body)
VALUES ('report', 'report', 'weekly', '자동 주간 K1', NULL, 'WATT AGENT', NULL, true, '{}',
        jsonb_build_object('type', 'report', 'report_key', repeat('a', 64)), '{}')
ON CONFLICT DO NOTHING RETURNING id AS k1_id \gset
\echo 'k1_id =' :k1_id

\echo '[T3] 같은 키 다시 → 0행, 키로 기존 id 조회'
INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, author_team, is_auto, data_basis, source, body)
VALUES ('report', 'report', 'weekly', '자동 주간 K1 다시', NULL, 'WATT AGENT', NULL, true, '{}',
        jsonb_build_object('type', 'report', 'report_key', repeat('a', 64)), '{}')
ON CONFLICT DO NOTHING RETURNING id;
SELECT id AS existing_id, (id = :k1_id) AS same_as_k1 FROM app.documents
 WHERE is_auto AND format = 'report' AND source ->> 'report_key' = repeat('a', 64);

\echo '[T4] 자동 보고서 키 없음 → CHECK 위반이어야 함'
DO $$ BEGIN
  INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, is_auto, data_basis, source, body)
  VALUES ('report', 'report', 'weekly', '키 없음', NULL, 'WATT AGENT', true, '{}', '{"type":"report"}', '{}');
  RAISE EXCEPTION 'T4 실패: 키 없는 자동 보고서가 들어감';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'T4 OK: %', SQLERRM;
END $$;

\echo '[T5] 문서 + 저장 완료 이벤트 한 트랜잭션'
BEGIN;
INSERT INTO app.report_events (attempt_id, event, trigger, report_kind, period_start, report_key)
VALUES ('11111111-1111-4111-8111-111111111111', 'started', 'backfill', 'monthly', '2025-04-01', repeat('b', 64));
INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, is_auto, data_basis, source, body)
VALUES ('report', 'report', 'monthly', '자동 월간 K2', NULL, 'WATT AGENT', true, '{}',
        jsonb_build_object('type', 'report', 'report_key', repeat('b', 64)), '{}')
ON CONFLICT DO NOTHING RETURNING id AS k2_id \gset
INSERT INTO app.report_events (attempt_id, event, trigger, report_kind, period_start, report_key, document_id, detail)
VALUES ('11111111-1111-4111-8111-111111111111', 'saved', 'backfill', 'monthly', '2025-04-01', repeat('b', 64), :k2_id,
        '{"row_check_04":{"rows":179,"mismatched":0,"max_abs_diff_won":0}}');
COMMIT;
SELECT event, document_id = :k2_id AS linked FROM app.report_events
 WHERE attempt_id = '11111111-1111-4111-8111-111111111111' ORDER BY id;

\echo '[T6] 문서 저장 뒤 이벤트 실패 → 문서도 되돌려져야 함'
DO $$ BEGIN
  INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, is_auto, data_basis, source, body)
  VALUES ('report', 'report', 'monthly', '자동 월간 K3', NULL, 'WATT AGENT', true, '{}',
          jsonb_build_object('type', 'report', 'report_key', repeat('c', 64)), '{}');
  INSERT INTO app.report_events (attempt_id, event, trigger) VALUES (gen_random_uuid(), 'oops', 'backfill');
  RAISE EXCEPTION 'T6 실패: 잘못된 이벤트가 들어감';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'T6 OK(이벤트 거부): %', SQLERRM;
END $$;
SELECT count(*) AS k3_docs_should_be_0 FROM app.documents WHERE source ->> 'report_key' = repeat('c', 64);

\echo '[T7] 실패 이벤트는 stage·error_code 필수'
DO $$ BEGIN
  INSERT INTO app.report_events (attempt_id, event, trigger) VALUES (gen_random_uuid(), 'failed', 'manual');
  RAISE EXCEPTION 'T7 실패';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'T7 OK: %', SQLERRM;
END $$;
INSERT INTO app.report_events (attempt_id, event, trigger, report_kind, period_start, stage, error_code, message, detail)
VALUES (gen_random_uuid(), 'failed', 'manual', 'weekly', '2025-04-14', 'row_check_04', 'provided_file_value_diff',
        '제공 파일 간 값 차이', '{"rows":41,"mismatched":1,"max_abs_diff_won":3,"items":[{"facility_id":"BR-PV01","date":"2025-04-15"}]}');

\echo '[T8] watt_app 은 실행 기록을 고치거나 지울 수 없음'
DO $$ BEGIN
  UPDATE app.report_events SET message = 'x' WHERE false;
  RAISE EXCEPTION 'T8 실패: UPDATE 가능';
EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'T8 OK(UPDATE 거부)';
END $$;
DO $$ BEGIN
  DELETE FROM app.report_events WHERE false;
  RAISE EXCEPTION 'T8 실패: DELETE 가능';
EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'T8 OK(DELETE 거부)';
END $$;

\echo '[T11] 없는 분류는 거부'
DO $$ BEGIN
  INSERT INTO app.documents (category, format, report_kind, title, author_user_id, author_name, is_auto, data_basis, source, body)
  VALUES ('bogus', 'report', 'weekly', 'x', 1, 'x', false, '{}', '{}', '{}');
  RAISE EXCEPTION 'T11 실패';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'T11 OK: %', SQLERRM;
END $$;
\endif

\if :step_is_ro
\echo '[T9] watt_readonly 는 조회만'
SELECT count(*) AS events_visible FROM app.report_events;
DO $$ BEGIN
  INSERT INTO app.report_events (attempt_id, event, trigger) VALUES (gen_random_uuid(), 'started', 'manual');
  RAISE EXCEPTION 'T9 실패: readonly INSERT 가능';
EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'T9 OK(INSERT 거부)';
END $$;
\endif
