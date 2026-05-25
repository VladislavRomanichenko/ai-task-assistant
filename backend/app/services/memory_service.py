import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.memory import UserPreference
from app.schemas.agent import PendingClarification, TaskCandidate


@dataclass
class ShortTermMemory:
    session_id: str
    last_intent: str | None = None
    last_shown_tasks: list[dict[str, Any]] = field(default_factory=list)
    last_created_task_id: str | None = None
    last_created_task_title: str | None = None
    last_filters: dict[str, Any] | None = None
    pending_clarification: PendingClarification | None = None
    recent_messages: list[dict[str, str]] = field(default_factory=list)
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class MemoryService:
    _session_memory: dict[str, ShortTermMemory] = {}

    @classmethod
    def get_short_term(cls, session_id: str) -> ShortTermMemory:
        if session_id not in cls._session_memory:
            cls._session_memory[session_id] = ShortTermMemory(session_id=session_id)
        return cls._session_memory[session_id]

    @classmethod
    def save_short_term(cls, memory: ShortTermMemory) -> None:
        memory.updated_at = datetime.now(timezone.utc).isoformat()
        cls._session_memory[memory.session_id] = memory

    @staticmethod
    def set_pending_clarification(
        memory: ShortTermMemory,
        action: str,
        reason: str,
        original_message: str,
        candidates: list[dict[str, Any]],
    ) -> None:
        memory.pending_clarification = PendingClarification(
            action=action,
            reason=reason,
            originalMessage=original_message,
            candidates=[TaskCandidate(**c) for c in candidates],
        )

    @staticmethod
    def clear_pending_clarification(memory: ShortTermMemory) -> None:
        memory.pending_clarification = None

    @staticmethod
    def get_long_term(db: Session, user_id: str) -> dict[str, Any]:
        row = db.get(UserPreference, user_id)
        if not row:
            return {
                "userId": user_id,
                "planningPreferences": {},
                "taskPreferences": {},
            }
        return {
            "userId": row.user_id,
            "planningPreferences": json.loads(row.planning_preferences_json or "{}"),
            "taskPreferences": json.loads(row.task_preferences_json or "{}"),
        }

    @staticmethod
    def save_long_term(db: Session, user_id: str, planning: dict[str, Any], task: dict[str, Any]) -> None:
        row = db.get(UserPreference, user_id)
        if not row:
            row = UserPreference(user_id=user_id)
        row.planning_preferences_json = json.dumps(planning, ensure_ascii=False)
        row.task_preferences_json = json.dumps(task, ensure_ascii=False)
        db.add(row)
        db.commit()
