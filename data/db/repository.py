"""watt_data.db.repository 를 이 폴더에서 `import repository` 로 쓰던 스크립트·테스트용 진입점.

본문은 data/src/watt_data/db/repository.py 에 있다(백엔드는 `from watt_data.db import repository`).
test_db_contract.py·scripts/pg16_check.sh·scripts/query_snapshot.py --repo-dir 가 이 파일을 쓴다.
"""

from watt_data.db.repository import *  # noqa: F403
