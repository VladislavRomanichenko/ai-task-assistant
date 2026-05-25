from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.task import Task
from app.schemas.task import TaskCreate, TaskFilters, TaskPatch


class TaskService:
    def __init__(self, db: Session):
        self.db = db

    def create(self, payload: TaskCreate) -> Task:
        task = Task(
            title=payload.title,
            deadline=payload.deadline,
            priority=payload.priority,
            tag=payload.tag,
            status=payload.status,
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task

    def list(self, filters: TaskFilters | None = None) -> list[Task]:
        stmt = select(Task)
        filters = filters or TaskFilters()

        if filters.status:
            if filters.status == "not_done":
                stmt = stmt.where(Task.status != "done")
            else:
                stmt = stmt.where(Task.status == filters.status)
        if filters.priority:
            stmt = stmt.where(Task.priority == filters.priority)
        if filters.tag:
            stmt = stmt.where(Task.tag == filters.tag)
        if filters.dateFrom:
            stmt = stmt.where(or_(Task.deadline.is_(None), Task.deadline >= filters.dateFrom))
        if filters.dateTo:
            stmt = stmt.where(or_(Task.deadline.is_(None), Task.deadline <= filters.dateTo))
        if filters.overdue:
            now_iso = datetime.now(timezone.utc).isoformat()
            stmt = stmt.where(Task.deadline.is_not(None), Task.deadline < now_iso, Task.status != "done")

        stmt = stmt.order_by(Task.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def get(self, task_id: str) -> Task | None:
        return self.db.get(Task, task_id)

    def update(self, task_id: str, patch: TaskPatch) -> Task | None:
        task = self.get(task_id)
        if not task:
            return None
        for field, value in patch.model_dump(exclude_none=True).items():
            setattr(task, field, value)
        task.updated_at = datetime.now(timezone.utc)
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task

    def delete(self, task_id: str) -> bool:
        task = self.get(task_id)
        if not task:
            return False
        self.db.delete(task)
        self.db.commit()
        return True

    def search_by_text(self, query: str) -> list[Task]:
        stmt = select(Task).where(Task.title.ilike(f"%{query}%")).order_by(Task.created_at.desc())
        return list(self.db.scalars(stmt).all())
