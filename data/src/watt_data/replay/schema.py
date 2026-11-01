"""replay 스키마 SQL 생성 — `data/db/admin/replay_schema.sql`은 이 모듈의 출력이다(test_replay_schema 가 같은지 확인).

  uv run python -m watt_data.replay.schema > data/db/admin/replay_schema.sql

- watt_replay 로 실행한다(관리자는 `SET ROLE watt_replay;`). 표·뷰 주인이 watt_replay 여야 권한 점검을 통과한다.
- 반복 실행해도 결과가 같다(IF NOT EXISTS · OR REPLACE · GRANT). 표 열을 바꾸려면 따로 마이그레이션한다.
- 알림 유형 제약(`alerts_type_check`)만은 매번 지우고 다시 만든다. 이미 설치한 DB에도 유형 추가가 반영된다.
- 자료 행은 `published_days`(공개한 날)를 외래 키로 가진다. 공개하지 않은 날의 행은 넣을 수 없다.
- watt_app·watt_readonly 에는 스키마 USAGE와 뷰 SELECT만 준다. 뷰는 현재 세대·공개 상한 이하만 보여 준다.
  원본 표·함수 권한은 주지 않는다(함수는 만들지 않는다).
"""

from __future__ import annotations

from .alerts import TYPES
from .tables import TABLES, DataTable

LOCK_KEY = 87001402  # 리플레이 잠금 키(P3-I03). 적재·활성화 87001401과 다르다
READERS = ("watt_app", "watt_readonly")

_HEADER = f"""-- replay 스키마 표·뷰·조회 권한(데이터 리플레이). 생성: uv run python -m watt_data.replay.schema (직접 고치지 않는다)
-- 실행: psql "$WATT_REPLAY_DATABASE_URL" -X -f data/db/admin/replay_schema.sql   (watt_replay 로. 관리자는 맨 앞에 SET ROLE watt_replay;)
-- 먼저 make db-replay-init(인프라)으로 watt_replay 계정과 빈 replay 스키마가 있어야 한다. 끝나면 make smoke 로 권한 점검.
\\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock({LOCK_KEY});
DO $$ BEGIN
  IF current_user <> 'watt_replay' THEN
    RAISE EXCEPTION 'REPLAY_SCHEMA_FAILED: watt_replay 로 실행한다(지금 %). 관리자는 SET ROLE watt_replay;', current_user;
  END IF;
END $$;
"""

_CONTROL = """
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
"""


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _data_table(table: DataTable) -> str:
    cols = ",\n".join(f"  {_q(name)} {kind}" for name, kind in table.columns)
    keys = ", ".join(_q(k) for k in ("generation", *table.keys))
    return (
        f"CREATE TABLE IF NOT EXISTS replay.{table.name} (\n  generation integer NOT NULL,\n{cols},\n"
        f"  run_id bigint NOT NULL REFERENCES replay.runs,\n  PRIMARY KEY ({keys}),\n"
        f'  FOREIGN KEY (generation, "일자") REFERENCES replay.published_days\n);\n'
    )


def _alerts() -> str:
    types = ", ".join(f"'{code}'" for code in TYPES)
    levels = ", ".join(f"'{level}'" for level in sorted({t.level for t in TYPES.values()}))
    return f"""
-- 알림: 세대 안에서 alert_id(유형-설비ID-시작일)로 유일. 이어지면 period_end·affected_days·문장·updated_at 만 바뀐다
CREATE TABLE IF NOT EXISTS replay.alerts (
  generation integer NOT NULL REFERENCES replay.generations,
  alert_id text NOT NULL,
  type text NOT NULL CONSTRAINT alerts_type_check CHECK (type IN ({types})),
  type_label text NOT NULL,
  level text NOT NULL CHECK (level IN ({levels})),
  facility_id text NOT NULL,
  facility_name text NOT NULL,
  period_start date NOT NULL,
  period_end date NOT NULL,
  affected_days integer NOT NULL CHECK (affected_days >= 1),
  observed_fact text NOT NULL,
  next_action text NOT NULL,
  cause_status text NOT NULL DEFAULT '원인 미확인',
  detail jsonb NOT NULL DEFAULT '{{}}',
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
ALTER TABLE replay.alerts ADD CONSTRAINT alerts_type_check CHECK (type IN ({types}));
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
"""


def _views() -> list[tuple[str, str]]:
    current = "JOIN replay.clock c ON t.generation = c.generation"
    views = [
        (
            "v_clock",
            "SELECT c.generation AS replay_generation, c.as_of_date, c.public_until, c.updated_at, c.last_run_id,\n"
            "       g.data_first_day, g.data_last_day, g.source_sha256\n"
            "  FROM replay.clock c JOIN replay.generations g ON g.generation = c.generation",
        ),
        (
            "v_runs",
            "SELECT run_id, generation, kind, from_as_of, target_as_of, status, days_done, error, started_at, finished_at\n"
            "  FROM replay.runs",
        ),
    ]
    for table in TABLES:
        cols = ", ".join(f"t.{_q(name)}" for name in table.column_names)
        views.append(
            (
                f"v_{table.name}",
                f'SELECT t.generation, {cols}\n  FROM replay.{table.name} t {current} AND t."일자" <= c.public_until',
            )
        )
    views += [
        (
            "v_alerts",
            "SELECT t.generation, t.alert_id, t.type, t.type_label, t.level, t.facility_id, t.facility_name,\n"
            "       t.period_start, t.period_end, t.affected_days,\n"
            "       (t.type = 'CAPACITY_CHANGE' OR t.period_end < c.public_until) AS end_confirmed,\n"
            "       t.observed_fact, t.next_action, t.cause_status, t.detail, t.detected_at, t.updated_at,\n"
            "       'replay_' || r.kind AS detection_basis\n"
            f"  FROM replay.alerts t {current} AND t.period_start <= c.public_until\n"
            "  JOIN replay.runs r ON r.run_id = t.detected_run_id",
        ),
        (
            "v_alert_days",
            f'SELECT t.generation, t.alert_id, t."일자", t.evidence\n  FROM replay.alert_days t {current} AND t."일자" <= c.public_until',
        ),
    ]
    return views


def render() -> str:
    parts = [_HEADER, _CONTROL, "\n-- 제공 자료(열 이름·형식 = provided.<같은 이름>)\n"]
    parts += [_data_table(t) for t in TABLES]
    parts.append(_alerts())
    parts.append("\n-- 조회용 뷰: 현재 세대 · 공개 상한(public_until) 이하만\n")
    views = _views()
    parts += [f"CREATE OR REPLACE VIEW replay.{name} AS\n{body};\n" for name, body in views]
    readers = ", ".join(READERS)
    names = ", ".join(f"replay.{name}" for name, _ in views)
    parts.append(
        "\n-- 조회 권한: 뷰만. 원본 표·시퀀스는 주지 않는다\n"
        f"REVOKE ALL ON ALL TABLES IN SCHEMA replay FROM PUBLIC, {readers};\n"
        f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA replay FROM PUBLIC, {readers};\n"
        f"GRANT USAGE ON SCHEMA replay TO {readers};\n"
        f"GRANT SELECT ON {names} TO {readers};\n"
        "COMMIT;\n"
    )
    return "".join(parts)


if __name__ == "__main__":
    print(render(), end="")
