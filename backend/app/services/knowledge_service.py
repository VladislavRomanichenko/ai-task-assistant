import hashlib
import json
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, PointStruct, VectorParams

from app.config import get_settings

try:
    from sentence_transformers import SentenceTransformer
except Exception:
    SentenceTransformer = None


class KnowledgeService:
    def __init__(self, kb_path: str = "knowledge_base"):
        self.settings = get_settings()
        self.kb_path = Path(kb_path)
        self.client = QdrantClient(host=self.settings.qdrant_host, port=self.settings.qdrant_port)
        self.collection = self.settings.qdrant_collection
        self.embed_model = self.settings.kb_embed_model
        self.embedding_model = SentenceTransformer(self.embed_model) if SentenceTransformer else None
        self.chunk_size = self.settings.kb_chunk_size
        self.state_file = Path(self.settings.sqlite_path).resolve().parent / "kb_ingest_state.json"

    def _ensure_collection(self, vector_size: int = 384):
        existing = [c.name for c in self.client.get_collections().collections]
        if self.collection not in existing:
            self.client.recreate_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
            )

    def _chunk_markdown(self, text: str, chunk_size: int) -> list[str]:
        chunks = []
        for part in text.split("\n\n"):
            part = part.strip()
            if not part:
                continue
            if len(part) <= chunk_size:
                chunks.append(part)
            else:
                for i in range(0, len(part), chunk_size):
                    chunks.append(part[i : i + chunk_size])
        return chunks

    def _load_ingest_state(self) -> dict:
        if not self.state_file.exists():
            return {}
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_ingest_state(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    def _kb_fingerprint(self) -> str:
        hasher = hashlib.sha1()
        for md_file in sorted(self.kb_path.glob("*.md")):
            hasher.update(md_file.name.encode("utf-8"))
            hasher.update(md_file.read_bytes())
        hasher.update(self.embed_model.encode("utf-8"))
        hasher.update(str(self.chunk_size).encode("utf-8"))
        return hasher.hexdigest()

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts or not self.embedding_model:
            return []
        return self.embedding_model.encode(texts).tolist()

    def _collection_has_points(self) -> bool:
        try:
            count_info = self.client.count(collection_name=self.collection, exact=False)
            return bool(getattr(count_info, "count", 0))
        except Exception:
            return False

    def ingest(self) -> int:
        if not self.kb_path.exists() or not self.embedding_model:
            return 0
        fingerprint = self._kb_fingerprint()
        state = self._load_ingest_state()
        if state.get("fingerprint") == fingerprint and self._collection_has_points():
            return 0

        points: list[PointStruct] = []
        for md_file in self.kb_path.glob("*.md"):
            content = md_file.read_text(encoding="utf-8")
            chunks = self._chunk_markdown(content, chunk_size=self.chunk_size)
            vectors = self._embed(chunks)
            if not vectors:
                continue
            self._ensure_collection(vector_size=len(vectors[0]))
            for idx, (chunk, vec) in enumerate(zip(chunks, vectors)):
                digest = hashlib.sha1(f"{md_file.name}:{idx}".encode()).hexdigest()[:16]
                points.append(
                    PointStruct(
                        id=int(digest, 16) % (2**31 - 1),
                        vector=vec,
                        payload={
                            "source": md_file.name,
                            "chunkIndex": idx,
                            "text": chunk,
                            "methodology": md_file.stem,
                        },
                    )
                )
        if points:
            self.client.upsert(collection_name=self.collection, points=points)
            self._save_ingest_state({"fingerprint": fingerprint, "points": len(points), "model": self.embed_model})
        return len(points)

    def search(self, query: str, top_k: int = 4, min_score: float = 0.25) -> list[dict]:
        vectors = self._embed([query])
        if not vectors:
            return []
        qvec = vectors[0]
        self._ensure_collection(vector_size=len(qvec))
        results = self.client.search(collection_name=self.collection, query_vector=qvec, limit=top_k)
        filtered = []
        for r in results:
            if r.score is not None and r.score < min_score:
                continue
            payload = dict(r.payload)
            payload["score"] = float(r.score) if r.score is not None else None
            filtered.append(payload)
        return filtered
