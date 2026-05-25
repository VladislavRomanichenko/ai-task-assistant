from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.task import TaskPatch


Intent = Literal[
    "create_task",
    "list_tasks",
    "update_task",
    "delete_task",
    "plan_day",
    "plan_week",
    "productivity_advice",
    "apply_methodology",
    "clarification_response",
    "unknown",
]


Route = Literal["task", "knowledge", "planning", "unknown"]


class TaskCandidate(BaseModel):
    id: str
    title: str
    deadline: str | None = None
    priority: str | None = None
    tag: str | None = None
    status: str | None = None


class TaskAgentCommand(BaseModel):
    action: Literal["create_task", "list_tasks", "update_task", "delete_task"]
    title: str | None = None
    priority: Literal["low", "medium", "high"] | None = None
    tag: str | None = None
    status: Literal["todo", "in_progress", "done"] | None = None
    task_id: str | None = None
    target_text: str | None = None
    target_position: int | None = None
    patch: TaskPatch | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class TaskAgentResult(BaseModel):
    status: Literal["success", "ambiguous", "not_found", "skipped", "error"]
    action: str | None = None
    task: dict[str, Any] | None = None
    task_id: str | None = None
    candidates: list[TaskCandidate] = Field(default_factory=list)
    reason: str | None = None


class PendingClarification(BaseModel):
    action: Literal["update_task", "delete_task", "create_task"]
    reason: str
    originalMessage: str
    candidates: list[TaskCandidate] = Field(default_factory=list)


class PlanningCommand(BaseModel):
    mode: Literal["day", "week", "methodology"]
    timeframe: str | None = None
    available_hours: int | None = None
    methodology: str | None = None
    task_filters: dict[str, Any] = Field(default_factory=dict)


class PlanningResult(BaseModel):
    mode: Literal["day", "week", "methodology"] | None = None
    focus: list[dict[str, Any]] = Field(default_factory=list)
    deferred: list[dict[str, Any]] = Field(default_factory=list)
    rationale: list[str] = Field(default_factory=list)
    methodology: str | None = None
    buckets: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class KnowledgeCommand(BaseModel):
    query: str
    methodology: str | None = None
    top_k: int = 5
    filters: dict[str, Any] = Field(default_factory=dict)


class KnowledgeChunk(BaseModel):
    source: str
    methodology: str | None = None
    text: str
    chunkIndex: int | None = None
    score: float | None = None


class DateParseResult(BaseModel):
    input: str | None = None
    resolved_datetime: str | None = None
    resolved_date_from: str | None = None
    resolved_date_to: str | None = None
    granularity: Literal["datetime", "date", "range", "unknown"] = "unknown"
    confidence: float = 0.0
    needs_clarification: bool = False


class TargetResolutionResult(BaseModel):
    status: Literal["resolved", "ambiguous", "not_found", "skipped"] = "skipped"
    task_id: str | None = None
    candidates: list[TaskCandidate] = Field(default_factory=list)
    reason: str | None = None


class NLUEntities(BaseModel):
    title: str | None = None
    date_phrase: str | None = None
    priority: Literal["low", "medium", "high"] | None = None
    tag: str | None = None
    methodology: str | None = None
    target_text: str | None = None
    target_position: int | None = None
    status: Literal["todo", "in_progress", "done"] | None = None
    timeframe: Literal["today", "tomorrow", "this_week", "next_week", "overdue"] | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    available_hours: int | None = None


class NLUExtraction(BaseModel):
    intent: Intent
    route: Route | None = None
    needs_clarification: bool = False
    confidence: float | None = None
    entities: NLUEntities = Field(default_factory=NLUEntities)


class FinalResponse(BaseModel):
    message: str = ""
    status: Literal[
        "success",
        "needs_clarification",
        "not_found",
        "knowledge_without_context",
        "unknown",
    ] = "success"
    intent: Intent = "unknown"
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    candidates: list[TaskCandidate] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    needs_user_input: bool = False
    pending_action: str | None = None
