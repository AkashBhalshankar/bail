"""Research endpoints: search judgments, read a paragraph."""
from datetime import date

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.research.db import connect
from app.research.search import find_case, get_paragraph, search

router = APIRouter(prefix="/api/research")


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
        return {"results": search(con, q, tag=tag, court=court, side=side, limit=limit)}
    finally:
        con.close()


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
    holding: str | None = Field(default=None, max_length=300)  # the one-line proposition, in the advocate's words


@router.post("/verify")
def verify(body: VerifyIn):
    """The advocate marks an authority as checked against the official report, or undoes it."""
    if body.verified and not body.advocate.strip():
        raise HTTPException(422, "advocate name required to mark as verified")
    con = connect()
    try:
        if not con.execute("SELECT 1 FROM judgments WHERE id = ?", (body.id,)).fetchone():
            raise HTTPException(404, "unknown judgment")
        by = body.advocate.strip() if body.verified else None
        at = date.today().isoformat() if body.verified else None
        con.execute("UPDATE judgments SET verified=?, verified_by=?, verified_at=? WHERE id=?", (int(body.verified), by, at, body.id))
        if body.holding is not None:
            con.execute("UPDATE judgments SET holding=? WHERE id=?", (body.holding.strip(), body.id))
            con.execute("UPDATE judg_fts SET holding=? WHERE judgment_id=?", (body.holding.strip(), body.id))
        con.commit()
        r = con.execute("SELECT id, verified, verified_by, verified_at, holding FROM judgments WHERE id=?", (body.id,)).fetchone()
        return dict(r)
    finally:
        con.close()
