from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse

from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
KB_ROOT = Path("knowledge_base")


@router.get("/search")
def search_knowledge(q: str = Query(..., min_length=2), top_k: int = 4):
    service = KnowledgeService("knowledge_base")
    return {"query": q, "results": service.search(q, top_k=top_k)}


@router.get("/files")
def list_files():
    if not KB_ROOT.exists():
        return {"files": []}
    files = [
        {"name": p.name, "stem": p.stem, "size": p.stat().st_size}
        for p in sorted(KB_ROOT.glob("*.md"))
    ]
    return {"files": files}


@router.get("/files/{filename}", response_class=PlainTextResponse)
def get_file(filename: str):
    safe_name = Path(filename).name
    if not safe_name.endswith(".md"):
        raise HTTPException(status_code=400, detail="Only .md files are supported")
    file_path = KB_ROOT / safe_name
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        file_path.resolve().relative_to(KB_ROOT.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid path")
    return file_path.read_text(encoding="utf-8")
