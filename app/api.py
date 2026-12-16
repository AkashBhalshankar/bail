"""FastAPI app. Local server for the bail assistant."""
from datetime import date
import re

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.bail.default_bail import days_left, deadline, default_bail_days
from app.case_api import router as case_router
from app.mask_api import router as mask_router
from app.draft_api import router as draft_router
from app.research_api import router as research_router
from app.agents import router as agents_router
from app.bail.rules import Category, NDPS_QUANTITY, categorize, decide_route, s37_applies
from app.accuracy import review_status, rules_metadata, valid_ndps_extension
from app.accuracy_api import router as accuracy_router

app = FastAPI(title="Advocate Bail Assistant")
app.include_router(mask_router)
app.include_router(case_router)
app.include_router(research_router)
app.include_router(draft_router)
app.include_router(agents_router)
app.include_router(accuracy_router)


class CaseIn(BaseModel):
    bailable: bool | None = None
    arrested: bool | None = None
    chargesheet_filed: bool | None = None
    arrest_date: date | None = None
    before_magistrate: bool | None = None
    # NDPS (optional)
    substance: str | None = None
    grams: float | None = Field(default=None, ge=0)
    ndps_sections: list[str] = []
    # non-NDPS
    death_life_or_min_10yrs: bool | None = None
    extension_granted: bool | None = None
    extended_deadline: date | None = None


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

    # NDPS offences are non-bailable; do not infer Section 37 is inapplicable
    # when quantity evidence is missing.
    ndps_sections = {n for s in case.ndps_sections for n in re.findall(r"\b\d{1,2}[A-Z]?\b", s.upper())}
    ndps_case = case.substance is not None or bool(ndps_sections)
    bailable = False if ndps_case else case.bailable

    conflicts = []
    if case.arrested and case.arrest_date and case.arrest_date > today:
        conflicts.append("Arrest date is after the calculation date.")
    missing = []
    if case.arrested is None:
        missing.append("arrested status")
    if bailable is None and case.arrested is not False:
        missing.append("offence bailability from the charged sections")
    if case.arrested is True and bailable is not True:
        if case.chargesheet_filed is None:
            missing.append("charge-sheet status")
        if not ndps_case and case.before_magistrate is None:
            missing.append("court/forum")
        if case.chargesheet_filed is False and case.arrest_date is None:
            missing.append("arrest date")
        if case.chargesheet_filed is False and not ndps_case and case.death_life_or_min_10yrs is None:
            missing.append("maximum sentence/minimum term")
        special_180_section = bool(ndps_sections & {"19", "24", "27A"})
        if case.chargesheet_filed is False and ndps_case and category is None and not special_180_section:
            missing.append("substance and seized quantity")
        extended_period_case = category == Category.COMMERCIAL or special_180_section
        if case.chargesheet_filed is False and extended_period_case and case.arrest_date:
            base_deadline = date.fromordinal(case.arrest_date.toordinal() + 180)
            if today > base_deadline and case.extension_granted is None:
                missing.append("whether a court-approved investigation extension exists")
            if case.extension_granted is True and case.extended_deadline is None:
                missing.append("extended deadline stated in the court order")
            if case.extension_granted is True and case.extended_deadline and not valid_ndps_extension(case.arrest_date, case.extended_deadline):
                conflicts.append("Extended deadline must be after 180 days and no later than one year from arrest; check the court order.")
            if case.extension_granted is False and case.extended_deadline:
                conflicts.append("An extended deadline was entered while extension status is marked No.")
    if missing or conflicts:
        return {
            "route": None,
            "bailable": bailable,
            "is_ndps": ndps_case,
            "category": category,
            "s37": True if s37_applies(category, ndps_sections) else None if ndps_case and category is None else False,
            "s37_status": "applies" if s37_applies(category, ndps_sections) else "needs_review" if ndps_case and category is None else "not_triggered" if ndps_case else None,
            **review_status(missing, conflicts),
            "accuracy": rules_metadata(today),
        }

    extended_limit = None
    if (category == Category.COMMERCIAL or ndps_sections & {"19", "24", "27A"}) and case.extension_granted and case.extended_deadline and case.arrest_date:
        extended_limit = (case.extended_deadline - case.arrest_date).days
    limit = default_bail_days(
        ndps_category=category, ndps_sections=ndps_sections,
        death_life_or_min_10yrs=bool(case.death_life_or_min_10yrs)
    )
    if extended_limit:
        limit = max(limit, extended_limit)
    custody = (today - case.arrest_date).days if case.arrest_date and case.arrested else None
    info = decide_route(
        bailable=bailable,
        arrested=case.arrested,
        chargesheet_filed=bool(case.chargesheet_filed),
        days_in_custody=custody or 0,
        default_limit=limit,
        before_magistrate=bool(case.before_magistrate),
    )
    s37 = s37_applies(category, ndps_sections)
    s37_status = "applies" if s37 else "needs_review" if ndps_case and category is None else "not_triggered" if ndps_case else None
    out = {
        "route": info.route,
        "bailable": bailable,
        "bnss": info.bnss,
        "crpc": info.crpc,
        "label": info.label,
        "category": category,
        "is_ndps": ndps_case,
        "s37": s37,
        "s37_status": s37_status,
        "default_bail_limit_days": limit,
        "days_in_custody": custody,
        "arrested": case.arrested,
        "arrest_date": case.arrest_date.isoformat() if case.arrest_date else None,
        "chargesheet_filed": case.chargesheet_filed,
        "extension_granted": case.extension_granted,
        "extended_deadline": case.extended_deadline.isoformat() if case.extended_deadline else None,
        **review_status([]),
        "accuracy": rules_metadata(today),
    }
    if case.arrest_date and case.arrested and not case.chargesheet_filed:
        out["default_bail_deadline"] = deadline(case.arrest_date, limit)
        out["default_bail_days_left"] = days_left(case.arrest_date, limit, today)
    return out
