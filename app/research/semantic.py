"""Local Ollama paragraph embeddings and hybrid keyword/semantic retrieval."""
from __future__ import annotations

import hashlib
import threading
from typing import Any

import httpx
import numpy as np

from app import config

_INDEX_LOCK = threading.Lock()
_INDEX_STATE: dict[str, Any] = {"running": False, "error": None, "indexed": 0, "total": 0}
_BATCH_SIZE = 48
_MAX_EMBED_CHARS = 6000


class EmbeddingUnavailable(RuntimeError):
    pass


def embedding_model() -> str:
    return config.OLLAMA_EMBED_MODEL


def model_available() -> bool:
    try:
        response = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=4)
        response.raise_for_status()
        models = response.json().get("models", [])
        wanted = embedding_model()
        return any(
            name == wanted or name.split(":", 1)[0] == wanted
            for m in models
            for name in (m.get("name", ""), m.get("model", ""))
        )
    except (httpx.HTTPError, ValueError):
        return False


def _embed(texts: list[str], task: str) -> np.ndarray:
    prefix = "search_document: " if task == "document" else "search_query: "
    inputs = [prefix + text[:_MAX_EMBED_CHARS] for text in texts]
    try:
        response = httpx.post(
            f"{config.OLLAMA_URL}/api/embed",
            json={"model": embedding_model(), "input": inputs, "truncate": True},
            timeout=180,
        )
        response.raise_for_status()
        vectors = response.json().get("embeddings")
    except (httpx.HTTPError, ValueError) as exc:
        raise EmbeddingUnavailable(f"Local embedding model '{embedding_model()}' is unavailable.") from exc
    if not isinstance(vectors, list) or len(vectors) != len(inputs) or not vectors:
        raise EmbeddingUnavailable("Ollama returned an invalid embedding response.")
    matrix = np.asarray(vectors, dtype=np.float32)
    if matrix.ndim != 2 or not np.isfinite(matrix).all():
        raise EmbeddingUnavailable("Ollama returned invalid embedding vectors.")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)


def semantic_status(con) -> dict:
    total = con.execute("SELECT count(*) FROM paragraphs").fetchone()[0]
    indexed = con.execute(
        "SELECT count(*) FROM paragraph_embeddings WHERE model=?",
        (embedding_model(),),
    ).fetchone()[0]
    state = dict(_INDEX_STATE)
    return {
        **state,
        "model": embedding_model(),
        "model_available": model_available(),
        "indexed": indexed,
        "total": total,
        "ready": total > 0 and indexed == total,
    }


def index_paragraphs(con) -> int:
    """Embed missing/changed shared judgment paragraphs; never reads case files."""
    if not model_available():
        raise EmbeddingUnavailable(
            f"Install the local model with: ollama pull {embedding_model()}"
        )
    model = embedding_model()
    # SQLite does not ship sha256(), so remove stale rows by comparing hashes in Python.
    con.execute("DELETE FROM paragraph_embeddings WHERE model<>?", (model,))
    current = {
        (r["judgment_id"], r["para_no"]): hashlib.sha256(r["text"].encode("utf-8")).hexdigest()
        for r in con.execute("SELECT judgment_id, para_no, text FROM paragraphs")
    }
    existing = {
        (r["judgment_id"], r["para_no"]): r["text_hash"]
        for r in con.execute("SELECT judgment_id, para_no, text_hash FROM paragraph_embeddings WHERE model=?", (model,))
    }
    stale = [key for key, digest in existing.items() if current.get(key) != digest]
    if stale:
        con.executemany(
            "DELETE FROM paragraph_embeddings WHERE model=? AND judgment_id=? AND para_no=?",
            [(model, case_id, para_no) for case_id, para_no in stale],
        )
    rows = []
    for row in con.execute("SELECT judgment_id, para_no, text FROM paragraphs"):
        case_id, para_no, text = row
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if (case_id, para_no) not in existing or existing[(case_id, para_no)] != digest:
            rows.append((case_id, para_no, text, digest))
    _INDEX_STATE.update(running=True, error=None, indexed=len(existing) - len(stale), total=len(current))
    try:
        for offset in range(0, len(rows), _BATCH_SIZE):
            batch = rows[offset:offset + _BATCH_SIZE]
            vectors = _embed([row[2] for row in batch], "document")
            con.executemany(
                "INSERT OR REPLACE INTO paragraph_embeddings "
                "(judgment_id, para_no, model, text_hash, dimensions, vector) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (row[0], row[1], model, row[3], int(vectors.shape[1]), vectors[i].tobytes())
                    for i, row in enumerate(batch)
                ],
            )
            con.commit()
            _INDEX_STATE.update(indexed=min(len(existing) - len(stale) + offset + len(batch), len(current)), total=len(current))
    except Exception as exc:
        _INDEX_STATE.update(running=False, error=str(exc))
        raise
    _INDEX_STATE.update(running=False, error=None, indexed=len(current), total=len(current))
    return len(rows)


