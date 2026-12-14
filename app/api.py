"""FastAPI app. Local server for the bail assistant."""
from datetime import date

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.bail.default_bail import days_left, deadline, default_bail_days
from app.case_api import router as case_router
from app.mask_api import router as mask_router
from app.draft_api import router as draft_router
from app.research_api import router as research_router
from app.bail.rules import NDPS_QUANTITY, categorize, decide_route, s37_applies

app = FastAPI(title="Advocate Bail Assistant")
app.include_router(mask_router)
app.include_router(case_router)
app.include_router(research_router)
app.include_router(draft_router)


class CaseIn(BaseModel):
    bailable: bool = False
    arrested: bool = True
    chargesheet_filed: bool = False
    arrest_date: date | None = None
    before_magistrate: bool = False
    # NDPS (optional)
    substance: str | None = None
    grams: float | None = Field(default=None, ge=0)
    ndps_sections: list[str] = []
    # non-NDPS
    death_life_or_min_10yrs: bool = False


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/substances")
def substances():
    return {k: {"small": s, "commercial": c} for k, (s, c) in NDPS_QUANTITY.items()}


@app.post("/api/bail/route")
def bail_route(case: CaseIn, today: date | None = None):
    today = today or date.today()
    category = None
    if case.substance is not None:
        if case.grams is None:
            raise HTTPException(422, "grams required with substance")
        try:
            category = categorize(case.substance, case.grams)
        except ValueError as e:
            raise HTTPException(422, str(e))

    limit = default_bail_days(
        ndps_category=category, death_life_or_min_10yrs=case.death_life_or_min_10yrs
    )
    custody = (today - case.arrest_date).days if case.arrest_date and case.arrested else 0
    info = decide_route(
        bailable=case.bailable,
        arrested=case.arrested,
        chargesheet_filed=case.chargesheet_filed,
        days_in_custody=custody,
        default_limit=limit,
        before_magistrate=case.before_magistrate,
    )
    out = {
        "route": info.route,
        "bnss": info.bnss,
        "crpc": info.crpc,
        "label": info.label,
        "category": category,
        "s37": s37_applies(category, set(case.ndps_sections)),
        "default_bail_limit_days": limit,
        "days_in_custody": custody,
    }
    if case.arrest_date and case.arrested and not case.chargesheet_filed:
        out["default_bail_deadline"] = deadline(case.arrest_date, limit)
        out["default_bail_days_left"] = days_left(case.arrest_date, limit, today)
    return out
