-- 적용: evidence 스키마 이름을 metadata로 바꾼다(한 트랜잭션, 데이터 복사·삭제·재적재 없음).
-- psql "$DATABASE_URL" -X -f data/db/migrations/20261026_schema_evidence_to_metadata/apply.sql
-- 사전 점검이 READY일 때만 바꾼다. 이미 metadata만 있으면 변경 없이 끝난다(재실행 안전).
-- 서비스 중단(점검 시간)과 새 조회 코드 배포를 함께 한다. 절차는 README.md.
-- 오류가 나면 바로 멈추고 종료코드 3을 낸다(포함 파일에서만 켜면 psql이 바깥 파일을 계속 실행하므로 여기서 켠다).
\set ON_ERROR_STOP on
\set src evidence
\set dst metadata
\set mode apply
\ir run.sql
