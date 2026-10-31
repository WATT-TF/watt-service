"""개발용 core: `core.pipeline`에 확장 LLM(`EXT_LLM_*`) 계획기를 넣어 돌린다.

채점 경로(`core`)는 바꾸지 않는다. 계획만 확장 LLM이 하고, 실행·판정·조립·검증은 `core.pipeline.run` 그대로다.
용도는 RNGD 같은 확장 서버로 core 흐름을 시험하는 것(P2-I03 ②③)과 시연 질의 화면 후보(안 B)다.
core LLM 계획기(P1 LLM 클라이언트·도구 계획 task)가 들어오면 그것으로 바꾸거나 이 계획기를 그쪽에 넘긴다.
"""
