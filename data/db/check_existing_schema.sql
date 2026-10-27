\set ON_ERROR_STOP on
-- 대상 서버 DB의 기존 구조를 WATT 적재 패키지 v2 기대 구조와 대조한다. **읽기 전용**(READ ONLY 트랜잭션 후 ROLLBACK).
-- psql "$DATABASE_URL" -X -f data/db/check_existing_schema.sql
-- 판정은 테이블별 기대 구조(열 이름·자료형·기본 키) 기준. build_id 같은 열 하나만으로 v1이라고 단정하지 않는다.
--   v2 구조와 일치                     → v2 적재 가능(같은 load_id 재적재는 행 수 불변)
--   없음 — v2 적재 시 새로 생성         → 문제 없음
--   구조 다름 — 확인 대상               → v2 load.sql이 CREATE TABLE IF NOT EXISTS로 건너뛰고 적재가 실패함. 적용 방법을 먼저 정할 것
--   v2에 없는 테이블 — 확인 대상        → 같은 스키마의 다른 테이블(v1 pipeline.builds 등). 용도 확인
--   이전 스키마 이름(evidence) — …      → 2026-10-26 전 코드가 만든 근거 3개 표(metadata 기대 구조와 대조). 새 load.sql을 돌리기 전에
--                                         migrations/20261026_schema_evidence_to_metadata/precheck.sql로 이름 전환을 판단
--   없음 — evidence 전환 먼저           → 위 표가 있는 DB에서 metadata 쪽 표. 새 load.sql을 먼저 돌리면 두 스키마가 함께 생김
--   (충돌) — metadata와 함께 있음        → 두 스키마가 모두 있음. 이름 전환 도구도 변경 없이 중단한다(자동 병합·삭제 없음)
-- 기존 테이블 삭제·이름 변경·스키마 변경은 이 파일에서 하지 않는다.
BEGIN TRANSACTION READ ONLY;
WITH expected(table_schema, table_name, column_name, data_type) AS (VALUES
 ('metadata','capacity_history','load_id','text'),
 ('metadata','capacity_history','row_key','text'),
 ('metadata','capacity_history','설비ID','text'),
 ('metadata','capacity_history','출처','text'),
 ('metadata','capacity_history','버전','text'),
 ('metadata','capacity_history','설비용량_kW','numeric'),
 ('metadata','capacity_history','적용_시작','date'),
 ('metadata','capacity_history','적용_종료','date'),
 ('metadata','capacity_history','일수','integer'),
 ('metadata','capacity_history','원래_단위','text'),
 ('metadata','capacity_history','용도','text'),
 ('metadata','capacity_history','source_file','text'),
 ('metadata','capacity_history','raw_record','jsonb'),
 ('metadata','capacity_history','row_hash','text'),
 ('metadata','facility_crosswalk','load_id','text'),
 ('metadata','facility_crosswalk','row_key','text'),
 ('metadata','facility_crosswalk','설비ID','text'),
 ('metadata','facility_crosswalk','표시명','text'),
 ('metadata','facility_crosswalk','발전설비명_원본(00·01·원본API)','text'),
 ('metadata','facility_crosswalk','사업현황_사업명(00)','text'),
 ('metadata','facility_crosswalk','원본API_20231231_설비명','text'),
 ('metadata','facility_crosswalk','원본API_20231231_대응근거','text'),
 ('metadata','facility_crosswalk','일별실적API_코드(발전소:호기)','text'),
 ('metadata','facility_crosswalk','일별실적API_발전소명','text'),
 ('metadata','facility_crosswalk','일별실적API_대응근거','text'),
 ('metadata','facility_crosswalk','발전실적조회_발전소','text'),
 ('metadata','facility_crosswalk','사업현황API_사업명','text'),
 ('metadata','facility_crosswalk','설비현황API_설비명','text'),
 ('metadata','facility_crosswalk','실시간API_본부:설비명','text'),
 ('metadata','facility_crosswalk','비고','text'),
 ('metadata','facility_crosswalk','source_file','text'),
 ('metadata','facility_crosswalk','raw_record','jsonb'),
 ('metadata','facility_crosswalk','row_hash','text'),
 ('metadata','gen_evidence_daily','load_id','text'),
 ('metadata','gen_evidence_daily','row_key','text'),
 ('metadata','gen_evidence_daily','facility_id','text'),
 ('metadata','gen_evidence_daily','date','date'),
 ('metadata','gen_evidence_daily','provided_status','text'),
 ('metadata','gen_evidence_daily','provided_generation_kwh','numeric'),
 ('metadata','gen_evidence_daily','provided_raw_generation','numeric'),
 ('metadata','gen_evidence_daily','provided_capacity_kw','numeric'),
 ('metadata','gen_evidence_daily','solar_api_status','text'),
 ('metadata','gen_evidence_daily','evidence_build_id','text'),
 ('metadata','gen_evidence_daily','source_file','text'),
 ('metadata','gen_evidence_daily','raw_record','json'),
 ('metadata','gen_evidence_daily','row_hash','text'),
 ('monitoring','alert_dates','load_id','text'),
 ('monitoring','alert_dates','row_key','text'),
 ('monitoring','alert_dates','알림ID','text'),
 ('monitoring','alert_dates','순번','integer'),
 ('monitoring','alert_dates','일자','date'),
 ('monitoring','alert_dates','설비ID','text'),
 ('monitoring','alert_dates','source_file','text'),
 ('monitoring','alert_dates','raw_record','jsonb'),
 ('monitoring','alert_dates','row_hash','text'),
 ('monitoring','alerts','load_id','text'),
 ('monitoring','alerts','row_key','text'),
 ('monitoring','alerts','알림ID','text'),
 ('monitoring','alerts','순번','integer'),
 ('monitoring','alerts','유형코드','text'),
 ('monitoring','alerts','구분','text'),
 ('monitoring','alerts','설비ID','text'),
 ('monitoring','alerts','시작','date'),
 ('monitoring','alerts','종료','date'),
 ('monitoring','alerts','일수','integer'),
 ('monitoring','alerts','원인판정','text'),
 ('monitoring','alerts','evidence_build_id','text'),
 ('monitoring','alerts','source_file','text'),
 ('monitoring','alerts','raw_record','json'),
 ('monitoring','alerts','row_hash','text'),
 ('pipeline','active_load','slot','text'),
 ('pipeline','active_load','load_id','text'),
 ('pipeline','loads','load_id','text'),
 ('pipeline','loads','etl_version','text'),
 ('pipeline','loads','evidence_build_id','text'),
 ('pipeline','loads','manifest','jsonb'),
 ('pipeline','loads','source_build_info','json'),
 ('pipeline','loads','upstream_quality','text'),
 ('pipeline','loads','status','text'),
 ('pipeline','loads','created_at','timestamp with time zone'),
 ('provided','facilities','load_id','text'),
 ('provided','facilities','row_key','text'),
 ('provided','facilities','설비ID','text'),
 ('provided','facilities','발전설비명_원본','text'),
 ('provided','facilities','사업현황_사업명','text'),
 ('provided','facilities','발전본부','text'),
 ('provided','facilities','설치유형_추정','text'),
 ('provided','facilities','기간시작','date'),
 ('provided','facilities','기간종료','date'),
 ('provided','facilities','일수','integer'),
 ('provided','facilities','설비용량_kW','numeric'),
 ('provided','facilities','평균이용률','numeric'),
 ('provided','facilities','ASOS지점','text'),
 ('provided','facilities','ASOS지점명','text'),
 ('provided','facilities','SMP지역','text'),
 ('provided','facilities','소재지','text'),
 ('provided','facilities','비고','text'),
 ('provided','facilities','설비용량_변경이력','text'),
 ('provided','facilities','source_file','text'),
 ('provided','facilities','raw_record','jsonb'),
 ('provided','facilities','row_hash','text'),
 ('provided','generation_daily','load_id','text'),
 ('provided','generation_daily','row_key','text'),
 ('provided','generation_daily','설비ID','text'),
 ('provided','generation_daily','발전설비명_원본','text'),
 ('provided','generation_daily','발전본부','text'),
 ('provided','generation_daily','설치유형_추정','text'),
 ('provided','generation_daily','일자','date'),
 ('provided','generation_daily','설비용량_kW','numeric'),
 ('provided','generation_daily','발전량_kWh','numeric'),
 ('provided','generation_daily','이용률','numeric'),
 ('provided','generation_daily','단위보정','text'),
 ('provided','generation_daily','발전량_원본_kWh','numeric'),
 ('provided','generation_daily','발전량_이상플래그','text'),
 ('provided','generation_daily','source_file','text'),
 ('provided','generation_daily','raw_record','jsonb'),
 ('provided','generation_daily','row_hash','text'),
 ('provided','integrated_daily','load_id','text'),
 ('provided','integrated_daily','row_key','text'),
 ('provided','integrated_daily','설비ID','text'),
 ('provided','integrated_daily','발전설비명_원본','text'),
 ('provided','integrated_daily','발전본부','text'),
 ('provided','integrated_daily','설치유형_추정','text'),
 ('provided','integrated_daily','일자','date'),
 ('provided','integrated_daily','설비용량_kW','numeric'),
 ('provided','integrated_daily','발전량_kWh','numeric'),
 ('provided','integrated_daily','이용률','numeric'),
 ('provided','integrated_daily','단위보정','text'),
 ('provided','integrated_daily','발전량_원본_kWh','numeric'),
 ('provided','integrated_daily','발전량_이상플래그','text'),
 ('provided','integrated_daily','평균기온_C','numeric'),
 ('provided','integrated_daily','최고기온_C','numeric'),
 ('provided','integrated_daily','최저기온_C','numeric'),
 ('provided','integrated_daily','강수량_mm','numeric'),
 ('provided','integrated_daily','평균풍속_ms','numeric'),
 ('provided','integrated_daily','평균습도_pct','numeric'),
 ('provided','integrated_daily','일조합_hr','numeric'),
 ('provided','integrated_daily','일사합_MJm2','numeric'),
 ('provided','integrated_daily','일사관측시간수','integer'),
 ('provided','integrated_daily','평균전운량','numeric'),
 ('provided','integrated_daily','적설최대_cm','numeric'),
 ('provided','integrated_daily','관측시간수','integer'),
 ('provided','integrated_daily','주간평균전운량','numeric'),
 ('provided','integrated_daily','주간평균기온_C','numeric'),
 ('provided','integrated_daily','일사데이터유무','text'),
 ('provided','integrated_daily','SMP_주간평균_07to18','numeric'),
 ('provided','integrated_daily','SMP_일가중평균_KPX','numeric'),
 ('provided','integrated_daily','SMP_최대','numeric'),
 ('provided','integrated_daily','SMP_최소','numeric'),
 ('provided','integrated_daily','추정정산액_원','numeric'),
 ('provided','integrated_daily','기상데이터유무','text'),
 ('provided','integrated_daily','source_file','text'),
 ('provided','integrated_daily','raw_record','jsonb'),
 ('provided','integrated_daily','row_hash','text'),
 ('provided','smp_daily','load_id','text'),
 ('provided','smp_daily','row_key','text'),
 ('provided','smp_daily','일자','date'),
 ('provided','smp_daily','SMP지역','text'),
 ('provided','smp_daily','SMP_주간평균_07to18','numeric'),
 ('provided','smp_daily','SMP_일가중평균_KPX','numeric'),
 ('provided','smp_daily','SMP_단순평균','numeric'),
 ('provided','smp_daily','SMP_최대','numeric'),
 ('provided','smp_daily','SMP_최소','numeric'),
 ('provided','smp_daily','source_file','text'),
 ('provided','smp_daily','raw_record','jsonb'),
 ('provided','smp_daily','row_hash','text'),
 ('provided','smp_hourly','load_id','text'),
 ('provided','smp_hourly','row_key','text'),
 ('provided','smp_hourly','SMP지역','text'),
 ('provided','smp_hourly','일자','date'),
 ('provided','smp_hourly','정산시간','integer'),
 ('provided','smp_hourly','SMP','numeric'),
 ('provided','smp_hourly','source_file','text'),
 ('provided','smp_hourly','raw_record','jsonb'),
 ('provided','smp_hourly','row_hash','text'),
 ('provided','weather_daily','load_id','text'),
 ('provided','weather_daily','row_key','text'),
 ('provided','weather_daily','ASOS지점','text'),
 ('provided','weather_daily','일자','date'),
 ('provided','weather_daily','평균기온_C','numeric'),
 ('provided','weather_daily','최고기온_C','numeric'),
 ('provided','weather_daily','최저기온_C','numeric'),
 ('provided','weather_daily','강수량_mm','numeric'),
 ('provided','weather_daily','평균풍속_ms','numeric'),
 ('provided','weather_daily','평균습도_pct','numeric'),
 ('provided','weather_daily','일조합_hr','numeric'),
 ('provided','weather_daily','일사합_MJm2','numeric'),
 ('provided','weather_daily','일사관측시간수','integer'),
 ('provided','weather_daily','평균전운량','numeric'),
 ('provided','weather_daily','적설최대_cm','numeric'),
 ('provided','weather_daily','관측시간수','integer'),
 ('provided','weather_daily','주간평균전운량','numeric'),
 ('provided','weather_daily','주간평균기온_C','numeric'),
 ('provided','weather_daily','일사데이터유무','text'),
 ('provided','weather_daily','source_file','text'),
 ('provided','weather_daily','raw_record','jsonb'),
 ('provided','weather_daily','row_hash','text')
),
expected_pk(table_schema, table_name, pk) AS (VALUES
 ('metadata','capacity_history','load_id,row_key'),
 ('metadata','facility_crosswalk','load_id,row_key'),
 ('metadata','gen_evidence_daily','load_id,row_key'),
 ('monitoring','alert_dates','load_id,row_key'),
 ('monitoring','alerts','load_id,row_key'),
 ('pipeline','active_load','slot'),
 ('pipeline','loads','load_id'),
 ('provided','facilities','load_id,row_key'),
 ('provided','generation_daily','load_id,row_key'),
 ('provided','integrated_daily','load_id,row_key'),
 ('provided','smp_daily','load_id,row_key'),
 ('provided','smp_hourly','load_id,row_key'),
 ('provided','weather_daily','load_id,row_key')
),
actual AS (
 SELECT table_schema::text, table_name::text, column_name::text, data_type::text
 FROM information_schema.columns
 WHERE table_schema IN ('pipeline','provided','metadata','evidence','monitoring')),
