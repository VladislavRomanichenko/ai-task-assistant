from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.schemas.agent import Intent


class AgentState(TypedDict, total=False):
    db: Session
    session_id: str
    user_id: str
    user_message: str

    nlu: dict[str, Any]
    intent: Intent
    entities: dict[str, Any]
    route: str
    nlu_confidence: float | None

    date_parse: dict[str, Any]
    date_resolution: dict[str, Any]

    target_resolution: dict[str, Any]

    task_command: dict[str, Any]
    task_result: dict[str, Any]

    planning_command: dict[str, Any]
    plan_result: dict[str, Any]

    knowledge_command: dict[str, Any]
    knowledge_result: Annotated[list[dict[str, Any]], operator.add]

    critic_result: dict[str, Any]

    post_task_route: str
    post_knowledge_route: str
    post_human_route: str

    final_response: dict[str, Any]
    assistant_message: str
    status: str
    needs_clarification: bool
    pending_action: str | None
    candidates: list[dict[str, Any]]
    sources: Annotated[list[dict[str, Any]], operator.add]
    tasks: Annotated[list[dict[str, Any]], operator.add]
    context_updated: bool
    graph_trace: Annotated[list[dict[str, Any]], operator.add]


class AgentStateModel(BaseModel):
    db: Any | None = None
    session_id: str | None = None
    user_id: str | None = None
    user_message: str | None = None

    nlu: dict[str, Any] = Field(default_factory=dict)
    intent: Intent | None = None
    entities: dict[str, Any] = Field(default_factory=dict)
    route: str | None = None
    nlu_confidence: float | None = None

    date_parse: dict[str, Any] = Field(default_factory=dict)
    date_resolution: dict[str, Any] = Field(default_factory=dict)

    target_resolution: dict[str, Any] = Field(default_factory=dict)

    task_command: dict[str, Any] = Field(default_factory=dict)
    task_result: dict[str, Any] = Field(default_factory=dict)

    planning_command: dict[str, Any] = Field(default_factory=dict)
    plan_result: dict[str, Any] = Field(default_factory=dict)

    knowledge_command: dict[str, Any] = Field(default_factory=dict)
    knowledge_result: list[dict[str, Any]] = Field(default_factory=list)

    critic_result: dict[str, Any] = Field(default_factory=dict)

    post_task_route: str | None = None
    post_knowledge_route: str | None = None
    post_human_route: str | None = None

    final_response: dict[str, Any] = Field(default_factory=dict)
    assistant_message: str | None = None
    status: str | None = None
    needs_clarification: bool = False
    pending_action: str | None = None
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    context_updated: bool = False
    graph_trace: list[dict[str, Any]] = Field(default_factory=list)


def validated_update(state: AgentState, update: dict[str, Any]) -> dict[str, Any]:
    """
    Функция собирает безопасный апдейт стейта через валидацию Pydantic моделью
    """
    base = dict(state)
    base.update(update)
    validated = AgentStateModel.model_validate(base)
    allowed = set(update.keys())
    payload = validated.model_dump()
    return {k: payload[k] for k in allowed if k in payload}
