-- make db-app-schema: 확장 경로 질의 이력 표(app.qa_history). 관리자(watt)가 실행한다. 반복 실행 안전.
-- 주인 watt, watt_app 읽기·쓰기, watt_readonly 읽기는 db_init.sql의 기본 권한(ALTER DEFAULT PRIVILEGES)이 준다.
-- 잠정안(P3-B01 착수 전 연결용, 2026-10-30): 필드는 X06 로그 필드가 정해지면 맞춘다. 표 생성 방식(Alembic·SQL)도 그때 정한다.
--
-- 한 행 = /api/ask 한 번. 답을 만들지 못한 경우도 error_code와 함께 남긴다(추적성, be/CLAUDE.md).

CREATE TABLE IF NOT EXISTS app.qa_history (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  query_id       text        NOT NULL,
  question       text        NOT NULL,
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

COMMENT ON TABLE app.qa_history IS '/api/ask 질의·답 이력(잠정, P3-B01). 한 행 = 요청 한 번';
