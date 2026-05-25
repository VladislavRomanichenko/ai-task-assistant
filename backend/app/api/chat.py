from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.graph import AgentRunner
from app.db import get_db
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.history_service import HistoryService

router = APIRouter(prefix="/api/chat", tags=["chat"])
runner = AgentRunner()


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: Session = Depends(get_db)):
    try:
        result = await runner.run(
            db=db,
            session_id=payload.sessionId,
            user_id=payload.userId,
            message=payload.message,
        )
        HistoryService.append_action(
            db=db,
            session_id=payload.sessionId,
            user_id=payload.userId,
            user_message=payload.message,
            result=result,
        )
        return ChatResponse(
            message=result.get("message", ""),
            status=result.get("status", "success"),
            intent=result.get("intent", "unknown"),
            tasks=result.get("tasks", []) or [],
            needsClarification=bool(result.get("needsClarification", False)),
            pendingAction=result.get("pendingAction"),
            candidates=result.get("candidates", []) or [],
            sources=result.get("sources", []) or [],
            contextUpdated=bool(result.get("contextUpdated", False)),
        )
    except Exception as exc:
        try:
            HistoryService.append_action(
                db=db,
                session_id=payload.sessionId,
                user_id=payload.userId,
                user_message=payload.message,
                error=str(exc),
            )
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Chat pipeline failed: {exc}") from exc
