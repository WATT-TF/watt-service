"""공용 DB 조회(확장 경로: 백엔드·파이프라인). 채점 경로에서는 import 하지 않는다(infra/checks/architecture.toml).

psycopg 연결은 호출하는 쪽이 만들어 넘긴다. 이 패키지는 psycopg를 import 하지 않는다(설치는 `watt-data[db]`).
"""
