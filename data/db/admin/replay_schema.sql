-- replay 스키마 표·뷰·조회 권한(데이터 리플레이). 생성: uv run python -m watt_data.replay.schema (직접 고치지 않는다)
-- 실행: psql "$WATT_REPLAY_DATABASE_URL" -X -f data/db/admin/replay_schema.sql   (watt_replay 로. 관리자는 맨 앞에 SET ROLE watt_replay;)
-- 먼저 make db-replay-init(인프라)으로 watt_replay 계정과 빈 replay 스키마가 있어야 한다. 끝나면 make smoke 로 권한 점검.
\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(87001402);
DO $$ BEGIN
  IF current_user <> 'watt_replay' THEN
    RAISE EXCEPTION 'REPLAY_SCHEMA_FAILED: watt_replay 로 실행한다(지금 %). 관리자는 SET ROLE watt_replay;', current_user;
  END IF;
END $$;

-- 세대: reset 할 때마다 하나. 그 세대가 읽은 제공 파일 해시를 남긴다(같은 세대 안에서 파일이 바뀌면 진행을 멈춘다)
CREATE TABLE IF NOT EXISTS replay.generations (
  generation integer PRIMARY KEY CHECK (generation >= 1),
  start_as_of date NOT NULL,
  data_first_day date NOT NULL,
  data_last_day date NOT NULL,
  source_sha256 jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
-- 실행 기록: reset(세대 만들기 + 시작 기준일 전날까지 채우기) · advance(목표 기준일까지 하루씩)
CREATE TABLE IF NOT EXISTS replay.runs (
  run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  generation integer NOT NULL REFERENCES replay.generations,
  kind text NOT NULL CHECK (kind IN ('reset', 'advance')),
  from_as_of date NOT NULL,
  target_as_of date NOT NULL,
  status text NOT NULL CHECK (status IN ('running', 'done', 'failed')),
  days_done integer NOT NULL DEFAULT 0,
  error text,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
-- 가상 기준일 D(as_of_date)와 공개 상한 D-1(public_until). 한 행뿐이다
CREATE TABLE IF NOT EXISTS replay.clock (
  slot text PRIMARY KEY CHECK (slot = 'replay'),
  generation integer NOT NULL REFERENCES replay.generations,
  as_of_date date NOT NULL,
  public_until date NOT NULL,
  last_run_id bigint NOT NULL REFERENCES replay.runs,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (public_until = as_of_date - 1)
);
-- 공개한 날. 자료·알림 날짜 행은 모두 이 표를 외래 키로 가진다
CREATE TABLE IF NOT EXISTS replay.published_days (
  generation integer NOT NULL REFERENCES replay.generations,
  "일자" date NOT NULL,
  run_id bigint NOT NULL REFERENCES replay.runs,
  published_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (generation, "일자")
);

-- 제공 자료(열 이름·형식 = provided.<같은 이름>)
CREATE TABLE IF NOT EXISTS replay.generation_daily (
  generation integer NOT NULL,
  "설비ID" text,
  "발전설비명_원본" text,
  "발전본부" text,
  "설치유형_추정" text,
  "일자" date,
  "설비용량_kW" numeric,
  "발전량_kWh" numeric,
  "이용률" numeric,
  "단위보정" text,
  "발전량_원본_kWh" numeric,
  "발전량_이상플래그" text,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY ("generation", "설비ID", "일자"),
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);
CREATE TABLE IF NOT EXISTS replay.weather_daily (
  generation integer NOT NULL,
  "ASOS지점" text,
  "일자" date,
  "평균기온_C" numeric,
  "최고기온_C" numeric,
  "최저기온_C" numeric,
  "강수량_mm" numeric,
  "평균풍속_ms" numeric,
  "평균습도_pct" numeric,
  "일조합_hr" numeric,
  "일사합_MJm2" numeric,
  "일사관측시간수" integer,
  "평균전운량" numeric,
  "적설최대_cm" numeric,
  "관측시간수" integer,
  "주간평균전운량" numeric,
  "주간평균기온_C" numeric,
  "일사데이터유무" text,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY ("generation", "ASOS지점", "일자"),
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);
CREATE TABLE IF NOT EXISTS replay.smp_daily (
  generation integer NOT NULL,
  "일자" date,
  "SMP지역" text,
  "SMP_주간평균_07to18" numeric,
  "SMP_일가중평균_KPX" numeric,
  "SMP_단순평균" numeric,
  "SMP_최대" numeric,
  "SMP_최소" numeric,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY ("generation", "SMP지역", "일자"),
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);
CREATE TABLE IF NOT EXISTS replay.smp_hourly (
  generation integer NOT NULL,
  "SMP지역" text,
  "일자" date,
  "정산시간" integer,
  "SMP" numeric,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY ("generation", "SMP지역", "일자", "정산시간"),
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);
CREATE TABLE IF NOT EXISTS replay.integrated_daily (
  generation integer NOT NULL,
  "설비ID" text,
  "발전설비명_원본" text,
  "발전본부" text,
  "설치유형_추정" text,
  "일자" date,
  "설비용량_kW" numeric,
  "발전량_kWh" numeric,
  "이용률" numeric,
  "단위보정" text,
  "발전량_원본_kWh" numeric,
  "발전량_이상플래그" text,
  "평균기온_C" numeric,
  "최고기온_C" numeric,
  "최저기온_C" numeric,
  "강수량_mm" numeric,
  "평균풍속_ms" numeric,
  "평균습도_pct" numeric,
  "일조합_hr" numeric,
  "일사합_MJm2" numeric,
  "일사관측시간수" integer,
  "평균전운량" numeric,
  "적설최대_cm" numeric,
  "관측시간수" integer,
  "주간평균전운량" numeric,
  "주간평균기온_C" numeric,
  "일사데이터유무" text,
  "SMP_주간평균_07to18" numeric,
  "SMP_일가중평균_KPX" numeric,
  "SMP_최대" numeric,
  "SMP_최소" numeric,
  "추정정산액_원" numeric,
  "기상데이터유무" text,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY ("generation", "설비ID", "일자"),
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);

-- 알림: 세대 안에서 alert_id(유형-설비ID-시작일)로 유일. 이어지면 period_end·affected_days·문장·updated_at 만 바뀐다
CREATE TABLE IF NOT EXISTS replay.alerts (
  generation integer NOT NULL REFERENCES replay.generations,
  alert_id text NOT NULL,
  type text NOT NULL CONSTRAINT alerts_type_check CHECK (type IN ('MISSING_ROW', 'ZERO_GEN', 'CAPACITY_CHANGE', 'UNIT_CORRECTED', 'LOW_EFFICIENCY')),
  type_label text NOT NULL,
  level text NOT NULL CHECK (level IN ('정보', '확인 요청')),
  facility_id text NOT NULL,
  facility_name text NOT NULL,
  period_start date NOT NULL,
  period_end date NOT NULL,
  affected_days integer NOT NULL CHECK (affected_days >= 1),
  observed_fact text NOT NULL,
  next_action text NOT NULL,
  cause_status text NOT NULL DEFAULT '원인 미확인',
  detail jsonb NOT NULL DEFAULT '{}',
  detected_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  detected_run_id bigint NOT NULL REFERENCES replay.runs,
  updated_run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY (generation, alert_id),
  CHECK (period_start <= period_end),
  FOREIGN KEY (generation, period_start) REFERENCES replay.published_days,
  FOREIGN KEY (generation, period_end) REFERENCES replay.published_days
);
-- 유형 목록이 바뀌어도 이미 설치한 DB에 반영한다(IF NOT EXISTS 는 있는 표의 제약을 바꾸지 않는다). 이름 고정, 반복 실행 안전
ALTER TABLE replay.alerts DROP CONSTRAINT IF EXISTS alerts_type_check;
ALTER TABLE replay.alerts ADD CONSTRAINT alerts_type_check CHECK (type IN ('MISSING_ROW', 'ZERO_GEN', 'CAPACITY_CHANGE', 'UNIT_CORRECTED', 'LOW_EFFICIENCY'));
-- 알림에 들어간 날짜와 그날 근거(기간 안 모든 날이라는 보장 없음)
CREATE TABLE IF NOT EXISTS replay.alert_days (
  generation integer NOT NULL,
  alert_id text NOT NULL,
  "일자" date NOT NULL,
  evidence jsonb NOT NULL,
  run_id bigint NOT NULL REFERENCES replay.runs,
  PRIMARY KEY (generation, alert_id, "일자"),
  FOREIGN KEY (generation, alert_id) REFERENCES replay.alerts,
  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days
);

-- 조회용 뷰: 현재 세대 · 공개 상한(public_until) 이하만
CREATE OR REPLACE VIEW replay.v_clock AS
SELECT c.generation AS replay_generation, c.as_of_date, c.public_until, c.updated_at, c.last_run_id,
       g.data_first_day, g.data_last_day, g.source_sha256
  FROM replay.clock c JOIN replay.generations g ON g.generation = c.generation;
CREATE OR REPLACE VIEW replay.v_runs AS
SELECT run_id, generation, kind, from_as_of, target_as_of, status, days_done, error, started_at, finished_at
  FROM replay.runs;
CREATE OR REPLACE VIEW replay.v_generation_daily AS
SELECT t.generation, t."설비ID", t."발전설비명_원본", t."발전본부", t."설치유형_추정", t."일자", t."설비용량_kW", t."발전량_kWh", t."이용률", t."단위보정", t."발전량_원본_kWh", t."발전량_이상플래그"
  FROM replay.generation_daily t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;
CREATE OR REPLACE VIEW replay.v_weather_daily AS
SELECT t.generation, t."ASOS지점", t."일자", t."평균기온_C", t."최고기온_C", t."최저기온_C", t."강수량_mm", t."평균풍속_ms", t."평균습도_pct", t."일조합_hr", t."일사합_MJm2", t."일사관측시간수", t."평균전운량", t."적설최대_cm", t."관측시간수", t."주간평균전운량", t."주간평균기온_C", t."일사데이터유무"
  FROM replay.weather_daily t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;
CREATE OR REPLACE VIEW replay.v_smp_daily AS
SELECT t.generation, t."일자", t."SMP지역", t."SMP_주간평균_07to18", t."SMP_일가중평균_KPX", t."SMP_단순평균", t."SMP_최대", t."SMP_최소"
  FROM replay.smp_daily t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;
CREATE OR REPLACE VIEW replay.v_smp_hourly AS
SELECT t.generation, t."SMP지역", t."일자", t."정산시간", t."SMP"
  FROM replay.smp_hourly t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;
CREATE OR REPLACE VIEW replay.v_integrated_daily AS
SELECT t.generation, t."설비ID", t."발전설비명_원본", t."발전본부", t."설치유형_추정", t."일자", t."설비용량_kW", t."발전량_kWh", t."이용률", t."단위보정", t."발전량_원본_kWh", t."발전량_이상플래그", t."평균기온_C", t."최고기온_C", t."최저기온_C", t."강수량_mm", t."평균풍속_ms", t."평균습도_pct", t."일조합_hr", t."일사합_MJm2", t."일사관측시간수", t."평균전운량", t."적설최대_cm", t."관측시간수", t."주간평균전운량", t."주간평균기온_C", t."일사데이터유무", t."SMP_주간평균_07to18", t."SMP_일가중평균_KPX", t."SMP_최대", t."SMP_최소", t."추정정산액_원", t."기상데이터유무"
  FROM replay.integrated_daily t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;
CREATE OR REPLACE VIEW replay.v_alerts AS
SELECT t.generation, t.alert_id, t.type, t.type_label, t.level, t.facility_id, t.facility_name,
       t.period_start, t.period_end, t.affected_days,
       (t.type = 'CAPACITY_CHANGE' OR t.period_end < c.public_until) AS end_confirmed,
       t.observed_fact, t.next_action, t.cause_status, t.detail, t.detected_at, t.updated_at,
       'replay_' || r.kind AS detection_basis
  FROM replay.alerts t JOIN replay.clock c ON t.generation = c.generation AND t.period_start <= c.public_until
  JOIN replay.runs r ON r.run_id = t.detected_run_id;
CREATE OR REPLACE VIEW replay.v_alert_days AS
SELECT t.generation, t.alert_id, t."일자", t.evidence
  FROM replay.alert_days t JOIN replay.clock c ON t.generation = c.generation AND t."일자" <= c.public_until;

-- 조회 권한: 뷰만. 원본 표·시퀀스는 주지 않는다
REVOKE ALL ON ALL TABLES IN SCHEMA replay FROM PUBLIC, watt_app, watt_readonly;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA replay FROM PUBLIC, watt_app, watt_readonly;
GRANT USAGE ON SCHEMA replay TO watt_app, watt_readonly;
GRANT SELECT ON replay.v_clock, replay.v_runs, replay.v_generation_daily, replay.v_weather_daily, replay.v_smp_daily, replay.v_smp_hourly, replay.v_integrated_daily, replay.v_alerts, replay.v_alert_days TO watt_app, watt_readonly;
COMMIT;
