-- 스키마 이름 전환 점검(공통). run.sql이 부른다. 데이터·구조를 바꾸지 않고 읽기 전용 트랜잭션에서도 동작한다.
-- 입력 psql 변수: src(옮길 스키마 이름), dst(새 이름)
-- 결과 psql 변수(\gset rn_): rn_state, rn_ready, rn_done, rn_block, rn_review, rn_action, rn_report
--
-- 상태(rn_state)
--   READY            src만 있고 지원 구조, 차단 항목 없음 → 적용 가능
--   BLOCKED          src만 있지만 차단 항목 있음 → 변경하지 않음
--   DONE             dst만 있고 지원 구조 → 이미 전환됨(또는 처음부터 dst로 설치), 변경할 것 없음
--   DST_UNSUPPORTED  dst만 있지만 지원 구조가 아님 → 변경하지 않음
--   CONFLICT         src·dst 둘 다 있음 → 변경하지 않음(자동 병합·삭제 없음)
--   EMPTY            둘 다 없고 적재 기록도 없음 → 전환 대상 없음(신규 설치는 etl.py load.sql)
--   MISSING          둘 다 없는데 pipeline.loads에 적재 기록이 있음 → 변경하지 않음
--
-- 지원 구조: etl.py·mapping.json이 만드는 근거 3개 테이블(열 이름·순서·자료형·NOT NULL, 기본 키, pipeline.loads 외래 키,
-- 조회 인덱스 이름 <스키마>_<테이블>_lookup)만 있고, 적재별 행 수가 pipeline.loads.manifest와 같은 상태.
-- 판정에는 pg_catalog를 쓴다(information_schema는 권한 있는 객체만 보여 계정에 따라 결과가 달라짐).
SELECT
  coalesce(state, 'ERROR') AS state,
  state = 'READY' AS ready,
  state = 'DONE' AS done,
  nblock AS block,
  nreview AS review,
  CASE state
    WHEN 'READY' THEN format('적용 가능: 같은 계정으로 %s → %s 적용 파일을 실행한다', src, dst)
    WHEN 'BLOCKED' THEN '변경하지 않음: [BLOCK] 항목을 해결하거나 처리 방법을 정한 뒤 다시 점검한다'
    WHEN 'DONE' THEN format('변경할 것 없음: 이미 %s만 있고 지원 구조다', dst)
    WHEN 'DST_UNSUPPORTED' THEN format('변경하지 않음: %s 스키마가 지원 구조가 아니다(다른 용도의 같은 이름일 수 있음). 담당자가 확인한다', dst)
    WHEN 'CONFLICT' THEN format('변경하지 않음: %s·%s 두 스키마가 모두 있다. 자동 병합·삭제하지 않는다. 위 진단으로 담당자가 처리 방법을 정한다', src, dst)
    WHEN 'EMPTY' THEN format('전환 대상 없음: %s·%s 스키마와 적재 기록이 없다. 신규 설치는 etl.py가 만든 load.sql로 바로 적재한다', src, dst)
    WHEN 'MISSING' THEN format('변경하지 않음: pipeline.loads에 적재 기록이 있는데 %s·%s 스키마가 모두 없다. 담당자가 확인한다', src, dst)
    ELSE '판정 실패' END AS action,
  coalesce(report, '(점검 항목 없음)') AS report