actual_pk AS (
 SELECT tc.table_schema::text, tc.table_name::text, string_agg(k.column_name::text, ',' ORDER BY k.ordinal_position) AS pk
 FROM information_schema.table_constraints tc
 JOIN information_schema.key_column_usage k
   ON k.constraint_schema=tc.constraint_schema AND k.constraint_name=tc.constraint_name
  AND k.table_schema=tc.table_schema AND k.table_name=tc.table_name
 WHERE tc.constraint_type='PRIMARY KEY' AND tc.table_schema IN ('pipeline','provided','metadata','evidence','monitoring')
 GROUP BY 1,2),
t0 AS (SELECT DISTINCT table_schema, table_name FROM expected UNION SELECT DISTINCT table_schema, table_name FROM actual),
-- 2026-10-26 전 코드가 만든 evidence 근거 표는 같은 이름의 metadata 기대 구조와 대조한다.
t AS (SELECT table_schema, table_name,
        (table_schema='evidence' AND table_name IN ('facility_crosswalk','gen_evidence_daily','capacity_history')) AS old_name,
        CASE WHEN table_schema='evidence' AND table_name IN ('facility_crosswalk','gen_evidence_daily','capacity_history')
             THEN 'metadata' ELSE table_schema END AS exp_schema
      FROM t0),
