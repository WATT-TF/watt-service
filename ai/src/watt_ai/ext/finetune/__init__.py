"""도구 계획 LoRA 파인튜닝용 합성 데이터(docs/phases/P3.md 파인튜닝 task). 채점 경로 밖이며 core에서 import 하지 않는다.

질의 재료는 설비마스터·데이터 기간·도구 선언(`watt_data.query.registry`)에서만 가져온다.
공개 질문 원문·ID·정답값은 쓰지 않고, 생성 결과는 `watt_ai.eval.leakage_synthetic`으로 대조한다.
"""
