"""Manual, time-based reminders to recheck official legal sources."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.accuracy import LEGAL_SOURCES, RULESET_ID
from app.research.db import connect

router = APIRouter(prefix="/api/accuracy")
REVIEW_INTERVAL_DAYS = 90
_SOURCE_IDS = {source["id"] for source in LEGAL_SOURCES}


class ReviewIn(BaseModel):
    source_ids: list[str] = Field(min_length=1)
    advocate: str = Field(min_length=2, max_length=120)
    notes: str = Field(default="", max_length=500)


@router.get("/law-sources")
def law_source_status():
    con = connect()
    try:
        latest = {
            row["source_id"]: dict(row)
            for row in con.execute(
                "SELECT r.source_id, r.reviewed_at, r.advocate FROM legal_source_reviews r "
                "JOIN (SELECT source_id, MAX(reviewed_at) AS reviewed_at FROM legal_source_reviews GROUP BY source_id) x "
                "ON x.source_id=r.source_id AND x.reviewed_at=r.reviewed_at"
            )
        }
    finally:
        con.close()
    today = date.today()
    sources = []
    for source in LEGAL_SOURCES:
        record = latest.get(source["id"])
        reviewed = None
        if record:
            try:
                reviewed = datetime.fromisoformat(record["reviewed_at"]).date()
            except ValueError:
                reviewed = None
        age_days = (today - reviewed).days if reviewed else None
        sources.append({
            **source,
            "reviewed_at": record["reviewed_at"] if record else None,
            "reviewed_by": record["advocate"] if record else None,
            "age_days": age_days,
            "due": age_days is None or age_days >= REVIEW_INTERVAL_DAYS,
        })
    return {
        "ruleset_id": RULESET_ID,
        "manual_review_only": True,
        "review_interval_days": REVIEW_INTERVAL_DAYS,
        "checked_as_of": today.isoformat(),
        "due_count": sum(1 for item in sources if item["due"]),
        "sources": sources,
    }


@router.post("/law-sources/review")
def record_law_source_review(body: ReviewIn):
    ids = list(dict.fromkeys(body.source_ids))
    unknown = set(ids) - _SOURCE_IDS
    if unknown:
        raise HTTPException(422, "Unknown source id(s): " + ", ".join(sorted(unknown)))
    reviewed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con = connect()
    try:
        con.executemany(
            "INSERT INTO legal_source_reviews(source_id,reviewed_at,advocate,notes) VALUES(?,?,?,?)",
            [(source_id, reviewed_at, body.advocate.strip(), body.notes.strip()) for source_id in ids],
        )
        con.commit()
    finally:
        con.close()
    return {"reviewed": ids, "reviewed_at": reviewed_at, "advocate": body.advocate.strip()}
