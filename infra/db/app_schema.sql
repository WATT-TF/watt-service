-- make db-app-schema: 확장 경로 사용자·질의 이력 표. 관리자(watt)가 실행한다. 반복 실행 안전.
-- 주인 watt. watt_app·watt_readonly 권한은 db_init.sql의 기본 권한(ALTER DEFAULT PRIVILEGES)에서 시작해
-- 아래에서 줄인다: 이력은 추가·조회만, 사용자 목록은 조회만(관리는 관리자 make user-add·user-disable).
-- 로그인은 api 가 password_hash 로 확인하고 서명된 세션 쿠키를 준다(be/src/watt_be/auth.py·passwords.py).
-- 잠정안(P3-B01, 2026-10-30): 필드는 X06 로그 필드가 정해지면 맞춘다. 표 생성 방식(Alembic·SQL)도 그때 정한다.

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

-- 책임 소재: 서비스 계정은 이력을 고치거나 지울 수 없고, 사용자 목록을 바꿀 수 없다
REVOKE UPDATE, DELETE, TRUNCATE ON app.qa_history FROM watt_app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON app.users FROM watt_app;
-- 읽기 전용 계정(조회·분석용)에는 비밀번호 해시를 보이지 않는다
REVOKE SELECT ON app.users FROM watt_readonly;
GRANT SELECT (id, login_id, name, team, session_version, active, created_at) ON app.users TO watt_readonly;

COMMENT ON TABLE app.users IS '확장 경로 사용자(잠정). 비밀번호는 scrypt 해시만, 관리는 make user-add·user-disable';
COMMENT ON TABLE app.qa_history IS '/api/ask 질의·답 이력(잠정, P3-B01). 한 행 = 요청 한 번. 추가만 가능';