def start_indexing() -> bool:
    if not _INDEX_LOCK.acquire(blocking=False):
        return False

    def worker():
        from .db import connect
        try:
            con = connect()
            try:
                index_paragraphs(con)
            finally:
                con.close()
        except Exception as exc:
            _INDEX_STATE.update(running=False, error=str(exc))
        finally:
            _INDEX_LOCK.release()

    _INDEX_STATE.update(running=True, error=None)
    threading.Thread(target=worker, daemon=True, name="semantic-indexer").start()
    return True


def semantic_search(con, query: str, *, tag: str | None = None, court: str | None = None,
                    side: str | None = None, limit: int = 10, per_case: int = 3) -> list[dict]:
    model = embedding_model()
    if not con.execute("SELECT 1 FROM paragraph_embeddings WHERE model=? LIMIT 1", (model,)).fetchone():
        return []
    query_vector = _embed([query], "query")[0]
    clauses = ["e.model=?"]
    args: list = [model]
    if tag:
        clauses.append("(' ' || j.tags || ' ') LIKE ?")
        args.append(f"% {tag} %")
    if court:
        clauses.append("j.court LIKE ?")
        args.append(f"%{court}%")
    if side:
        clauses.append("j.side=?")
        args.append(side)
    rows = con.execute(
        "SELECT e.judgment_id, e.para_no, e.dimensions, e.vector, p.text, "
        "j.name, j.citation, j.citation_alt, j.court, j.date, j.side, j.tags, j.holding, "
        "j.verified, j.verified_by, j.verified_at, j.source_url "
        "FROM paragraph_embeddings e JOIN paragraphs p ON p.judgment_id=e.judgment_id AND p.para_no=e.para_no "
        "JOIN judgments j ON j.id=e.judgment_id WHERE " + " AND ".join(clauses), args
    ).fetchall()
    if not rows:
        return []
    dimensions = int(rows[0]["dimensions"])
    matrix = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32).reshape(len(rows), dimensions)
    scores = matrix @ query_vector
    top = np.argsort(scores)[::-1][:max(limit * per_case * 4, 30)]
    cases: dict[str, dict] = {}
    for idx in top:
        r = rows[int(idx)]
        case = cases.setdefault(r["judgment_id"], {
            "id": r["judgment_id"], "name": r["name"], "citation": r["citation"],
            "citation_alt": r["citation_alt"], "court": r["court"], "date": r["date"],
            "side": r["side"], "tags": r["tags"].split(), "holding": r["holding"],
            "verified": r["verified"], "verified_by": r["verified_by"],
            "verified_at": r["verified_at"], "source_url": r["source_url"],
            "score": float(scores[int(idx)]), "paragraphs": [], "match_type": "semantic",
        })
        if len(case["paragraphs"]) < per_case:
            text = r["text"]
            case["paragraphs"].append({"para_no": r["para_no"], "snippet": text[:300], "text": text[:1200]})
    return sorted(cases.values(), key=lambda x: (not x["verified"], -x["score"]))[:limit]


def hybrid_search(con, query: str, *, tag: str | None = None, court: str | None = None,
                  side: str | None = None, limit: int = 10, per_case: int = 3) -> list[dict]:
    from .search import search
    lexical = search(con, query, tag=tag, court=court, side=side, limit=limit, per_case=per_case)
    try:
        semantic = semantic_search(con, query, tag=tag, court=court, side=side, limit=limit, per_case=per_case)
    except EmbeddingUnavailable:
        semantic = []
    fused: dict[str, dict] = {}
    for rank, item in enumerate(lexical, 1):
        fused[item["id"]] = {**item, "match_type": "keyword", "rrf": 1 / (60 + rank)}
    for rank, item in enumerate(semantic, 1):
        current = fused.get(item["id"])
        if current is None:
            fused[item["id"]] = {**item, "rrf": 1 / (60 + rank)}
        else:
            current["rrf"] += 1 / (60 + rank)
            current["match_type"] = "keyword + semantic"
            para_by_no = {p["para_no"]: p for p in current["paragraphs"]}
            for paragraph in item["paragraphs"]:
                para_by_no.setdefault(paragraph["para_no"], paragraph)
            current["paragraphs"] = list(para_by_no.values())[:per_case]
    return sorted(fused.values(), key=lambda item: (-item["rrf"], not item["verified"]))[:limit]
