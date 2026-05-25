from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.log import AgentLog
from app.services.memory_service import MemoryService

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _parse_payload(message_text: str) -> dict[str, Any]:
    try:
        return json.loads(message_text)
    except Exception:
        return {}


@router.get("")
def list_sessions(
    user_id: str | None = Query(default=None, alias="userId"),
    db: Session = Depends(get_db),
):
    actor_filter = f"user:{user_id}" if user_id else None
    stmt = (
        select(
            AgentLog.session_id,
            func.min(AgentLog.created_at).label("created_at"),
            func.max(AgentLog.created_at).label("updated_at"),
            func.count(AgentLog.id).label("turn_count"),
        )
        .group_by(AgentLog.session_id)
        .order_by(func.max(AgentLog.created_at).desc())
    )
    if actor_filter:
        stmt = stmt.where(AgentLog.actor == actor_filter)

    rows = db.execute(stmt).all()
    sessions: list[dict[str, Any]] = []
    for row in rows:
        session_id = row.session_id
        preview_stmt = (
            select(AgentLog.message)
            .where(AgentLog.session_id == session_id)
            .order_by(AgentLog.created_at.asc())
            .limit(1)
        )
        preview_row = db.execute(preview_stmt).first()
        preview_text = ""
        if preview_row:
            payload = _parse_payload(preview_row.message)
            preview_text = str(payload.get("userMessage") or "").strip()
        sessions.append(
            {
                "sessionId": session_id,
                "createdAt": row.created_at.isoformat() if row.created_at else None,
                "updatedAt": row.updated_at.isoformat() if row.updated_at else None,
                "turnCount": int(row.turn_count or 0),
                "preview": preview_text[:90],
            }
        )
    return {"sessions": sessions}


@router.get("/{session_id}")
def get_session(session_id: str, db: Session = Depends(get_db)):
    stmt = (
        select(AgentLog)
        .where(AgentLog.session_id == session_id)
        .order_by(AgentLog.created_at.asc())
    )
    rows = list(db.scalars(stmt).all())
    if not rows:
        raise HTTPException(status_code=404, detail="Session not found")

    messages: list[dict[str, Any]] = []
    for row in rows:
        payload = _parse_payload(row.message)
        user_message = str(payload.get("userMessage") or "").strip()
        result = payload.get("result") or {}
        assistant_message = ""
        if isinstance(result, dict):
            assistant_message = str(result.get("message") or "").strip()
        ts = row.created_at.isoformat() if row.created_at else None
        if user_message:
            messages.append({"role": "user", "content": user_message, "ts": ts})
        if assistant_message:
            messages.append({"role": "assistant", "content": assistant_message, "ts": ts})

    return {
        "sessionId": session_id,
        "messages": messages,
        "createdAt": rows[0].created_at.isoformat() if rows[0].created_at else None,
        "updatedAt": rows[-1].created_at.isoformat() if rows[-1].created_at else None,
    }


@router.delete("/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db)):
    stmt = select(AgentLog).where(AgentLog.session_id == session_id)
    rows = list(db.scalars(stmt).all())
    for row in rows:
        db.delete(row)
    db.commit()
    MemoryService._session_memory.pop(session_id, None)
    return {"deleted": len(rows)}
