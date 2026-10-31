-- make db-app-schema: 확장 경로 사용자·질의 이력·문서(스크랩·보고서) 표. 관리자(watt)가 실행한다. 반복 실행 안전.
-- 주인 watt. app 표 권한은 이 파일이 표마다 정한다(db_init.sql 은 app 표 권한·기본 권한을 주지 않는다):
-- 이력은 추가·조회만, 문서는 추가·조회와 삭제 표시(deleted_at)만, 사용자 목록은 조회만(관리는 관리자 make user-add·user-disable),
-- 읽기 계정에 비밀번호 해시 숨김.
-- 끝에 app_privilege_check.sql 로 확인한다(make smoke 도 같은 확인을 한다).
-- 로그인은 api 가 password_hash 로 확인하고 서명된 세션 쿠키를 준다(be/src/watt_be/auth.py·passwords.py).
-- 잠정안(P3-B01, 2026-10-30): 필드는 X06 로그 필드가 정해지면 맞춘다.
-- 표 생성은 이 SQL 파일로 한다(2026-10-31, 동결 전). 필드를 바꿀 때는 ALTER TABLE … ADD COLUMN IF NOT EXISTS 를
-- 덧붙여 반복 실행 안전을 지킨다. Alembic 전환은 시연(11/05) 뒤 검토한다.

-- 사용자. 지우지 않고 active=false로 막는다(이력 user_id 연결 유지).
-- 비밀번호 원문은 저장하지 않는다. password_hash 는 scrypt(be/src/watt_be/passwords.py) 결과다.
-- session_version 은 비밀번호를 바꾸거나 막을 때 1씩 올려 이미 발급한 세션 쿠키를 무효로 만든다.
CREATE TABLE IF NOT EXISTS app.users (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  login_id        text        NOT NULL UNIQUE,
  name            text        NOT NULL,
  team            text,
  password_hash   text        NOT NULL,
  session_version integer     NOT NULL DEFAULT 1,
  active          boolean     NOT NULL DEFAULT true,
  created_at      timestamptz NOT NULL DEFAULT now()
);

-- 한 행 = /api/ask 한 번. 답을 만들지 못한 경우도 error_code와 함께 남긴다(추적성, be/CLAUDE.md).
-- 누가 물었는지는 user_id와 그 시점 이름·소속(스냅샷)으로 남긴다.
CREATE TABLE IF NOT EXISTS app.qa_history (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  query_id       text        NOT NULL,
  question       text        NOT NULL,
  user_id        bigint      NOT NULL REFERENCES app.users (id),
  user_login     text        NOT NULL,
  user_name      text        NOT NULL,
  user_team      text,
  auth_method    text        NOT NULL CHECK (auth_method IN ('session', 'dev')),  -- dev 는 로그인 없이 기록됨
  status         text,                     -- 06 status(answered·partial·refused). 실패면 NULL
  error_code     text,                     -- AgentFailure 코드(not_implemented·schema_invalid·other_error)
  error_message  text,
  answer         jsonb,                    -- 06 답 전체. 실패면 NULL
  answer_schema  text        NOT NULL,     -- watt_contracts.SCHEMA_VERSION
  model          text,                     -- 답의 meta.model(실제로 쓴 모델, 규칙 기반이면 none)
  prompt_version text,                     -- 답의 meta.prompt_version
  ext_llm_model  text,                     -- api에 설정된 확장 모델(EXT_LLM_MODEL)
  tool_calls     jsonb,                    -- 도구 호출 기록. AgentPort가 넘기면 채운다(X06 뒤)
  validation     jsonb,                    -- 답의 validation
  elapsed_ms     integer     NOT NULL,     -- api에서 잰 끝에서 끝까지 시간
  created_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT qa_history_outcome CHECK ((answer IS NULL) <> (error_code IS NULL))
);

CREATE INDEX IF NOT EXISTS qa_history_created_at_idx ON app.qa_history (created_at DESC);
CREATE INDEX IF NOT EXISTS qa_history_query_id_idx ON app.qa_history (query_id);
CREATE INDEX IF NOT EXISTS qa_history_user_id_idx ON app.qa_history (user_id);

-- 화면 조건·선택 문서·실행 로그(화면 API 명세 v2.1 Q1·L3). 빈 nullable 열이라 이미 있는 표에도 바로 붙는다
ALTER TABLE app.qa_history ADD COLUMN IF NOT EXISTS scope    jsonb;  -- 상세 검색 설비·기간. 없으면 NULL
ALTER TABLE app.qa_history ADD COLUMN IF NOT EXISTS ref_docs jsonb;  -- 선택 문서(최대 3건: 구분·ID·제목). references 는 예약어
ALTER TABLE app.qa_history ADD COLUMN IF NOT EXISTS run_log  jsonb;  -- X06 로그 레코드(시도·단계 시간·도구). AgentPort가 넘기면 채운다