legacy AS (SELECT EXISTS (SELECT 1 FROM t WHERE old_name AND EXISTS (
             SELECT 1 FROM actual a WHERE a.table_schema=t.table_schema AND a.table_name=t.table_name)) AS present,
                   EXISTS (SELECT 1 FROM actual WHERE table_schema='metadata') AS with_metadata),
cmp AS (
 SELECT t.table_schema, t.table_name, t.old_name, (SELECT present FROM legacy) AS legacy, (SELECT with_metadata FROM legacy) AS with_metadata,
  EXISTS (SELECT 1 FROM expected e WHERE e.table_schema=t.exp_schema AND e.table_name=t.table_name) AS in_v2,
  EXISTS (SELECT 1 FROM actual a WHERE a.table_schema=t.table_schema AND a.table_name=t.table_name) AS in_db,
  (SELECT string_agg(e.column_name||' '||e.data_type, ', ' ORDER BY e.column_name) FROM expected e
    WHERE e.table_schema=t.exp_schema AND e.table_name=t.table_name
      AND NOT EXISTS (SELECT 1 FROM actual a WHERE (a.table_schema,a.table_name,a.column_name,a.data_type)=(t.table_schema,e.table_name,e.column_name,e.data_type))) AS v2_only,
  (SELECT string_agg(a.column_name||' '||a.data_type, ', ' ORDER BY a.column_name) FROM actual a
    WHERE a.table_schema=t.table_schema AND a.table_name=t.table_name
      AND NOT EXISTS (SELECT 1 FROM expected e WHERE (e.table_schema,e.table_name,e.column_name,e.data_type)=(t.exp_schema,a.table_name,a.column_name,a.data_type))) AS db_only,
  (SELECT pk FROM expected_pk p WHERE p.table_schema=t.exp_schema AND p.table_name=t.table_name) AS v2_pk,
  (SELECT pk FROM actual_pk p WHERE p.table_schema=t.table_schema AND p.table_name=t.table_name) AS db_pk
 FROM t)
