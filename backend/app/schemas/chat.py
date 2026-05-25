from typing import Any

from pydantic import BaseModel, Field

from app.schemas.agent import Intent, TaskCandidate


class ChatRequest(BaseModel):
    sessionId: str
    userId: str = "default_user"
    message: str


class ChatResponse(BaseModel):
    message: str
    status: str = "success"
    intent: Intent = "unknown"
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    needsClarification: bool = False
    pendingAction: str | None = None
    candidates: list[TaskCandidate] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    contextUpdated: bool = False
