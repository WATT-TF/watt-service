"""데이터 리플레이 — 제공 00~04를 날짜 순서로 `replay` 스키마에 공개하고, 공개된 자료만으로 알림을 만든다.

채점 경로가 아니다(외부 API·수집 없음, 제공 파일만 읽음). 화면 시연에서 "가상 기준일 D"를 진행하는 용도다.

- 기준일 D(`as_of_date`)까지 진행하면 D-1(`public_until`)까지 공개한다. 하루 = 한 트랜잭션(자료·알림·clock 함께).
- 초기화(`reset`)는 새 세대(`generation`)를 만들고 시작 기준일 전날까지 한 트랜잭션으로 채운다.
- 알림은 공개된 자료만으로 하루씩 판정한다. 일별 실적 API와 비교하는 SOURCE_MISMATCH는 만들지 않는다.
- 모듈: `tables`(표 정의) · `source`(제공 파일 → 날짜별 행) · `alerts`(알림 판정, 순수 함수) ·
  `schema`(replay SQL 생성) · `store`(DB 읽기·쓰기) · `cli`(status·advance·reset).
"""
