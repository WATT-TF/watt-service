-- 스키마 이름 전환 공통 절차. 직접 실행하지 않고 precheck.sql·apply.sql·rollback_precheck.sql·rollback.sql로 실행한다.
-- 필요한 psql 변수: src, dst, mode(check|apply). 선택: review_ok(REVIEW 항목 수를 확인했다는 표시)
--
-- check: READ ONLY 트랜잭션에서 inspect.sql만 실행하고 ROLLBACK. 아무것도 바꾸지 않는다.
-- apply: 한 트랜잭션에서
--   1) 적재·활성화와 같은 advisory lock(87001401), 근거 3개 표 ACCESS EXCLUSIVE 잠금(lock_timeout 10s)
--   2) inspect.sql 판정. READY가 아니면 변경 없이 끝낸다(DONE은 종료코드 0, 나머지는 오류 종료)
--   3) ALTER SCHEMA src RENAME TO dst, 조회 인덱스 3개 이름 src_* → dst_*
--   4) inspect.sql 재판정(DONE), 표·인덱스 OID와 적재별 행 수가 전환 전과 같은지 확인
--   5) 모두 맞으면 COMMIT, 하나라도 다르면 오류로 끝내 전체 롤백
-- 데이터 행을 복사·삭제·재적재하지 않는다. pipeline.loads(load_id·적재 기록)와 active_load는 건드리지 않는다.
\set ON_ERROR_STOP on
\set QUIET on
\if :{?src}
\else
  \echo '중단: src 변수가 없음. precheck.sql·apply.sql·rollback_precheck.sql·rollback.sql 중 하나로 실행한다'
  DO $$ BEGIN RAISE EXCEPTION 'migration variables missing'; END $$;
\endif
\if :{?review_ok}
\else
  \set review_ok 0
\endif
SELECT :'mode' = 'apply' AS rn_apply, :'mode' IN ('apply', 'check') AS rn_mode_ok \gset
\if :rn_mode_ok
\else
  DO $$ BEGIN RAISE EXCEPTION 'mode는 check 또는 apply'; END $$;
\endif

\if :rn_apply
BEGIN;
\else
BEGIN TRANSACTION READ ONLY;
\endif
SET LOCAL search_path = pg_catalog, pg_temp;
SET LOCAL lock_timeout = '10s';
SELECT format('== %s %s → %s (%s), DB %s, 계정 %s, PostgreSQL %s', :'mode', :'src', :'dst',
              to_char(now(), 'YYYY-MM-DD HH24:MI:SS TZ'), current_database(), current_user, current_setting('server_version')) AS rn_header \gset
\echo :rn_header

\if :rn_apply
SELECT true AS locked FROM (SELECT pg_advisory_xact_lock(87001401)) x \gset rn_
SELECT set_config('watt_rename.src', :'src', true) \gset rn_ignored_
DO $$
DECLARE s text := current_setting('watt_rename.src'); x text; r regclass;
BEGIN
  -- 표 소유 계정이면 먼저 잠근다. 소유자가 아니면 잠그지 않고 inspect.sql이 권한 차단으로 보고한다.
  FOREACH x IN ARRAY ARRAY['facility_crosswalk', 'gen_evidence_daily', 'capacity_history'] LOOP
    r := to_regclass(format('%I.%I', s, x));
    IF r IS NOT NULL AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid = r), 'USAGE') THEN
      EXECUTE format('LOCK TABLE %I.%I IN ACCESS EXCLUSIVE MODE', s, x);
    END IF;
  END LOOP;
END $$;
\endif

\ir inspect.sql
\echo :rn_report
SELECT format('== 판정: %s (차단 %s건, 확인 필요 %s건) — %s', :'rn_state', :'rn_block', :'rn_review', :'rn_action') AS rn_line \gset
\echo :rn_line

