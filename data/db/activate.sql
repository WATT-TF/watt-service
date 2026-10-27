\set ON_ERROR_STOP on
-- psql "$DATABASE_URL" -X -v load_id=검토한적재ID -f activate.sql
-- 별도 품질 검토 후 upstream_quality='REVIEWED'로 기록된 적재만 서비스 포인터로 지정한다.
BEGIN;
SELECT pg_advisory_xact_lock(87001401);
CREATE TEMP TABLE selected_load ON COMMIT DROP AS
 SELECT load_id FROM pipeline.loads
 WHERE load_id=:'load_id' AND status='VALIDATED' AND upstream_quality='REVIEWED';
DO $$ BEGIN
 IF (SELECT count(*) FROM selected_load) <> 1 THEN
  RAISE EXCEPTION '검토 완료한 적재ID(load_id)가 필요합니다';
 END IF;
END $$;
INSERT INTO pipeline.active_load(slot,load_id)
 SELECT 'service',load_id FROM selected_load
 ON CONFLICT(slot) DO UPDATE SET load_id=excluded.load_id;
COMMIT;
