"""Drafting endpoints (template only, local). Real client data stays on this machine."""
from datetime import date

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.drafting.citation_guard import check_draft
from app.drafting.export_docx import note_docx, petition_docx
from app.drafting.generator import Facts, generate
from app.research.db import connect

router = APIRouter(prefix="/api/draft")

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class FactsIn(BaseModel):
    court_name: str = ""
    respondent: str = "THE STATE OF TELANGANA, rep. by its Public Prosecutor"
    petitioner_name: str = ""
    relation: str = ""
    age: int | None = None
    occupation: str = ""
    address: str = ""
    accused_no: str = "1"
    police_station: str = ""
    crime_no: str = ""
    crime_year: str = ""
    sections: str = ""
    arrested: bool = True
    arrest_date: date | None = None
    chargesheet_filed: bool = False
    bailable: bool = False
    before_magistrate: bool = False
    death_life_or_min_10yrs: bool = False
    substance: str | None = None
    grams: float | None = Field(default=None, ge=0)
    ndps_sections: list[str] = []
    earlier_bail: str = ""
    denies_allegations: bool = True
    no_antecedents: bool = True
    antecedents: str = ""
    fixed_residence: bool = True
    cooperating: bool = True
    s67_statement_only: bool = False
    trial_delay: bool = False
    s37_basis: str = ""
    extra_facts: str = ""


class GenerateIn(BaseModel):
    facts: FactsIn
    authority_ids: list[str] = []
    today: date | None = None


class CheckIn(BaseModel):
    text: str
    authority_ids: list[str] | None = None
    n_refs: int = 0
    n_prosecution_refs: int = 0


class DocxIn(BaseModel):
    part: str = Field(pattern="^(petition|note)$")
    draft: dict


@router.post("/generate")
def generate_draft(body: GenerateIn):
    con = connect()
    try:
        return generate(con, Facts(**body.facts.model_dump()), body.authority_ids, today=body.today)
    finally:
        con.close()


@router.post("/check")
def check(body: CheckIn):
    con = connect()
    try:
        r = check_draft(con, body.text, n_refs=body.n_refs, n_prosecution_refs=body.n_prosecution_refs,
                        allowed_ids=body.authority_ids)
    finally:
        con.close()
    return {"ok": r.ok, "issues": [i.__dict__ for i in r.issues]}


@router.post("/docx")
def docx(body: DocxIn):
    data = petition_docx(body.draft) if body.part == "petition" else note_docx(body.draft)
    return Response(data, media_type=DOCX, headers={"Content-Disposition": f'attachment; filename="{body.part}.docx"'})