\if :rn_apply
  SELECT (:rn_review::int = :'review_ok'::int) AS rn_review_cleared \gset
  \if :rn_ready
    \if :rn_review_cleared
    \else
      SELECT format('== 중단: 확인 필요(REVIEW) %s건을 확인하지 않음. 내용을 확인했으면 -v review_ok=%s 를 붙여 다시 실행한다', :'rn_review', :'rn_review') AS rn_line \gset
      \echo :rn_line
      DO $$ BEGIN RAISE EXCEPTION 'REVIEW 항목 미확인 — 변경 없음'; END $$;
    \endif
    CREATE TEMP TABLE watt_rename_before ON COMMIT DROP AS
      SELECT 'facility_crosswalk'::text AS tbl, load_id, count(*) AS n FROM :"src".facility_crosswalk GROUP BY load_id
      UNION ALL SELECT 'gen_evidence_daily', load_id, count(*) FROM :"src".gen_evidence_daily GROUP BY load_id
      UNION ALL SELECT 'capacity_history', load_id, count(*) FROM :"src".capacity_history GROUP BY load_id;
    CREATE TEMP TABLE watt_rename_oids ON COMMIT DROP AS
      SELECT c.oid, c.relname::text AS relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = :'src';
    \set rn_i1_from :src _facility_crosswalk_lookup
    \set rn_i2_from :src _gen_evidence_daily_lookup
    \set rn_i3_from :src _capacity_history_lookup
    \set rn_i1_to :dst _facility_crosswalk_lookup
    \set rn_i2_to :dst _gen_evidence_daily_lookup
    \set rn_i3_to :dst _capacity_history_lookup
    ALTER SCHEMA :"src" RENAME TO :"dst";
    ALTER INDEX :"dst".:"rn_i1_from" RENAME TO :"rn_i1_to";
    ALTER INDEX :"dst".:"rn_i2_from" RENAME TO :"rn_i2_to";
    ALTER INDEX :"dst".:"rn_i3_from" RENAME TO :"rn_i3_to";
    \echo '== 이름 변경 후 재판정'
    \ir inspect.sql
    \echo :rn_report
    \echo '== 재판정:' :rn_state
    SELECT
      :'rn_state' = 'DONE'
      AND NOT EXISTS (
        SELECT tbl, load_id, n FROM watt_rename_before
        EXCEPT ALL
        (SELECT 'facility_crosswalk', load_id, count(*) FROM :"dst".facility_crosswalk GROUP BY load_id
         UNION ALL SELECT 'gen_evidence_daily', load_id, count(*) FROM :"dst".gen_evidence_daily GROUP BY load_id
         UNION ALL SELECT 'capacity_history', load_id, count(*) FROM :"dst".capacity_history GROUP BY load_id))
      AND NOT EXISTS (
        (SELECT 'facility_crosswalk', load_id, count(*) FROM :"dst".facility_crosswalk GROUP BY load_id
         UNION ALL SELECT 'gen_evidence_daily', load_id, count(*) FROM :"dst".gen_evidence_daily GROUP BY load_id
         UNION ALL SELECT 'capacity_history', load_id, count(*) FROM :"dst".capacity_history GROUP BY load_id)
        EXCEPT ALL
        SELECT tbl, load_id, n FROM watt_rename_before)
      AND (SELECT array_agg(oid ORDER BY oid) FROM watt_rename_oids)
          = (SELECT array_agg(c.oid ORDER BY c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = :'dst')
      AND to_regnamespace(:'src') IS NULL
      AS rn_post_ok,
      (SELECT count(*) FROM watt_rename_before) AS rn_post_groups,
      (SELECT sum(n) FROM watt_rename_before) AS rn_post_rows,
      (SELECT count(*) FROM watt_rename_oids) AS rn_post_rels
    \gset
    \if :rn_post_ok
      COMMIT;
      SELECT format('== 완료(COMMIT): 스키마 %s → %s. 표·인덱스 %s개 OID 그대로, 표×적재 %s묶음 행 %s개 그대로', :'src', :'dst', :'rn_post_rels', :'rn_post_groups', :'rn_post_rows') AS rn_line \gset
      \echo :rn_line
    \else
      \echo '== 사후 확인 실패: 전체 롤백(변경 없음)'
      DO $$ BEGIN RAISE EXCEPTION 'post-check failed — rolled back'; END $$;
    \endif
  \elif :rn_done
    ROLLBACK;
    \echo '== 변경 없음(ROLLBACK): 이미 전환된 상태라 다시 실행해도 바꾸지 않는다'
  \else
    \echo '== 중단: 적용 조건(READY)이 아니어서 변경하지 않음'
    DO $$ BEGIN RAISE EXCEPTION 'not READY — no change'; END $$;
  \endif
\else
ROLLBACK;
\echo '== 점검만 함(READ ONLY, 변경 없음)'
\endif
