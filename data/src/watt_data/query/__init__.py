"""조회·계산 함수 (채점 경로). 질의 문장을 받지 않고 구조화된 인자만 받는다.

- 도구(확정 스키마 docs/guides/도구_인자_스키마_초안.md): `registry`(등록·선언 JSON·호출) → `tools/<도구>.py`(도구 하나 = 파일 하나)
- 공통: `common`(ToolResult·ToolError·비교 함수), `compare`(파생 차이·비율, 대표 값, 파생에 쓸 호출, DEC-20261030-01),
  `selection`(기간·설비 펼침·members), `metrics`(지표·enum·단위),
  `declaration`(선언 타입·공통 인자), `frames`(제공 CSV 1회 로드), `export_tools`(선언 JSON 내보내기)
- `calculations`: 이전 계산 함수. 도구로 옮긴 뒤 삭제한다
- `csv_io`: 제공 CSV 읽기와 열 찾기
"""