SELECT CASE
   WHEN old_name AND with_metadata THEN '이전 스키마 이름(evidence) — metadata와 함께 있음(충돌), 확인 대상'
   WHEN old_name AND v2_only IS NULL AND db_only IS NULL AND v2_pk IS NOT DISTINCT FROM db_pk THEN '이전 스키마 이름(evidence) — 구조 일치, 전환 대상'
   WHEN old_name THEN '이전 스키마 이름(evidence) — 구조 다름, 확인 대상'
   WHEN in_v2 AND NOT in_db AND table_schema='metadata' AND legacy THEN '없음 — evidence 전환 먼저'
   WHEN in_v2 AND NOT in_db THEN '없음 — v2 적재 시 새로 생성'
   WHEN in_v2 AND v2_only IS NULL AND db_only IS NULL AND v2_pk IS NOT DISTINCT FROM db_pk THEN 'v2 구조와 일치'
   WHEN in_v2 THEN '구조 다름 — 확인 대상'
   ELSE 'v2에 없는 테이블 — 확인 대상' END AS 판정,
 table_schema||'.'||table_name AS 테이블,
 CASE WHEN in_db THEN v2_only END AS "v2에만 있는 열(또는 자료형 다름)",
 db_only AS "DB에만 있는 열(또는 자료형 다름)",
 CASE WHEN in_db AND in_v2 AND v2_pk IS DISTINCT FROM db_pk THEN coalesce(db_pk,'없음')||' ≠ v2 '||v2_pk END AS "기본 키 차이"
