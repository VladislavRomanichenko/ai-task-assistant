from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from langchain_core.tools import tool
from sqlalchemy.orm import Session

from app.services.knowledge_service import KnowledgeService
from app.services.task_service import TaskService

_current_db: ContextVar[Session | None] = ContextVar("_current_db", default=None)


def set_current_db(db: Session) -> Any:
    """
    Функция кладёт сессию БД в контекст текущего запроса
    """
    return _current_db.set(db)


def reset_current_db(token: Any) -> None:
    """
    Функция возвращает контекст БД к прежнему значению
    """
    _current_db.reset(token)


def get_current_db() -> Session | None:
    """
    Функция отдаёт текущую сессию БД из контекста
    """
    return _current_db.get()


@tool("search_tasks_tool")
def search_tasks_tool(query: str) -> dict[str, Any]:
    """
    Функция ищет задачи по подстроке в названии
    """
    db = _current_db.get()
    if db is None:
        return {"candidates": []}
    service = TaskService(db)
    rows = service.search_by_text(query)
    candidates = [
        {
            "id": t.id,
            "title": t.title,
            "deadline": t.deadline,
            "priority": t.priority,
            "tag": t.tag,
            "status": t.status,
        }
        for t in rows
    ]
    return {"candidates": candidates}


@tool("retrieve_knowledge_tool")
def retrieve_knowledge_tool(query: str, top_k: int = 5) -> dict[str, Any]:
    """
    Функция достаёт релевантные фрагменты из локальной базы знаний для запроса
    """
    chunks = KnowledgeService("knowledge_base").search(query, top_k=top_k)
    sources = [
        {
            "source": c.get("source"),
            "methodology": c.get("methodology"),
            "score": c.get("score"),
        }
        for c in chunks
    ]
    return {"chunks": chunks, "sources": sources}
