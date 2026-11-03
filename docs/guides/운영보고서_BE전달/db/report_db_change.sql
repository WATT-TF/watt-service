-- 운영보고서(주간·월간) DB 변경 요청 — app 스키마. 관리자(watt)가 실행. 반복 실행 안전.
-- 기준: watt-service main 83d8758 의 infra/db/app_schema.sql. 이 블록을 app_schema.sql 의
--       app.documents 정의 뒤, 권한 블록(REVOKE·GRANT) 앞에 넣는 것을 권한다.
-- 시험: 임시 PG16 컨테이너에서 확인(db/pg16_check.sql, db/pg16_check.log).

-- 1) 문서 분류에 report 추가. DROP·ADD 를 ALTER 한 문장으로 묶어 ADD 가 실패하면 DROP 도 되돌려진다.
ALTER TABLE app.documents
  DROP CONSTRAINT IF EXISTS documents_category_check,
  ADD CONSTRAINT documents_category_check
    CHECK (category IN ('question', 'efos', 'alarm', 'smp', 'report'));

-- 2) 자동 보고서 중복 방지.
--    be 가 고유 키 항목(아래)을 정렬·고정한 JSON 으로 만들고 sha256(소문자 16진수 64자)을 source.report_key 에 넣는다.
--    키 항목: report_kind, period_start, facility_ids(정렬·중복 제거), sections(정렬), calc_file_sha256(파일명→해시),
--             alert_load_id(일반) 또는 null, replay_generation(리플레이) 또는 null,
--             versions(calc, alert_rule, body_schema).
--    null 도 JSON 안의 값이므로 NULL 비교 문제가 없다(NULLS NOT DISTINCT 불필요).
--    수동 보고서는 제약을 걸지 않는다(같은 기간을 다시 만들면 새 문서).
--    NOT VALID: 이미 있는 자동 보고서 행(키 없음)은 검사하지 않고 새 행부터 검사한다. 키 없는 옛 행은 유일 인덱스에서 NULL 이라 서로 충돌하지 않는다.
ALTER TABLE app.documents
  DROP CONSTRAINT IF EXISTS documents_auto_report_key,
  ADD CONSTRAINT documents_auto_report_key
    CHECK (NOT (is_auto AND format = 'report') OR coalesce(source ->> 'report_key', '') ~ '^[0-9a-f]{64}$') NOT VALID;
CREATE UNIQUE INDEX IF NOT EXISTS documents_auto_report_key_uq
  ON app.documents ((source ->> 'report_key'))
  WHERE is_auto AND format = 'report';

-- 3) 보고서 실행 기록. 추가만 한다(상태를 고치지 않고 행을 더한다).
--    한 번의 생성 시도 = attempt_id 하나. 시작 → (검증 완료) → 저장 완료 | 중복 건너뜀 | 실패, 출력은 따로 기록.
--    질문 이력(app.qa_history)과 채점 로그(logs/*.jsonl)에는 쓰지 않는다.
CREATE TABLE IF NOT EXISTS app.report_events (
  id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  attempt_id   uuid        NOT NULL,                      -- be 가 만든다(uuid4)
  event        text        NOT NULL CHECK (event IN ('started', 'validated', 'saved', 'skipped_duplicate', 'exported', 'failed')),
  trigger      text        NOT NULL CHECK (trigger IN ('manual', 'backfill', 'export')),
  report_kind  text        CHECK (report_kind IN ('weekly', 'monthly')),
  period_start date,
  report_key   text        CHECK (report_key IS NULL OR report_key ~ '^[0-9a-f]{64}$'),
  document_id  bigint      REFERENCES app.documents (id),  -- 저장 전 실패면 NULL
  user_id      bigint      REFERENCES app.users (id),      -- 자동(backfill)이면 NULL
  stage        text,                                       -- failed 일 때 단계: input_check | row_check_04 | aggregate_check | save | export_html | export_pdf
  error_code   text,
  message      text,
  detail       jsonb,                                      -- 검사 결과: 대조 행 수·불일치 행 수·최대 차이·불일치 설비·날짜, 출력 형식 등
  occurred_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT report_events_failed_has_stage CHECK (event <> 'failed' OR (stage IS NOT NULL AND error_code IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS report_events_attempt_idx  ON app.report_events (attempt_id);
CREATE INDEX IF NOT EXISTS report_events_document_idx ON app.report_events (document_id);
CREATE INDEX IF NOT EXISTS report_events_time_idx     ON app.report_events (occurred_at DESC);

-- 4) 권한. app_schema.sql 의 기존 권한 블록에 아래를 더한다(REVOKE 목록에 report_events 추가).
REVOKE ALL ON app.report_events FROM watt_app, watt_readonly;
GRANT SELECT, INSERT ON app.report_events TO watt_app;
GRANT SELECT ON app.report_events TO watt_readonly;

COMMENT ON TABLE app.report_events IS '운영보고서 생성·출력 실행 기록(P3-B02). 추가만. 질문 이력과 분리';
