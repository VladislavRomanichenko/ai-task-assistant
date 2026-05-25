from datetime import datetime
from typing import Literal

from pydantic import BaseModel

TaskStatus = Literal["todo", "in_progress", "done"]
TaskPriority = Literal["low", "medium", "high"]


class TaskBase(BaseModel):
    title: str
    deadline: str | None = None
    priority: TaskPriority = "medium"
    tag: str | None = None
    status: TaskStatus = "todo"


class TaskCreate(TaskBase):
    pass


class TaskPatch(BaseModel):
    title: str | None = None
    deadline: str | None = None
    priority: TaskPriority | None = None
    tag: str | None = None
    status: TaskStatus | None = None


class TaskOut(TaskBase):
    id: str
    createdAt: datetime
    updatedAt: datetime

    class Config:
        from_attributes = True


class TaskFilters(BaseModel):
    dateFrom: str | None = None
    dateTo: str | None = None
    status: TaskStatus | Literal["not_done"] | None = None
    priority: TaskPriority | None = None
    tag: str | None = None
    overdue: bool | None = None
