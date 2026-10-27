-- 역방향 적용: metadata 스키마 이름을 evidence로 되돌린다(한 트랜잭션, 데이터 복사·삭제 없음).
-- psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/rollback.sql
-- 이전 조회 코드(evidence.* 사용) 재배포와 함께 한다. 적용 조건은 README.md "되돌리기".
-- 오류가 나면 바로 멈추고 종료코드 3을 낸다(포함 파일에서만 켜면 psql이 바깥 파일을 계속 실행하므로 여기서 켠다).
\set ON_ERROR_STOP on
\set src metadata
\set dst evidence
\set mode apply
\ir run.sql
