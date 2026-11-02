#!/usr/bin/env bash
# make user-add · user-disable: 확장 경로 사용자 관리(관리자). DB app.users 를 바꾼다.
# 공개 가입(api POST /api/auth/register, P3-B05)은 새 사용자 추가만 하고, 이름·비밀번호 변경과 막기는 여기서 한다.
#
#   bash infra/scripts/user_admin.sh add <login_id> <이름> [소속]
#   bash infra/scripts/user_admin.sh disable <login_id>
#
# - 비밀번호는 터미널에서 두 번 입력받는다. 스크립트로 돌릴 때만 WATT_NEW_USER_PASSWORD 환경변수를 쓴다(셸 기록 주의).
# - 해시는 api 와 같은 구현(be/src/watt_be/passwords.py, scrypt)으로 만든다. 원문은 DB·파일 어디에도 남기지 않는다.
# - add: 같은 login_id 가 있으면 이름·소속·비밀번호를 바꾸고 다시 활성화한다. session_version 을 올려 기존 로그인은 끊긴다.
# - disable: active=false, session_version 을 올려 바로 로그아웃된다. 사용자는 지우지 않는다(이력 user_id 연결 유지).
# - 관리자(watt)로 실행한다. 먼저 make db-init·db-app-schema.
set -euo pipefail

cmd=${1:?add 또는 disable}
login=${2:?login_id 를 지정하세요(LOGIN=)}
compose=${COMPOSE:-docker compose}
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

if [[ ! "$login" =~ ^[a-z0-9][a-z0-9._-]{1,31}$ ]]; then
  echo "USER_ADMIN_FAILED: login_id 는 영문 소문자·숫자·._- 2~32자: $login" >&2
  exit 2
fi

# shellcheck disable=SC2016  # $변수는 컨테이너 안에서 펼친다
psql_admin() {
  $compose run --rm --no-deps -T db-tool sh -c \
    'PGPASSWORD=$(printenv POSTGRES_PASSWORD) exec psql -X -q -v ON_ERROR_STOP=1 -U watt "$@"' psql "$@"
}

case "$cmd" in
  add)
    name=${3:?이름을 지정하세요(NAME=)}
    team=${4:-}
    if [[ -n "${WATT_NEW_USER_PASSWORD:-}" ]]; then
      pw=$WATT_NEW_USER_PASSWORD
    else
      read -rsp "비밀번호($login): " pw; echo >&2
      read -rsp "비밀번호 확인: " pw2; echo >&2
      [[ "$pw" == "$pw2" ]] || { echo "USER_ADMIN_FAILED: 비밀번호가 다릅니다" >&2; exit 2; }
    fi
    hash=$(printf '%s' "$pw" | uv run --package watt-be python -m watt_be.passwords) \
      || { echo "USER_ADMIN_FAILED: 비밀번호는 8자 이상" >&2; exit 2; }
    psql_admin -v login="$login" -v name="$name" -v team="$team" -v hash="$hash" <<'SQL'
INSERT INTO app.users (login_id, name, team, password_hash) VALUES (:'login', :'name', NULLIF(:'team', ''), :'hash')
ON CONFLICT (login_id) DO UPDATE
  SET name = EXCLUDED.name, team = EXCLUDED.team, password_hash = EXCLUDED.password_hash,
      active = true, session_version = app.users.session_version + 1;
SQL
    echo "USER_ADD_OK: $login ($name${team:+, $team})"
    ;;
  disable)
    psql_admin -v login="$login" <<'SQL'
UPDATE app.users SET active = false, session_version = session_version + 1 WHERE login_id = :'login';
SQL
    echo "USER_DISABLE_OK: $login (active=false, 기존 로그인 끊김)"
    ;;
  *)
    echo "USER_ADMIN_FAILED: add 또는 disable: $cmd" >&2
    exit 2
    ;;
esac
