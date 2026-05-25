import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.log import AgentLog


class HistoryService:
    @staticmethod
    def append_action(
        db: Session,
        session_id: str,
        user_id: str,
        user_message: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        keep_last: int = 50,
    ) -> None:
        payload = {
            "userId": user_id,
            "userMessage": user_message,
            "result": result or {},
            "error": error,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        row = AgentLog(
            session_id=session_id,
            actor=f"user:{user_id}",
            message=json.dumps(payload, ensure_ascii=False, default=str),
        )
        db.add(row)
        db.commit()

        stmt = (
            select(AgentLog)
            .where(AgentLog.session_id == session_id, AgentLog.actor == f"user:{user_id}")
            .order_by(AgentLog.created_at.desc())
        )
        rows = list(db.scalars(stmt).all())
        if len(rows) <= keep_last:
            return
        for old in rows[keep_last:]:
            db.delete(old)
        db.commit()
