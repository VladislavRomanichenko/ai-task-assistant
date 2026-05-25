from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.knowledge import router as knowledge_router
from app.api.sessions import router as sessions_router
from app.api.tasks import router as tasks_router
from app.db import Base, engine
from app.models import log, memory, task
from app.services.knowledge_service import KnowledgeService

app = FastAPI(title="AI Task Manager Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    Path("data").mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    try:
        KnowledgeService("knowledge_base").ingest()
    except Exception:
        pass


@app.get("/health")
def health():
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"code": "validation_error", "message": "Проверьте корректность входных данных."},
    )


@app.exception_handler(Exception)
async def internal_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"code": "internal_error", "message": "Внутренняя ошибка сервиса. Повторите попытку позже."},
    )


app.include_router(chat_router)
app.include_router(tasks_router)
app.include_router(knowledge_router)
app.include_router(sessions_router)
