"""Research endpoints: search judgments, read a paragraph."""
from datetime import date
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app import config
from app.research.db import connect
from app.research.search import find_case, get_paragraph
from app.research.semantic import hybrid_search, semantic_status, start_indexing

router = APIRouter(prefix="/api/research")
_REQUIRED_SCOPE = {"citation", "holding", "paragraphs"}


def _official_report_url(url: str | None) -> bool:
    try:
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme == "https" and (
            host == "indiacode.nic.in" or host.endswith(".nic.in") or host.endswith(".gov.in")
        )
    except ValueError:
        return False


@router.get("/search")
def search_judgments(
    q: str = Query(min_length=2),
    tag: str | None = None,
    court: str | None = None,
    side: str | None = None,
    limit: int = Query(10, ge=1, le=50),
):
    con = connect()
    try:
        return {"results": hybrid_search(con, q, tag=tag, court=court, side=side, limit=limit)}
    finally:
        con.close()


@router.get("/semantic/status")
def semantic_index_status():
    con = connect()
    try:
        return semantic_status(con)
    finally:
        con.close()


@router.post("/semantic/index", status_code=202)
def build_semantic_index():
    if not start_indexing():
        raise HTTPException(409, "Semantic indexing is already running.")
    return {"started": True, "model": config.OLLAMA_EMBED_MODEL}


@router.get("/case")
def case(name: str = Query(min_length=2)):
    con = connect()
    try:
        return {"results": find_case(con, name)}
    finally:
        con.close()


@router.get("/paragraph/{judgment_id}/{para_no}")
def paragraph(judgment_id: str, para_no: int):
    con = connect()
    try:
        text = get_paragraph(con, judgment_id, para_no)
    finally:
        con.close()
    if text is None:
        raise HTTPException(404, "paragraph not found")
    return {"judgment_id": judgment_id, "para_no": para_no, "text": text}


class VerifyIn(BaseModel):
    id: str
    verified: bool
    advocate: str = ""  # who checked it against the official report
    verification_url: str | None = None
    verified_scope: list[str] = Field(default_factory=lambda: ["citation", "holding", "paragraphs"])
    holding: str | None = Field(default=None, max_length=300)  # the one-line proposition, in the advocate's words


@router.post("/verify")
def verify(body: VerifyIn):
    """The advocate marks an authority as checked against the official report, or undoes it."""
    if body.verified and not body.advocate.strip():
        raise HTTPException(422, "advocate name required to mark as verified")
    if body.verified and not _official_report_url(body.verification_url):
        raise HTTPException(422, "an HTTPS report link from an official .gov.in or .nic.in source is required")
    if set(body.verified_scope) - {"citation", "holding", "paragraphs", "court", "date"}:
        raise HTTPException(422, "unknown verification scope")
    if body.verified and not _REQUIRED_SCOPE <= set(body.verified_scope):
        raise HTTPException(422, "verification must cover the citation, holding, and relied-on paragraphs")
    con = connect()
    try:
        if not con.execute("SELECT 1 FROM judgments WHERE id = ?", (body.id,)).fetchone():
            raise HTTPException(404, "unknown judgment")
        by = body.advocate.strip() if body.verified else None
        at = date.today().isoformat() if body.verified else None
        url = body.verification_url.strip() if body.verified and body.verification_url else None
        scope = " ".join(sorted(set(body.verified_scope))) if body.verified else ""
        con.execute("UPDATE judgments SET verified=?, verified_by=?, verified_at=?, verification_url=?, verified_scope=? WHERE id=?",
                    (int(body.verified), by, at, url, scope, body.id))
        if body.holding is not None:
            con.execute("UPDATE judgments SET holding=? WHERE id=?", (body.holding.strip(), body.id))
            con.execute("UPDATE judg_fts SET holding=? WHERE judgment_id=?", (body.holding.strip(), body.id))
        con.commit()
        r = con.execute("SELECT id, verified, verified_by, verified_at, verification_url, verified_scope, holding FROM judgments WHERE id=?", (body.id,)).fetchone()
        return dict(r)
    finally:
        con.close()
