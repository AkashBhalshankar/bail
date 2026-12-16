"""Drafting endpoints (template only, local). Real client data stays on this machine."""
from datetime import date
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.drafting.citation_guard import check_draft
from app.accuracy import valid_ndps_extension
from app.drafting.export_docx import note_docx, petition_docx
from app.drafting.generator import Facts, generate
from app.mask_api import _vault_path
from app.masking.unmasker import unmask
from app.masking.vault import Vault, WrongPassword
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
    arrested: bool | None = None
    arrest_date: date | None = None
    chargesheet_filed: bool | None = None
    bailable: bool | None = None
    before_magistrate: bool | None = None
    death_life_or_min_10yrs: bool | None = None
    extension_granted: bool | None = None
    extended_deadline: date | None = None
    substance: str | None = None
    grams: float | None = Field(default=None, ge=0)
    ndps_sections: list[str] = []
    earlier_bail: str = ""
    denies_allegations: bool = False
    no_antecedents: bool = False
    antecedents: str = ""
    fixed_residence: bool = False
    cooperating: bool = False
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
    case_id: str | None = None  # with password: put real values back from the vault
    password: str | None = None


def _unmask_all(obj, vault, unknown: set):
    if isinstance(obj, str):
        r = unmask(obj, vault, strict=True)
        unknown.update(r.unknown_tokens)
        return r.text
    if isinstance(obj, list):
        return [_unmask_all(x, vault, unknown) for x in obj]
    if isinstance(obj, dict):
        return {k: _unmask_all(v, vault, unknown) for k, v in obj.items()}
    return obj


@router.post("/generate")
def generate_draft(body: GenerateIn):
    f = Facts(**body.facts.model_dump())
    f.ndps_sections = sorted({n for s in f.ndps_sections for n in re.findall(r"\b\d{1,2}[A-Z]?\b", str(s).upper())})
    is_ndps = bool(f.substance or f.ndps_sections)
    route_bailable = False if is_ndps else f.bailable
    missing = []
    if not f.sections.strip():
        missing.append("charged sections")
    if f.arrested is None:
        missing.append("arrest status")
    if f.arrested is True:
        if f.chargesheet_filed is None:
            missing.append("charge-sheet status")
        if not f.arrest_date:
            missing.append("arrest date")
        if not is_ndps and route_bailable is None:
            missing.append("bailability from the charged sections")
        if not is_ndps and route_bailable is False and f.before_magistrate is None:
            missing.append("court/forum")
        if not is_ndps and route_bailable is False and f.chargesheet_filed is False and f.death_life_or_min_10yrs is None:
            missing.append("maximum sentence/minimum term")
    if is_ndps and (not f.substance or f.grams is None):
        missing.append("NDPS substance and seized quantity")
    if is_ndps and f.substance and f.grams is not None:
        try:
            from app.bail.rules import categorize
            categorize(f.substance, f.grams)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    special_180_section = bool(set(f.ndps_sections) & {"19", "24", "27A"})
    if is_ndps and f.arrested and f.chargesheet_filed is False and f.substance and f.grams is not None:
        try:
            from app.bail.rules import Category, categorize
            commercial = categorize(f.substance, f.grams) == Category.COMMERCIAL
        except ValueError:
            commercial = False
        today = body.today or date.today()
        base_deadline = date.fromordinal(f.arrest_date.toordinal() + 180) if f.arrest_date else None
        if commercial or special_180_section:
            if base_deadline and today > base_deadline and f.extension_granted is None:
                missing.append("whether a court-approved NDPS investigation extension exists")
            if f.extension_granted is True and f.extended_deadline is None:
                missing.append("extended deadline from the court order")
            elif f.extension_granted is True and f.extended_deadline and f.arrest_date and not valid_ndps_extension(f.arrest_date, f.extended_deadline):
                missing.append("a valid court-ordered deadline after 180 days and within one year")
            if f.extension_granted is False and f.extended_deadline:
                missing.append("remove the extended date or confirm the extension order")
    if missing:
        raise HTTPException(422, "Confirm before drafting: " + "; ".join(missing))
    f.bailable = route_bailable
    if is_ndps:
        f.before_magistrate = False
    con = connect()
    try:
        return generate(con, f, body.authority_ids, today=body.today)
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
    draft, unknown = body.draft, set()
    petition = draft.get("petition", [])
    note = draft.get("note", [])
    objections = draft.get("objections", [])
    authorities = draft.get("authorities", [])
    prosecution = draft.get("prosecution_authorities", [])
    if not all(isinstance(x, list) for x in (petition, note, objections, authorities, prosecution)):
        raise HTTPException(422, "Draft data is incomplete; regenerate and review it before export.")
    text = "\n".join(
        [str(b.get("text", "")) for b in [*petition, *note] if isinstance(b, dict)]
        + [f"{o.get('objection', '')} {o.get('reply', '')}" for o in objections if isinstance(o, dict)]
    )
    try:
        ids = list(dict.fromkeys([a.get("id") for a in [*authorities, *prosecution] if isinstance(a, dict) and a.get("id")]))
        n_refs = max((int(a.get("n", 0)) for a in authorities if isinstance(a, dict)), default=0)
        con = connect()
        try:
            guard = check_draft(con, text, n_refs=n_refs, n_prosecution_refs=len(prosecution), allowed_ids=ids)
        finally:
            con.close()
    except (TypeError, ValueError):
        raise HTTPException(422, "Draft data is incomplete; regenerate and review it before export.")
    if not guard.ok:
        raise HTTPException(422, "Export blocked: resolve citation/source issues first. " + "; ".join(i.kind for i in guard.issues))
    if body.case_id:
        if not body.password:
            raise HTTPException(422, "password needed to unmask")
        path = _vault_path(body.case_id)
        if not path.exists():
            raise HTTPException(404, "no vault for this case")
        try:
            vault = Vault.load(path, body.password)
        except WrongPassword:
            raise HTTPException(403, "wrong password")
        draft = _unmask_all(draft, vault, unknown)
    data = petition_docx(draft) if body.part == "petition" else note_docx(draft)
    headers = {"Content-Disposition": f'attachment; filename="{body.part}.docx"',
               "X-Unknown-Tokens": ",".join(sorted(unknown)),
               "Access-Control-Expose-Headers": "X-Unknown-Tokens"}
    return Response(data, media_type=DOCX, headers=headers)