FROM cmp
ORDER BY CASE WHEN old_name OR (in_v2 AND NOT in_db AND table_schema='metadata' AND legacy) THEN 0 WHEN in_v2 AND NOT in_db THEN 3 WHEN in_v2 AND v2_only IS NULL AND db_only IS NULL AND v2_pk IS NOT DISTINCT FROM db_pk THEN 4 ELSE 1 END,
         table_schema, table_name;

-- 기존 테이블에 데이터가 있는지(통계 기반 추정치. 정확한 값이 필요하면 담당자가 count(*)로 따로 확인)
SELECT schemaname||'.'||relname AS 테이블, n_live_tup AS 추정_행수, last_analyze, last_autoanalyze
FROM pg_stat_user_tables WHERE schemaname IN ('pipeline','provided','metadata','evidence','monitoring') ORDER BY 1;

-- v1·v2 관리 테이블의 적재 기록(있을 때만). 없으면 '관련 없음'으로 나옴.
SELECT 'pipeline.builds(v1)' AS 관리테이블, CASE WHEN to_regclass('pipeline.builds') IS NULL THEN '없음' ELSE '있음 — 내용 확인 필요' END AS 상태
UNION ALL
SELECT 'pipeline.loads(v2)', CASE WHEN to_regclass('pipeline.loads') IS NULL THEN '없음' ELSE '있음 — 기존 load_id 확인 필요' END;
ROLLBACK;
