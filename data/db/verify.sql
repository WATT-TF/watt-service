\set ON_ERROR_STOP on
-- psql "$DATABASE_URL" -X -v load_id=적재한적재ID -f verify.sql
-- 결과를 validation.json·expected_generation.json과 비교. "0행이어야 함" 쿼리는 행이 나오면 안 됨.
SELECT load_id,evidence_build_id,status,upstream_quality FROM pipeline.loads WHERE load_id=:'load_id';

SELECT '01' AS source,count(*) AS rows,count(*) FILTER (WHERE "발전량_kWh"=0) AS zero_rows,
 count(*) FILTER (WHERE "발전량_kWh" IS NULL) AS null_rows,sum("발전량_kWh") AS total
 FROM provided.generation_daily WHERE load_id=:'load_id';

SELECT "설비ID",count(*) AS rows,sum("발전량_kWh") AS generation_kwh,count(*) FILTER (WHERE "발전량_kWh"=0) AS zero_rows
 FROM provided.generation_daily WHERE load_id=:'load_id' GROUP BY "설비ID" ORDER BY "설비ID";

SELECT "유형코드",count(*) AS alerts,sum("일수") AS affected_days
 FROM monitoring.alerts WHERE load_id=:'load_id' GROUP BY "유형코드" ORDER BY "유형코드";

SELECT (SELECT count(*) FROM provided.smp_hourly WHERE load_id=:'load_id') AS smp_hourly_rows,
       (SELECT count(*) FROM monitoring.alert_dates WHERE load_id=:'load_id') AS alert_date_rows,
       (SELECT sum("일수") FROM monitoring.alerts WHERE load_id=:'load_id') AS alert_days_sum,
       (SELECT count(*) FROM metadata.gen_evidence_daily WHERE load_id=:'load_id' AND provided_status='행 없음') AS missing_rows;

-- 0행이어야 함: 근거와 다른 적재 묶음의 evidence_build_id
SELECT 'evidence_build_id 불일치' AS problem, t FROM (
 SELECT 'alerts' AS t FROM monitoring.alerts a JOIN pipeline.loads l USING (load_id)
  WHERE a.load_id=:'load_id' AND a.evidence_build_id<>l.evidence_build_id
 UNION ALL
 SELECT 'gen_evidence_daily' FROM metadata.gen_evidence_daily e JOIN pipeline.loads l USING (load_id)
  WHERE e.load_id=:'load_id' AND e.evidence_build_id<>l.evidence_build_id) x;

-- 0행이어야 함: 01과 근거의 제공 발전량 대조
SELECT g."설비ID",g."일자" FROM provided.generation_daily g
 LEFT JOIN metadata.gen_evidence_daily e ON e.load_id=g.load_id AND e.facility_id=g."설비ID" AND e.date=g."일자"
 WHERE g.load_id=:'load_id' AND (e.row_key IS NULL OR e.provided_generation_kwh IS DISTINCT FROM g."발전량_kWh");

-- 0행이어야 함: 알림 해당일자 중 근거가 없는 날짜
SELECT d."알림ID",d."일자" FROM monitoring.alert_dates d
 LEFT JOIN metadata.gen_evidence_daily e ON e.load_id=d.load_id AND e.facility_id=d."설비ID" AND e.date=d."일자"
 WHERE d.load_id=:'load_id' AND e.row_key IS NULL;

-- 0행이어야 함: 연결표의 날짜 수와 알림 일수가 다른 알림
SELECT a."알림ID",a."일수",count(d.*) AS linked FROM monitoring.alerts a
 LEFT JOIN monitoring.alert_dates d ON d.load_id=a.load_id AND d."알림ID"=a."알림ID"
 WHERE a.load_id=:'load_id' GROUP BY a."알림ID",a."일수" HAVING count(d.*)<>a."일수";