-- 스크랩·보고서. 완성한 뒤 한 번에 넣고 고치지 않는다. 지우기는 deleted_at 표시만 한다
-- (참고한 문서 쪽에 "삭제됨"을 보여 주려면 원본 행이 남아야 한다).
-- 본인 문서만·자동 보고서 제외 삭제는 be 쿼리 조건으로 막는다: UPDATE (deleted_at) 는 열 권한이라 행을 가리지 않는다.
-- 데이터 영역을 가리키는 외래 키는 두지 않는다. 알림 ID·load_id·replay_generation 은 jsonb 안의 값으로만 둔다.
CREATE TABLE IF NOT EXISTS app.documents (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  category       text        NOT NULL CHECK (category IN ('question', 'efos', 'alarm', 'smp')),
  format         text        NOT NULL CHECK (format IN ('scrap', 'report')),
  report_kind    text        CHECK (report_kind IN ('weekly', 'monthly', 'quarterly', 'incident', 'smp', 'questions')),
  title          text        NOT NULL,
  author_user_id bigint      REFERENCES app.users (id),  -- NULL = 자동 보고서(WATT AGENT)
  author_name    text        NOT NULL,                   -- 저장 시점 스냅샷. 자동 보고서는 'WATT AGENT'
  author_team    text,                                   -- 저장 시점 스냅샷. [팀 문서] 범위 기준
  is_auto        boolean     NOT NULL DEFAULT false,
  data_basis     jsonb       NOT NULL,                   -- 만든 때의 {data_basis, data_scope}
  source         jsonb       NOT NULL,                   -- {type, query_ids | alarm_id+replay_generation | smp·efos 조건 | document_id}
  ref_docs       jsonb,                                  -- 참고자료 목록(구분·제목·생성 일시·문서 ID)
  body           jsonb       NOT NULL,                   -- 화면·PDF·HWPX가 함께 읽는 본문
  footer         jsonb,                                  -- 보고서 번호·검증 서명·모델·프롬프트 버전·query_ids·tool_calls·validation
  created_at     timestamptz NOT NULL DEFAULT now(),
  deleted_at     timestamptz,                            -- 소프트 삭제
  CONSTRAINT documents_author CHECK (is_auto = (author_user_id IS NULL)),
  CONSTRAINT documents_report_kind CHECK ((format = 'report') = (report_kind IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS documents_created_at_idx ON app.documents (created_at DESC);
CREATE INDEX IF NOT EXISTS documents_author_team_idx ON app.documents (author_team);
CREATE INDEX IF NOT EXISTS documents_source_idx ON app.documents USING gin (source jsonb_path_ops);  -- query_id로 거꾸로 찾기

-- 책임 소재: 서비스 계정은 이력을 고치거나 지울 수 없고, 사용자 목록을 바꿀 수 없다.
-- 먼저 모두 거두고 필요한 것만 다시 준다(반복 실행해도 결과가 같다)
-- 예전 db-init 이 app 에 남긴 기본 권한도 거둔다. db-init 을 다시 돌리지 않는 DB(공용 watt_poc)도 여기서 정리된다.
-- 남아 있으면 이 파일을 거치지 않은 새 app 표가 처음부터 watt_app 수정·삭제 가능해진다
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA app REVOKE ALL ON TABLES FROM watt_app, watt_readonly;
ALTER DEFAULT PRIVILEGES FOR ROLE watt IN SCHEMA app REVOKE ALL ON SEQUENCES FROM watt_app, watt_readonly;
REVOKE ALL ON app.qa_history, app.users, app.documents FROM watt_app, watt_readonly;
-- id 는 GENERATED ALWAYS AS IDENTITY 라 추가할 때 시퀀스 권한이 필요 없다. 기본 권한으로 받은 시퀀스 권한도 거둔다
REVOKE ALL ON ALL SEQUENCES IN SCHEMA app FROM watt_app, watt_readonly;
GRANT SELECT, INSERT ON app.qa_history TO watt_app;
GRANT SELECT ON app.users TO watt_app;
-- 문서는 추가·조회와 삭제 표시(deleted_at 열)만. 제목·본문 등 다른 열은 고칠 수 없다
GRANT SELECT, INSERT ON app.documents TO watt_app;
GRANT UPDATE (deleted_at) ON app.documents TO watt_app;
GRANT SELECT ON app.qa_history, app.documents TO watt_readonly;
-- 읽기 전용 계정(조회·분석용)에는 비밀번호 해시를 보이지 않는다
GRANT SELECT (id, login_id, name, team, session_version, active, created_at) ON app.users TO watt_readonly;

COMMENT ON TABLE app.users IS '확장 경로 사용자(잠정). 비밀번호는 scrypt 해시만, 관리는 make user-add·user-disable';
COMMENT ON TABLE app.qa_history IS '/api/ask 질의·답 이력(잠정, P3-B01). 한 행 = 요청 한 번. 추가만 가능';
COMMENT ON TABLE app.documents IS '스크랩·보고서(잠정, P3-B01·B02). 추가만, 삭제는 deleted_at 표시';

\ir app_privilege_check.sql