FROM (
WITH
p AS (SELECT :'src'::text AS src, :'dst'::text AS dst),
nm(role, nspname) AS (SELECT 'src', src FROM p UNION ALL SELECT 'dst', dst FROM p),
sch AS (
  SELECT nm.role, nm.nspname, n.oid, n.nspowner, n.nspacl
  FROM nm JOIN pg_namespace n ON n.nspname = nm.nspname),
tb(tbl, src_file, lookup_cols) AS (VALUES
  ('facility_crosswalk', 'facility_crosswalk.csv', ARRAY['load_id', '설비ID']),
  ('gen_evidence_daily', 'gen_evidence_daily.jsonl', ARRAY['load_id', 'facility_id', 'date']),
  ('capacity_history', 'capacity_history.csv', ARRAY['load_id', '설비ID'])),
-- mapping.json에서 만든 기대 열(data/db/test_migration_sql.py가 mapping.json과 같은지 확인)
ec(tbl, pos, col, typ, nn) AS (VALUES
 ('facility_crosswalk',1,'load_id','text',true),
 ('facility_crosswalk',2,'row_key','text',true),
 ('facility_crosswalk',3,'설비ID','text',false),
 ('facility_crosswalk',4,'표시명','text',false),
 ('facility_crosswalk',5,'발전설비명_원본(00·01·원본API)','text',false),
 ('facility_crosswalk',6,'사업현황_사업명(00)','text',false),
 ('facility_crosswalk',7,'원본API_20231231_설비명','text',false),
 ('facility_crosswalk',8,'원본API_20231231_대응근거','text',false),
 ('facility_crosswalk',9,'일별실적API_코드(발전소:호기)','text',false),
 ('facility_crosswalk',10,'일별실적API_발전소명','text',false),
 ('facility_crosswalk',11,'일별실적API_대응근거','text',false),
 ('facility_crosswalk',12,'발전실적조회_발전소','text',false),
 ('facility_crosswalk',13,'사업현황API_사업명','text',false),
 ('facility_crosswalk',14,'설비현황API_설비명','text',false),
 ('facility_crosswalk',15,'실시간API_본부:설비명','text',false),
 ('facility_crosswalk',16,'비고','text',false),
 ('facility_crosswalk',17,'source_file','text',true),
 ('facility_crosswalk',18,'raw_record','jsonb',true),
 ('facility_crosswalk',19,'row_hash','text',true),
 ('gen_evidence_daily',1,'load_id','text',true),
 ('gen_evidence_daily',2,'row_key','text',true),
 ('gen_evidence_daily',3,'facility_id','text',false),
 ('gen_evidence_daily',4,'date','date',false),
 ('gen_evidence_daily',5,'provided_status','text',false),
 ('gen_evidence_daily',6,'provided_generation_kwh','numeric',false),
 ('gen_evidence_daily',7,'provided_raw_generation','numeric',false),
 ('gen_evidence_daily',8,'provided_capacity_kw','numeric',false),
 ('gen_evidence_daily',9,'solar_api_status','text',false),
 ('gen_evidence_daily',10,'evidence_build_id','text',false),
 ('gen_evidence_daily',11,'source_file','text',true),
 ('gen_evidence_daily',12,'raw_record','json',true),
 ('gen_evidence_daily',13,'row_hash','text',true),
 ('capacity_history',1,'load_id','text',true),
 ('capacity_history',2,'row_key','text',true),
 ('capacity_history',3,'설비ID','text',false),
 ('capacity_history',4,'출처','text',false),
 ('capacity_history',5,'버전','text',false),
 ('capacity_history',6,'설비용량_kW','numeric',false),
 ('capacity_history',7,'적용_시작','date',false),
 ('capacity_history',8,'적용_종료','date',false),
 ('capacity_history',9,'일수','integer',false),
 ('capacity_history',10,'원래_단위','text',false),
 ('capacity_history',11,'용도','text',false),
 ('capacity_history',12,'source_file','text',true),
 ('capacity_history',13,'raw_record','jsonb',true),
 ('capacity_history',14,'row_hash','text',true)),
rel AS (
  SELECT s.role, s.nspname, c.oid, c.relname::text AS relname, c.relkind, c.relowner, c.relrowsecurity, c.relacl
  FROM sch s JOIN pg_class c ON c.relnamespace = s.oid),
t AS (
  SELECT r.role, r.nspname, r.oid, r.relowner, r.relrowsecurity, r.relacl, tb.tbl, tb.src_file, tb.lookup_cols
  FROM rel r JOIN tb ON tb.tbl = r.relname AND r.relkind = 'r'),
exp_rel AS (
  SELECT s.role, x.relname, x.relkind
  FROM sch s CROSS JOIN tb CROSS JOIN LATERAL (VALUES
    (tb.tbl, 'r'::"char"), (tb.tbl || '_pkey', 'i'::"char"), (s.nspname || '_' || tb.tbl || '_lookup', 'i'::"char")) x(relname, relkind)),
ac AS (
  SELECT t.role, t.tbl, row_number() OVER (PARTITION BY t.oid ORDER BY a.attnum) AS pos, a.attname::text AS col,
         format_type(a.atttypid, a.atttypmod) AS typ, a.attnotnull AS nn,
         (a.atthasdef OR a.attidentity <> '' OR a.attgenerated <> '') AS extra
  FROM t JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped),
has_load_id AS (
  SELECT role, tbl FROM ac WHERE col = 'load_id' AND typ = 'text'),
con AS (
  SELECT t.role, t.tbl, c.conname::text AS conname, pg_get_constraintdef(c.oid) AS def
  FROM t JOIN pg_constraint c ON c.conrelid = t.oid WHERE c.contype <> 'n'),
econ AS (
  SELECT t.role, t.tbl, x.conname, x.def FROM t CROSS JOIN LATERAL (VALUES
    (t.tbl || '_pkey', 'PRIMARY KEY (load_id, row_key)'),
    (t.tbl || '_load_id_fkey', 'FOREIGN KEY (load_id) REFERENCES pipeline.loads(load_id)')) x(conname, def)),
idx AS (
  SELECT t.role, t.tbl, i.relname::text AS idxname, pg_get_indexdef(x.indexrelid) AS def
  FROM t JOIN pg_index x ON x.indrelid = t.oid JOIN pg_class i ON i.oid = x.indexrelid),
eidx AS (
  SELECT t.role, t.tbl, v.idxname, v.def FROM t CROSS JOIN LATERAL (VALUES
    (t.tbl || '_pkey',
     format('CREATE UNIQUE INDEX %I ON %I.%I USING btree (load_id, row_key)', t.tbl || '_pkey', t.nspname, t.tbl)),
    (t.nspname || '_' || t.tbl || '_lookup',
     format('CREATE INDEX %I ON %I.%I USING btree (%s)', t.nspname || '_' || t.tbl || '_lookup', t.nspname, t.tbl,
            (SELECT string_agg(format('%I', c), ', ' ORDER BY o) FROM unnest(t.lookup_cols) WITH ORDINALITY u(c, o))))
  ) v(idxname, def)),
-- 스키마 안의 표·인덱스가 아닌 객체(이 패키지는 만들지 않음)
other_obj AS (
  SELECT s.role, 'function' AS kind, p.oid::regprocedure::text AS name FROM sch s JOIN pg_proc p ON p.pronamespace = s.oid
  UNION ALL
  SELECT s.role, 'type', format_type(ty.oid, NULL) FROM sch s JOIN pg_type ty ON ty.typnamespace = s.oid
   WHERE NOT (ty.typrelid <> 0 AND ty.typrelid IN (SELECT oid FROM rel))
     AND NOT EXISTS (SELECT 1 FROM pg_type el WHERE el.oid = ty.typelem AND el.typarray = ty.oid
                      AND el.typrelid <> 0 AND el.typrelid IN (SELECT oid FROM rel))
  UNION ALL SELECT s.role, 'collation', o.collname::text FROM sch s JOIN pg_collation o ON o.collnamespace = s.oid
  UNION ALL SELECT s.role, 'conversion', o.conname::text FROM sch s JOIN pg_conversion o ON o.connamespace = s.oid
  UNION ALL SELECT s.role, 'operator', o.oid::regoperator::text FROM sch s JOIN pg_operator o ON o.oprnamespace = s.oid
  UNION ALL SELECT s.role, 'operator class', o.opcname::text FROM sch s JOIN pg_opclass o ON o.opcnamespace = s.oid
  UNION ALL SELECT s.role, 'operator family', o.opfname::text FROM sch s JOIN pg_opfamily o ON o.opfnamespace = s.oid
  UNION ALL SELECT s.role, 'text search config', o.cfgname::text FROM sch s JOIN pg_ts_config o ON o.cfgnamespace = s.oid
  UNION ALL SELECT s.role, 'text search dictionary', o.dictname::text FROM sch s JOIN pg_ts_dict o ON o.dictnamespace = s.oid
  UNION ALL SELECT s.role, 'text search parser', o.prsname::text FROM sch s JOIN pg_ts_parser o ON o.prsnamespace = s.oid
  UNION ALL SELECT s.role, 'text search template', o.tmplname::text FROM sch s JOIN pg_ts_template o ON o.tmplnamespace = s.oid
  UNION ALL SELECT s.role, 'statistics', o.stxname::text FROM sch s JOIN pg_statistic_ext o ON o.stxnamespace = s.oid
  UNION ALL SELECT s.role, 'extension', o.extname::text FROM sch s JOIN pg_extension o ON o.extnamespace = s.oid
  UNION ALL SELECT t.role, 'trigger', format('%s ON %s', g.tgname, t.tbl) FROM t JOIN pg_trigger g ON g.tgrelid = t.oid AND NOT g.tgisinternal
  UNION ALL SELECT t.role, 'rule', format('%s ON %s', w.rulename, t.tbl) FROM t JOIN pg_rewrite w ON w.ev_class = t.oid
  UNION ALL SELECT t.role, 'policy', format('%s ON %s', o.polname, t.tbl) FROM t JOIN pg_policy o ON o.polrelid = t.oid
  UNION ALL SELECT t.role, 'row level security', t.tbl FROM t WHERE t.relrowsecurity
  UNION ALL SELECT t.role, 'inheritance', format('%s ↔ %s', h.inhrelid::regclass, h.inhparent::regclass)
    FROM t JOIN pg_inherits h ON t.oid IN (h.inhrelid, h.inhparent)
  UNION ALL SELECT t.role, 'publication', format('%s: %s', b.pubname, t.tbl)
    FROM t JOIN pg_publication_rel pr ON pr.prrelid = t.oid JOIN pg_publication b ON b.oid = pr.prpubid
  UNION ALL
  SELECT s.role, 'publication(schema)', (xpath('/row/pubname/text()', r))[1]::text
    FROM sch s CROSS JOIN LATERAL unnest(xpath('/table/row', query_to_xml(
      CASE WHEN to_regclass('pg_catalog.pg_publication_namespace') IS NOT NULL
           THEN format('SELECT b.pubname FROM pg_catalog.pg_publication_namespace pn JOIN pg_catalog.pg_publication b ON b.oid = pn.pnpubid WHERE pn.pnnspid = %s', s.oid)
           ELSE 'SELECT NULL::text AS pubname WHERE false' END, false, false, ''))) AS r),
-- 스키마 밖 객체가 이 스키마의 표·형식에 걸린 의존(뷰, 다른 표의 외래 키, SQL 본문 함수, 열 형식 등)
dep AS (
  SELECT s.role, pg_describe_object(d.classid, d.objid, d.objsubid) AS dependent,
         pg_describe_object(d.refclassid, d.refobjid, d.refobjsubid) AS referenced,
         CASE d.classid
           WHEN 'pg_class'::regclass THEN d.objid
           WHEN 'pg_rewrite'::regclass THEN (SELECT ev_class FROM pg_rewrite WHERE oid = d.objid)
           WHEN 'pg_trigger'::regclass THEN (SELECT tgrelid FROM pg_trigger WHERE oid = d.objid)
           WHEN 'pg_constraint'::regclass THEN (SELECT conrelid FROM pg_constraint WHERE oid = d.objid)
           WHEN 'pg_attrdef'::regclass THEN (SELECT adrelid FROM pg_attrdef WHERE oid = d.objid)
           WHEN 'pg_policy'::regclass THEN (SELECT polrelid FROM pg_policy WHERE oid = d.objid)
         END AS owner_rel,
         CASE d.classid WHEN 'pg_type'::regclass THEN (SELECT typnamespace FROM pg_type WHERE oid = d.objid) END AS owner_nsp
  FROM sch s JOIN pg_depend d ON d.deptype = 'n'
   AND ((d.refclassid = 'pg_class'::regclass AND d.refobjid IN (SELECT oid FROM rel WHERE rel.role = s.role))
     OR (d.refclassid = 'pg_type'::regclass AND d.refobjid IN (SELECT oid FROM pg_type WHERE typnamespace = s.oid)))),
dep_out AS (
  SELECT d.role, d.dependent, d.referenced FROM dep d
  WHERE NOT coalesce(d.owner_rel IN (SELECT oid FROM rel WHERE rel.role = d.role), false)
    AND NOT coalesce(d.owner_nsp IN (SELECT oid FROM sch WHERE sch.role = d.role), false)),
-- 적재 기록(pipeline.loads). 표가 없거나 권한이 없으면 읽지 않는다.
loads_ok AS (
  SELECT coalesce(has_table_privilege(to_regclass('pipeline.loads'), 'SELECT'), false)
     AND (SELECT count(*) FROM pg_attribute a WHERE a.attrelid = to_regclass('pipeline.loads') AND NOT a.attisdropped
            AND (a.attname, format_type(a.atttypid, a.atttypmod)) IN (('load_id', 'text'), ('status', 'text'), ('manifest', 'jsonb'))) = 3
     AS ok),
man AS (
  SELECT (xpath('/row/load_id/text()', r))[1]::text AS load_id, (xpath('/row/status/text()', r))[1]::text AS status,
         (xpath('/row/file/text()', r))[1]::text AS file, (xpath('/row/n/text()', r))[1]::text::bigint AS n
  FROM loads_ok CROSS JOIN LATERAL unnest(xpath('/table/row', query_to_xml(
    CASE WHEN loads_ok.ok THEN
      'SELECT l.load_id, l.status, e->>''file'' AS file, (e->>''rows'')::bigint AS n FROM pipeline.loads l '
      'LEFT JOIN LATERAL jsonb_array_elements(l.manifest) e ON e->>''file'' IN '
      '(''facility_crosswalk.csv'', ''gen_evidence_daily.jsonl'', ''capacity_history.csv'')'
    ELSE 'SELECT NULL::text AS load_id WHERE false' END, false, false, ''))) AS r),
loads AS (SELECT DISTINCT load_id, status FROM man),
active AS (
  SELECT (xpath('/row/load_id/text()', r))[1]::text AS load_id
  FROM unnest(xpath('/table/row', query_to_xml(
    CASE WHEN coalesce(has_table_privilege(to_regclass('pipeline.active_load'), 'SELECT'), false)
         THEN 'SELECT load_id FROM pipeline.active_load WHERE slot = ''service''' ELSE 'SELECT NULL::text AS load_id WHERE false' END,
    false, false, ''))) AS r),
cnt AS (
  SELECT t.role, t.tbl, (xpath('/row/load_id/text()', r))[1]::text AS load_id, (xpath('/row/n/text()', r))[1]::text::bigint AS n
  FROM t CROSS JOIN LATERAL unnest(xpath('/table/row', query_to_xml(
    CASE WHEN has_table_privilege(t.oid, 'SELECT') AND EXISTS (SELECT 1 FROM has_load_id h WHERE h.role = t.role AND h.tbl = t.tbl)
         THEN format('SELECT load_id, count(*) AS n FROM %I.%I GROUP BY load_id', t.nspname, t.tbl)
         ELSE 'SELECT NULL::text AS load_id WHERE false' END, false, false, ''))) AS r),
cmp_rows AS (
  SELECT t.role, t.tbl, l.load_id, coalesce(c.n, 0) AS n_db,
         (SELECT m.n FROM man m WHERE m.load_id = l.load_id AND m.file = t.src_file) AS n_manifest
  FROM t CROSS JOIN (SELECT load_id FROM loads UNION SELECT load_id FROM cnt) l
  LEFT JOIN cnt c ON c.role = t.role AND c.tbl = t.tbl AND c.load_id = l.load_id
  WHERE has_table_privilege(t.oid, 'SELECT') AND EXISTS (SELECT 1 FROM has_load_id h WHERE h.role = t.role AND h.tbl = t.tbl)),
me AS (SELECT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS su),
-- 문자열로 남은 옛 이름(src) 참조: 함수 본문·함수 설정·역할/DB 설정. src가 있을 때만 본다.
fn AS (
  SELECT p.oid::regprocedure::text AS fname, p.prosrc, array_to_string(p.proconfig, ', ') AS cfg
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language lg ON lg.oid = p.prolang
  WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_(toast|temp)'
    AND lg.lanname NOT IN ('c', 'internal')),
f(severity, scope, code, detail) AS (
  -- 상태와 스키마 개요
  SELECT 'NOTE', s.nspname, 'schema',
         format('있음, 소유자 %s, 근거 표 %s/3', pg_get_userbyid(s.nspowner), (SELECT count(*) FROM t WHERE t.role = s.role))
  FROM sch s
  UNION ALL
  SELECT 'NOTE', nm.nspname, 'schema', '없음' FROM nm WHERE NOT EXISTS (SELECT 1 FROM sch WHERE sch.role = nm.role)
  UNION ALL
  SELECT 'NOTE', s.nspname, 'rows', format('%s: 적재 %s건, 행 %s%s',
         t.tbl, (SELECT count(*) FROM cnt c WHERE c.role = t.role AND c.tbl = t.tbl),
         coalesce((SELECT sum(n) FROM cnt c WHERE c.role = t.role AND c.tbl = t.tbl), 0),
         coalesce(' (' || (SELECT string_agg(format('%s %s행', left(c.load_id, 8), c.n), ', ' ORDER BY c.load_id)
                           FROM cnt c WHERE c.role = t.role AND c.tbl = t.tbl) || ')', ''))
  FROM sch s JOIN t ON t.role = s.role
  UNION ALL
  SELECT 'NOTE', 'global', 'same_load_in_both', format('%s: 적재 %s의 행이 두 스키마에 모두 있음(src %s행, dst %s행)',
         a.tbl, left(a.load_id, 8), a.n, b.n)
  FROM cnt a JOIN cnt b ON a.role = 'src' AND b.role = 'dst' AND a.tbl = b.tbl AND a.load_id = b.load_id
  UNION ALL
  SELECT 'NOTE', 'global', 'loads',
         format('pipeline.loads %s건%s', (SELECT count(*) FROM loads),
                coalesce(': ' || (SELECT string_agg(format('%s(%s)', left(load_id, 8), status), ', ' ORDER BY load_id) FROM loads), ''))
  FROM loads_ok WHERE ok
  UNION ALL
  SELECT 'NOTE', 'global', 'active_load', format('service → %s', left(load_id, 8)) FROM active
  -- 권한은 스키마·표 OID에 붙어 있어 이름 변경 뒤에도 그대로 따라간다(참고 출력)
  UNION ALL
  SELECT 'NOTE', s.nspname, 'acl', format('스키마 권한 %s', s.nspacl::text) FROM sch s WHERE s.nspacl IS NOT NULL
  UNION ALL
  SELECT 'NOTE', s.nspname, 'acl', format('기본 권한(%s) %s', pg_get_userbyid(d.defaclrole), d.defaclacl::text)
  FROM sch s JOIN pg_default_acl d ON d.defaclnamespace = s.oid
  UNION ALL
  SELECT 'NOTE', t.nspname, 'acl', format('%s 권한 %s', t.tbl, t.relacl::text) FROM t WHERE t.relacl IS NOT NULL
  -- 전역 차단 항목
  UNION ALL
  SELECT 'BLOCK', 'global', 'v1_structure', format('%s 있음 — v1 구조는 이번 이름 변경과 섞어 변환하지 않음(check_existing_schema.sql로 별도 판단)', x)
  FROM unnest(ARRAY['pipeline.builds', 'pipeline.active_build']) x WHERE to_regclass(x) IS NOT NULL
  UNION ALL
  SELECT 'BLOCK', 'global', 'pipeline_loads', 'pipeline.loads가 없거나, 지원 구조가 아니거나, SELECT 권한이 없음'
  FROM loads_ok WHERE NOT ok AND EXISTS (SELECT 1 FROM sch)
  UNION ALL
  SELECT 'BLOCK', 'global', 'load_status', format('%s 상태 %s(VALIDATED만 지원)', load_id, status)
  FROM loads WHERE status IS DISTINCT FROM 'VALIDATED'
  -- 스키마별 구조 차단 항목
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'missing_table', tb.tbl
  FROM sch s CROSS JOIN tb WHERE NOT EXISTS (SELECT 1 FROM t WHERE t.role = s.role AND t.tbl = tb.tbl)
  UNION ALL
  SELECT 'BLOCK', r.nspname, 'unexpected_relation', format('%s(relkind %s)', r.relname, r.relkind)
  FROM rel r WHERE NOT EXISTS (SELECT 1 FROM exp_rel e WHERE e.role = r.role AND e.relname = r.relname AND e.relkind = r.relkind)
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'unexpected_object', format('%s %s', o.kind, o.name)
  FROM other_obj o JOIN sch s ON s.role = o.role
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'column_mismatch', format('%s: 기대에만 [%s] / DB에만 [%s]', t.tbl,
    coalesce((SELECT string_agg(format('%s:%s %s%s', e.pos, e.col, e.typ, CASE WHEN e.nn THEN ' NOT NULL' ELSE '' END), ', ' ORDER BY e.pos)
              FROM ec e WHERE e.tbl = t.tbl AND NOT EXISTS (SELECT 1 FROM ac a WHERE a.role = t.role AND a.tbl = t.tbl
                AND (a.pos, a.col, a.typ, a.nn, a.extra) = (e.pos, e.col, e.typ, e.nn, false))), ''),
    coalesce((SELECT string_agg(format('%s:%s %s%s%s', a.pos, a.col, a.typ, CASE WHEN a.nn THEN ' NOT NULL' ELSE '' END,
                                       CASE WHEN a.extra THEN ' DEFAULT/IDENTITY/GENERATED' ELSE '' END), ', ' ORDER BY a.pos)
              FROM ac a WHERE a.role = t.role AND a.tbl = t.tbl AND NOT EXISTS (SELECT 1 FROM ec e WHERE e.tbl = a.tbl
                AND (e.pos, e.col, e.typ, e.nn, false) = (a.pos, a.col, a.typ, a.nn, a.extra))), ''))
  FROM t WHERE EXISTS (
    SELECT 1 FROM ec e WHERE e.tbl = t.tbl AND NOT EXISTS (SELECT 1 FROM ac a WHERE a.role = t.role AND a.tbl = t.tbl
      AND (a.pos, a.col, a.typ, a.nn, a.extra) = (e.pos, e.col, e.typ, e.nn, false))
    UNION ALL
    SELECT 1 FROM ac a WHERE a.role = t.role AND a.tbl = t.tbl AND NOT EXISTS (SELECT 1 FROM ec e WHERE e.tbl = a.tbl
      AND (e.pos, e.col, e.typ, e.nn, false) = (a.pos, a.col, a.typ, a.nn, a.extra)))
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'constraint_mismatch', format('%s: 기대 %s — %s', t.tbl, e.conname, e.def)
  FROM t JOIN econ e ON e.role = t.role AND e.tbl = t.tbl
  WHERE NOT EXISTS (SELECT 1 FROM con c WHERE c.role = e.role AND c.tbl = e.tbl AND c.conname = e.conname AND c.def = e.def)
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'constraint_mismatch', format('%s: 예상하지 않은 제약 %s — %s', t.tbl, c.conname, c.def)
  FROM t JOIN con c ON c.role = t.role AND c.tbl = t.tbl
  WHERE NOT EXISTS (SELECT 1 FROM econ e WHERE e.role = c.role AND e.tbl = c.tbl AND e.conname = c.conname AND e.def = c.def)
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'index_mismatch', format('%s: 기대 %s', t.tbl, e.def)
  FROM t JOIN eidx e ON e.role = t.role AND e.tbl = t.tbl
  WHERE NOT EXISTS (SELECT 1 FROM idx i WHERE i.role = e.role AND i.tbl = e.tbl AND i.idxname = e.idxname AND i.def = e.def)
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'index_mismatch', format('%s: 예상하지 않은 인덱스 %s', t.tbl, i.def)
  FROM t JOIN idx i ON i.role = t.role AND i.tbl = t.tbl
  WHERE NOT EXISTS (SELECT 1 FROM eidx e WHERE e.role = i.role AND e.tbl = i.tbl AND e.idxname = i.idxname AND e.def = i.def)
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'external_dependency', format('%s → %s', d.dependent, d.referenced)
  FROM dep_out d JOIN sch s ON s.role = d.role
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'no_select_privilege', format('%s: 현재 계정(%s)에 SELECT 권한이 없어 행 수를 대조할 수 없음', t.tbl, current_user)
  FROM t WHERE NOT has_table_privilege(t.oid, 'SELECT')
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'row_count_mismatch',
         format('%s: 적재 %s DB %s행 ≠ manifest %s', c.tbl, left(c.load_id, 8), c.n_db, coalesce(c.n_manifest::text, '없음'))
  FROM cmp_rows c JOIN sch s ON s.role = c.role WHERE c.n_db IS DISTINCT FROM c.n_manifest
  -- 적용(이름 변경) 권한: src가 있을 때만
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'privilege', format('현재 계정(%s)이 스키마 소유자(%s)가 아님', current_user, pg_get_userbyid(s.nspowner))
  FROM sch s, me WHERE s.role = 'src' AND NOT me.su AND NOT pg_has_role(current_user, s.nspowner, 'USAGE')
  UNION ALL
  SELECT 'BLOCK', t.nspname, 'privilege', format('현재 계정(%s)이 %s 소유자(%s)가 아님(인덱스 이름 변경 불가)', current_user, t.tbl, pg_get_userbyid(t.relowner))
  FROM t, me WHERE t.role = 'src' AND NOT me.su AND NOT pg_has_role(current_user, t.relowner, 'USAGE')
  UNION ALL
  SELECT 'BLOCK', s.nspname, 'privilege', format('현재 계정(%s)에 데이터베이스 %s의 CREATE 권한이 없음(스키마 이름 변경에 필요)', current_user, current_database())
  FROM sch s WHERE s.role = 'src' AND NOT has_database_privilege(current_database(), 'CREATE')
  -- 문자열 참조: src가 있을 때만
  UNION ALL
  SELECT 'BLOCK', 'global', 'routine_reference', format('%s 본문에 %s. 형태의 참조', fn.fname, p.src)
  FROM fn, p WHERE EXISTS (SELECT 1 FROM sch WHERE role = 'src')
    AND fn.prosrc ~* ('(^|[^[:alnum:]_$])"?' || p.src || '"?[[:space:]]*\.')
  UNION ALL
  SELECT 'REVIEW', 'global', 'routine_mention', format('%s 본문에 단어 %s(동적 SQL일 수 있음, 확인 필요)', fn.fname, p.src)
  FROM fn, p WHERE EXISTS (SELECT 1 FROM sch WHERE role = 'src')
    AND fn.prosrc ~* ('\m' || p.src || '\M') AND fn.prosrc !~* ('(^|[^[:alnum:]_$])"?' || p.src || '"?[[:space:]]*\.')
  UNION ALL
  SELECT 'BLOCK', 'global', 'routine_setting', format('%s 설정 %s', fn.fname, fn.cfg)
  FROM fn, p WHERE EXISTS (SELECT 1 FROM sch WHERE role = 'src') AND fn.cfg ~* ('\m' || p.src || '\M')
  UNION ALL
  SELECT 'BLOCK', 'global', 'role_db_setting',
         format('역할 %s / DB %s 설정 %s', coalesce(r.rolname, '(전체)'), coalesce(db.datname, '(전체)'), array_to_string(st.setconfig, ', '))
  FROM pg_db_role_setting st LEFT JOIN pg_roles r ON r.oid = st.setrole LEFT JOIN pg_database db ON db.oid = st.setdatabase, p
  WHERE EXISTS (SELECT 1 FROM sch WHERE role = 'src')
    AND st.setdatabase IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
    AND array_to_string(st.setconfig, ', ') ~* ('\m' || p.src || '\M')
  UNION ALL
  SELECT 'NOTE', 'global', 'search_path', format('이 세션의 기본 search_path(%s)에 %s가 있음', reset_val, p.src)
  FROM pg_settings, p WHERE name = 'search_path' AND reset_val ~* ('\m' || p.src || '\M')
),
summary AS (
  SELECT
    EXISTS (SELECT 1 FROM sch WHERE role = 'src') AS e,
    EXISTS (SELECT 1 FROM sch WHERE role = 'dst') AS m,
    (SELECT count(*) FROM f, p WHERE severity = 'BLOCK' AND scope IN (p.src, 'global')) AS src_block,
    (SELECT count(*) FROM f, p WHERE severity = 'BLOCK' AND scope IN (p.dst, 'global')) AS dst_block,
    (SELECT count(*) FROM f WHERE severity = 'BLOCK') AS nblock,
    (SELECT count(*) FROM f WHERE severity = 'REVIEW') AS nreview,
    (SELECT count(*) FROM loads) AS nloads)
SELECT
  CASE
    WHEN e AND m THEN 'CONFLICT'
    WHEN NOT e AND NOT m THEN CASE WHEN nloads > 0 THEN 'MISSING' ELSE 'EMPTY' END
    WHEN e THEN CASE WHEN src_block = 0 THEN 'READY' ELSE 'BLOCKED' END
    ELSE CASE WHEN dst_block = 0 THEN 'DONE' ELSE 'DST_UNSUPPORTED' END
  END AS state,
  nblock, nreview, (SELECT src FROM p) AS src, (SELECT dst FROM p) AS dst,
  (SELECT string_agg(format('[%s] %s | %s | %s', severity, scope, code, detail), E'\n'
                     ORDER BY CASE severity WHEN 'BLOCK' THEN 1 WHEN 'REVIEW' THEN 2 ELSE 3 END, scope, code, detail)
   FROM f) AS report
FROM summary
) x
\gset rn_
