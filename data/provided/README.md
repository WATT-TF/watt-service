# 제공 데이터 두는 곳 (커밋 금지)

에임위드가 배포한 「교육생 PoC용 자료」를 이 폴더에 **원본 그대로** 복사한다. 이 폴더는 `README.md`와 `SHA256SUMS`만 git에 들어가고 나머지는 무시된다.

```
data/provided/
├─ 00_설비마스터.csv
├─ 01_보령태양광_발전량_일별.csv
├─ 02_보령ASOS_일별집계.csv
├─ 03_SMP_육지_일별집계_시간별포함.csv
├─ 04_통합_설비일별_발전x기상xSMP.csv
├─ 05_questions_public.jsonl
├─ 06_answer_schema_v0.1.json · 06_answer_example_*.json
├─ README_데이터사전.md
└─ 원본데이터/ (중부발전_신재생사업현황_원본.csv, 중부발전_신재생발전량_원본.csv)
```

다른 위치에 두려면 환경변수 `WATT_DATA_DIR`에 그 폴더를 지정한다(`.env` 또는 셸). 찾는 순서: `WATT_DATA_DIR` → `data/provided/` → `data/`.

## 바이트 일치 확인

엑셀로 열었다 저장하거나 git으로 옮기면 줄바꿈·인코딩이 바뀌어 근거표 해시 검사가 실패한다. 받은 파일을 그대로 복사하고 확인한다.

```bash
uv run python -m watt_data.paths --verify     # 00~04·원본 해시를 SHA256SUMS와 비교
```

`SHA256SUMS`는 2026-10-21 근거표 생성(build `20261021T063836Z-3672598b`) 때 쓴 원본 기준이다.
