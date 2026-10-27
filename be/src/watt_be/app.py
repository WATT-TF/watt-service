"""FastAPI 앱.

    uv run --package watt-be uvicorn watt_be.app:app --reload

응답 본문은 06 답변 스키마 그대로다(검증은 ai 쪽에서 끝난 상태로 온다).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from watt_contracts import SCHEMA_VERSION

from .ports import AgentFailure, AgentPort, InProcessAgent
from .settings import load_settings

# 오류 코드 → HTTP 상태
_STATUS = {"not_implemented": 501, "schema_invalid": 502, "other_error": 500}


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096, description="자연어 질의")
    query_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", description="없으면 UUID")


class ErrorBody(BaseModel):
    error_code: str
    message: str


def get_agent() -> AgentPort:
    return InProcessAgent()


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="WATT? API", version="0.1.0", description=f"근거형 질의응답. 답변 스키마 {SCHEMA_VERSION}")
    app.add_middleware(
        CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST"], allow_headers=["*"]
    )

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "answer_schema": SCHEMA_VERSION}

    @app.post(
        "/api/ask",
        tags=["qa"],
        responses={code: {"model": ErrorBody} for code in (500, 501, 502)},
        summary="질의 1건에 06 스키마 답을 돌려준다",
    )
    def ask(body: AskRequest, agent: Annotated[AgentPort, Depends(get_agent)]) -> dict[str, Any]:
        query_id = body.query_id or str(uuid.uuid4())
        try:
            return agent.ask(query_id, body.question)
        except AgentFailure as exc:
            raise HTTPException(
                status_code=_STATUS.get(exc.code, 500), detail={"error_code": exc.code, "message": exc.message}
            ) from exc

    return app


app = create_app()
