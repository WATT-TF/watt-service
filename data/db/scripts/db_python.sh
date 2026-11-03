# PG16 검증 스크립트(pg16_check.sh)가 쓰는 psycopg Python 확인. source로 불러 쓴다.
# 함께 쓰던 pg16_schema_rename_check.sh는 새 저장소로 옮기지 않았다(이전 저장소 DB/scripts/).
#
# DB_PY  psycopg 3가 설치된 Python 실행 파일 경로. 미설정이면 기존 기본값 data/db/.venv/bin/python.
#        상대 경로는 현재 작업 디렉터리 기준이다. 경로 안 공백은 그대로 쓴다.
#        저장소 밖 venv를 권장한다. data/db/.venv처럼 저장소 안에 두면 preflight 누출 검사가 그 안의
#        라이브러리 소스(.py)까지 읽어 실패할 수 있다(검사 범위는 바꾸지 않음).
# 이 함수는 패키지를 설치하거나 네트워크에 접속하지 않는다. 확인에 실패하면 이유와 준비 방법을 출력하고 2를 돌려준다.
# 성공하면 DB_PYTHON에 쓸 Python 경로를 넣는다.
resolve_db_python() {
  local db_dir="$1" py hint
  hint="준비 예(저장소 밖, 네트워크 필요): uv venv ~/.venvs/watt-db && uv pip install --python ~/.venvs/watt-db/bin/python 'psycopg[binary]>=3.2,<3.3' 'jsonschema>=4.18,<5' 후 DB_PY=~/.venvs/watt-db/bin/python(jsonschema는 리플레이 시험·pg16_check 10단계에 필요)"
  if [ "${DB_PY+set}" = set ]; then
    if [ -z "${DB_PY//[[:space:]]/}" ]; then
      echo "중단: DB_PY가 빈 값임. 쓰지 않으면 변수를 지우고(unset), 쓰면 psycopg가 있는 Python 경로를 지정한다" >&2
      return 2
    fi
    py="$DB_PY"
  else
    py="$db_dir/.venv/bin/python"
  fi
  if [ ! -e "$py" ]; then
    if [ "${DB_PY+set}" = set ]; then echo "중단: DB_PY가 가리키는 Python이 없음: '$py'. $hint" >&2
    else echo "중단: 기본 psycopg Python(data/db/.venv)이 없음: '$py'. DB_PY로 저장소 밖 Python을 지정할 수 있다. $hint" >&2; fi
    return 2
  fi
  if [ -d "$py" ] || [ ! -x "$py" ]; then
    echo "중단: 실행할 수 있는 Python 파일이 아님: '$py'. DB_PY에는 python 실행 파일 경로를 준다" >&2
    return 2
  fi
  if ! "$py" -c 'import psycopg' >/dev/null 2>&1; then
    echo "중단: '$py'에서 psycopg를 불러올 수 없음. $hint" >&2
    return 2
  fi
  DB_PYTHON="$py"
}

# 로그에 남길 Python 정보(경로·버전·psycopg 버전)
db_python_info() {
  "$1" -c 'import sys, psycopg; print(sys.executable, sys.version.split()[0], "psycopg", psycopg.__version__)'
}
