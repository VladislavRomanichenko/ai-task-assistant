from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.task import TaskCreate, TaskFilters, TaskOut, TaskPatch
from app.services.task_service import TaskService

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskOut])
def list_tasks(
    dateFrom: str | None = None,
    dateTo: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    overdue: bool | None = None,
    db: Session = Depends(get_db),
):
    service = TaskService(db)
    tasks = service.list(
        TaskFilters(
            dateFrom=dateFrom,
            dateTo=dateTo,
            status=status,
            priority=priority,
            tag=tag,
            overdue=overdue,
        )
    )
    return [
        TaskOut(
            id=t.id,
            title=t.title,
            deadline=t.deadline,
            priority=t.priority,
            tag=t.tag,
            status=t.status,
            createdAt=t.created_at,
            updatedAt=t.updated_at,
        )
        for t in tasks
    ]


@router.post("", response_model=TaskOut)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    t = TaskService(db).create(payload)
    return TaskOut(
        id=t.id,
        title=t.title,
        deadline=t.deadline,
        priority=t.priority,
        tag=t.tag,
        status=t.status,
        createdAt=t.created_at,
        updatedAt=t.updated_at,
    )


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: str, patch: TaskPatch, db: Session = Depends(get_db)):
    t = TaskService(db).update(task_id, patch)
    if not t:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskOut(
        id=t.id,
        title=t.title,
        deadline=t.deadline,
        priority=t.priority,
        tag=t.tag,
        status=t.status,
        createdAt=t.created_at,
        updatedAt=t.updated_at,
    )


@router.delete("/{task_id}")
def delete_task(task_id: str, db: Session = Depends(get_db)):
    ok = TaskService(db).delete(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "success"}
