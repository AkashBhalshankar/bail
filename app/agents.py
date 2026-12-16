"""Local Ollama case analysis grounded in the masked file and local judgment library."""
import json
import hashlib
import re
from datetime import date, datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.accuracy import rules_metadata, valid_ndps_extension
from app.bail.default_bail import default_bail_days
from app.bail.rules import Category, categorize, decide_route, s37_applies
from app.mask_api import _vault_path
from app.case_api import append_case_audit
from app.masking.leak_check import leak_check
from app.masking.vault import Vault, WrongPassword
from app.research.db import connect
from app.research.search import get_paragraph
from app.research.semantic import hybrid_search

router = APIRouter(prefix="/api/agents")

_ISSUES = {
    "general_bail": "bail not punishment liberty pre-trial detention conditions",
    "ndps_s37": "section 37 NDPS twin conditions reasonable grounds bail",
    "ndps_s67": "section 67 NDPS statement confession admissible bail",
    "prolonged_custody": "prolonged incarceration custody article 21 speedy trial bail",
    "default_bail": "default statutory bail charge sheet statutory period",
    "arrest_procedure": "arrest safeguards necessity arrest bail",
    "investigation_pending": "investigation pending charge sheet not filed bail custody not required",
    "parity": "parity co-accused bail similar role",
}
_MAX_ANALYSIS_CHARS = 12000


class AnalyzeIn(BaseModel):
    case_id: str
    password: str = Field(min_length=1)
    masked_text: str = Field(min_length=1)
    facts: dict = Field(default_factory=dict)


def _ollama(path: str, payload: dict | None = None):
    try:
        if payload is None:
            response = httpx.get(f"{config.OLLAMA_URL}{path}", timeout=5)
        else:
            response = httpx.post(f"{config.OLLAMA_URL}{path}", json=payload, timeout=240)
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        raise HTTPException(504, "Local model took too long. Try again or select a smaller Ollama model.")
    except httpx.HTTPError:
        raise HTTPException(503, "Ollama is unavailable. Start Ollama and make sure the selected model is installed.")


def _chat(system: str, prompt: str, max_tokens: int = 1024, step: str = "agent") -> dict:
    data = _ollama("/api/chat", {
        "model": config.OLLAMA_MODEL,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_ctx": 4096, "num_predict": max_tokens},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    })
    content = data.get("message", {}).get("content", "")
    if data.get("done_reason") == "length":
        raise HTTPException(502, f"The local {step} response reached its output limit. Retry with a smaller document or a model that follows the requested format.")
    try:
        parsed = json.loads(content)
    except (TypeError, ValueError):
        raise HTTPException(502, "The local model returned an unreadable response. Please retry.")
    if not isinstance(parsed, dict):
        raise HTTPException(502, "The local model returned an invalid response. Please retry.")
    return parsed


@router.get("/status")
def status():
    try:
        models = _ollama("/api/tags").get("models", [])
    except HTTPException as exc:
        if exc.status_code == 503:
            return {"ready": False, "model": config.OLLAMA_MODEL, "message": "Ollama is not running."}
        raise
    available = any(m.get("name") == config.OLLAMA_MODEL or m.get("model") == config.OLLAMA_MODEL for m in models)
    return {
        "ready": available,
        "model": config.OLLAMA_MODEL,
        "message": "Ready on this computer." if available else "Selected model is not installed in Ollama.",
    }


def _authorities(issue_ids: list[str]) -> list[dict]:
    con = connect()
    found: dict[str, dict] = {}
    try:
        for issue_id in dict.fromkeys(issue_ids):
            query = _ISSUES.get(issue_id)
            if not query:
                continue
            for item in hybrid_search(con, query, limit=4):
                entry = found.setdefault(item["id"], {
                    "id": item["id"],
                    "name": item["name"],
                    "citation": item["citation_alt"] or item["citation"] or "",
                    "court": item["court"],
                    "date": item["date"],
                    "side": item["side"],
                    "verified": bool(item["verified"]),
                    "verified_by": item["verified_by"],
                    "verified_at": item["verified_at"],
                    "verification_url": item["verification_url"],
                    "verified_scope": item["verified_scope"],
                    "source_url": item["source_url"],
                    "holding": item["holding"] or "",
                    "issues": [],
                    "paragraphs": [],
                })
                if issue_id not in entry["issues"]:
                    entry["issues"].append(issue_id)
                for p in item["paragraphs"][:1]:
                    key = (p["para_no"], get_paragraph(con, item["id"], p["para_no"]))
                    if key[1] and all(x["para_no"] != key[0] for x in entry["paragraphs"]):
                        entry["paragraphs"].append({"para_no": key[0], "text": key[1][:1200]})
    finally:
        con.close()
    # LLM generation receives only authorities with an advocate-recorded source link.
    return sorted((x for x in found.values() if x["verified"] and x["verification_url"]), key=lambda x: x["name"])[:6]


def _bool_fact(value):
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    if str(value).strip().lower() in {"true", "yes", "1"}:
        return True
    if str(value).strip().lower() in {"false", "no", "0"}:
        return False
    return None


def _legal_context(facts: dict) -> dict:
    """Expose deterministic app calculations so the model cannot invent deadlines or status."""
    substance = facts.get("substance")
    try:
        grams = float(facts["grams"]) if facts.get("grams") not in (None, "") else None
    except (TypeError, ValueError):
        grams = None
    category = None
    ndps_category = None
    if substance and grams is not None:
        try:
            ndps_category = categorize(str(substance), grams)
            category = ndps_category.value
        except ValueError:
            pass

    raw_sections = facts.get("ndps_sections", [])
    section_text = " ".join(map(str, raw_sections)) if isinstance(raw_sections, list) else str(raw_sections or "")
    sections = set(re.findall(r"\b\d{1,2}[A-Z]?\b", section_text.upper()))
    ndps_case = bool(substance or facts.get("ndps_sections"))
    s37 = s37_applies(ndps_category, sections) if not ndps_case or ndps_category is not None or sections & {"19", "24", "27A"} else None
    arrested = _bool_fact(facts.get("arrested"))
    chargesheet_filed = _bool_fact(facts.get("chargesheet_filed"))
    bailable = False if ndps_case else _bool_fact(facts.get("bailable"))
    before_magistrate = False if ndps_case else _bool_fact(facts.get("before_magistrate"))
    arrest_date = None
    try:
        arrest_date = date.fromisoformat(str(facts["arrest_date"])) if facts.get("arrest_date") else None
    except ValueError:
        pass
    custody = (date.today() - arrest_date).days if arrest_date and arrested is not False else None
    death_life_fact = _bool_fact(facts.get("death_life_or_min_10yrs"))
    if ndps_case and (ndps_category is not None or sections & {"19", "24", "27A"}):
        limit = default_bail_days(ndps_category=ndps_category, ndps_sections=sections)
    elif not ndps_case and death_life_fact is not None:
        limit = default_bail_days(death_life_or_min_10yrs=death_life_fact)
    else:
        limit = None
    default_due = None
    if arrested is True and chargesheet_filed is False and custody is not None and limit is not None:
        default_due = custody > limit
    extension_required = ndps_case and (ndps_category == Category.COMMERCIAL or bool(sections & {"19", "24", "27A"}))
    extension_granted = _bool_fact(facts.get("extension_granted"))
    extended_deadline = None
    try:
        extended_deadline = date.fromisoformat(str(facts["extended_deadline"])) if facts.get("extended_deadline") else None
    except ValueError:
        pass
    invalid_extension = bool(
        extension_granted is True and (
            not extension_required or extended_deadline is None or arrest_date is None
            or not valid_ndps_extension(arrest_date, extended_deadline)
        )
    ) or bool(extension_granted is False and extended_deadline is not None)
    extension_uncertain = bool(
        extension_required and arrested is True and chargesheet_filed is False and custody is not None
        and limit == 180 and custody > 180
        and (extension_granted is None or extension_granted is True and extended_deadline is None or invalid_extension)
    ) or invalid_extension
    if extension_granted is True and extended_deadline and arrest_date:
        limit = max(limit or 0, (extended_deadline - arrest_date).days)
        if arrested is True and chargesheet_filed is False and custody is not None:
            default_due = custody > limit
    if extension_uncertain:
        default_due = None
    route = None
    route_inputs_known = arrested is not None and (
        arrested is False
        or (bailable is True and arrested is True)
        or (bailable is False and chargesheet_filed is True and before_magistrate is not None)
        or (bailable is False and chargesheet_filed is False and before_magistrate is not None and limit is not None and not extension_uncertain)
    )
    if route_inputs_known:
        route = decide_route(
            bailable=bailable,
            arrested=arrested,
            chargesheet_filed=chargesheet_filed is True,
            days_in_custody=custody or 0,
            default_limit=limit or 60,
            before_magistrate=before_magistrate is True,
        ).route.value
    return {
        "ndps_category": category,
        "section_37_applies_under_app_rules": s37,
        "section_37_status": "applies" if s37 is True else "not_triggered" if s37 is False else "needs_review",
        "arrested": arrested,
        "arrest_date": arrest_date.isoformat() if arrest_date else None,
        "days_in_custody_as_of_today": custody,
        "chargesheet_filed": chargesheet_filed,
        "default_bail_limit_days_under_app_rules": limit,
        "default_bail_due_under_app_rules": default_due,
        "extension_status": "needs_review" if extension_uncertain else "granted" if extension_granted is True else "none_recorded" if extension_granted is False else "not_applicable",
        "bailable_status": bailable,
        "route_under_app_rules": route,
        "accuracy": rules_metadata(date.today()),
        "review_required": True,
        "trace": trace,
    }


@router.post("/analyze")
def analyze(body: AnalyzeIn):
    status_info = status()
    if not status_info["ready"]:
        raise HTTPException(503, status_info["message"] + f" Install {config.OLLAMA_MODEL} or configure BAIL_OLLAMA_MODEL.")

    vault_file = _vault_path(body.case_id)
    if not vault_file.exists():
        raise HTTPException(404, "No masking vault exists for this case. Mask the document first.")
    try:
        vault = Vault.load(vault_file, body.password)
    except WrongPassword:
        raise HTTPException(403, "Wrong case password.")

    fact_review = body.facts.get("_fact_review", {}) if isinstance(body.facts, dict) else {}
    reviewed_facts = {k: v for k, v in body.facts.items() if k not in {"_fact_review", "_case_id"}}
    unreviewed = []
    for key, value in reviewed_facts.items():
        if value is None or value == "" or value == []:
            continue
        if key in {"petitioner_name", "address"} and re.fullmatch(r"\[(?:ACCUSED|ADDRESS)_\d+\]", str(value)):
            continue  # selected masking tokens are already privacy-reviewed in the document step
        record = fact_review.get(key, {}) if isinstance(fact_review, dict) else {}
        reviewed_at = record.get("at") if isinstance(record, dict) else None
        valid_time = False
        try:
            datetime.fromisoformat(str(reviewed_at).replace("Z", "+00:00"))
            valid_time = True
        except ValueError:
            pass
        if not (isinstance(record, dict) and record.get("confirmed") is True
                and record.get("advocate", "").strip() and valid_time):
            unreviewed.append(key)
    if unreviewed:
        raise HTTPException(422, "Confirm each populated fact against the record before analysis: " + ", ".join(unreviewed))
    # Review identity/time stays encrypted locally and is never included in model input.
    checked_input = body.masked_text + "\n" + json.dumps(reviewed_facts, ensure_ascii=False)
    if not leak_check(checked_input, vault).ok:
        raise HTTPException(422, "Privacy check failed. Review masking and facts before sending anything to the local model.")

    legal_context = _legal_context(reviewed_facts)
    document = body.masked_text[:_MAX_ANALYSIS_CHARS]
    document_truncated = len(body.masked_text) > _MAX_ANALYSIS_CHARS
    analysis = _chat(
        "You are a cautious legal case-analysis assistant for an advocate in Telangana, India. "
        "Analyze only the supplied masked document and advocate-reviewed facts. Do not invent facts, legal sections, "
        "procedural status, or authorities. This is preliminary analysis, not legal advice. Return JSON only with: "
        "summary (string, at most 25 words), issues (array of at most 3 {id, relevance, evidence, missing_info}), "
        "and overall_cautions (array of at most 2 short strings). "
        "Issue id must be one of: " + ", ".join(_ISSUES) + ". Evidence must be a short exact quote from the supplied masked text, "
        "or empty when unsupported. Relevance must be at most 12 words; missing_info must be a list of at most 1 short string. "
        "Do not infer a procedural violation from a fact the document does not mention. Never call an offence bailable unless "
        "bailable_status is true. Raise default bail only if default_bail_due_under_app_rules is true; if false or null, do not suggest it. "
        "Treat Section 37 and quantity as the deterministic calculation states. Mark uncertainty and contradictions explicitly.",
        json.dumps({"facts_reviewed_by_advocate": reviewed_facts, "deterministic_app_calculations": legal_context,
                    "masked_document": document}, ensure_ascii=False),
        max_tokens=1024,
        step="analysis",
    )
    issues = []
    analysis_warnings = []
    raw_issues = analysis.get("issues", [])
    if not isinstance(raw_issues, list):
        raw_issues = []
    for item in raw_issues[:4]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in _ISSUES:
            continue
        if item["id"] == "default_bail" and legal_context["default_bail_due_under_app_rules"] is not True:
            analysis_warnings.append("The model raised default bail, but the supplied dates/status do not show the statutory period has expired. Verify the inputs and applicable law.")
            continue
        if item["id"] == "ndps_s37" and legal_context["section_37_applies_under_app_rules"] is False:
            analysis_warnings.append("The model raised Section 37, but the supplied quantity/sections do not trigger it under the app's rules. Verify the inputs and applicable law.")
            continue
        if item["id"] == "investigation_pending" and legal_context["chargesheet_filed"] is True:
            continue
        evidence = str(item.get("evidence", ""))[:500]
        if evidence and evidence not in body.masked_text:
            evidence = ""
            analysis_warnings.append("An evidence quote that did not match the masked document was removed.")
        issues.append({
            "id": item["id"],
            "relevance": str(item.get("relevance", ""))[:1000],
            "evidence": evidence,
            "missing_info": ([str(x)[:300] for x in item.get("missing_info", [])[:8]]
                             if isinstance(item.get("missing_info", []), list)
                             else [str(item["missing_info"])[:300]] if item.get("missing_info") else []),
        })
    authority_issues = [i["id"] for i in issues]
    if "general_bail" not in authority_issues:
        authority_issues.append("general_bail")
    authorities = _authorities(authority_issues)

    grounds = []
    if authorities:
        allowed = {a["id"] for a in authorities}
        draft = _chat(
            "You help an advocate prepare preliminary bail arguments. Use only the supplied masked case facts and "
            "the supplied judgment excerpts. Do not invent facts, case names, citations, paragraph numbers, or legal rules. "
            "Do not put citations or case names inside argument text. Instead list source_ids from the supplied authority IDs. "
            "Clearly identify weaknesses and facts the advocate must confirm. Return JSON only with grounds: an array of "
            "{issue_id, heading, argument, source_ids, weaknesses, questions_for_advocate}. Return at most 2 grounds, "
            "keep each argument under 40 words, and include at most 1 source ID, weakness, and question per ground. "
            "Keep arguments conditional where evidence is missing. Never call the offence bailable unless the reviewed facts say so. "
            "Do not claim default bail unless the deterministic calculation says it is due. Use no authority other than the supplied list.",
            json.dumps({"facts": reviewed_facts, "deterministic_app_calculations": legal_context,
                        "analysis": issues, "authorities": authorities}, ensure_ascii=False),
            max_tokens=1024,
            step="drafting",
        )
        raw_grounds = draft.get("grounds", [])
        if not isinstance(raw_grounds, list):
            raw_grounds = []
        for item in raw_grounds[:3]:
            if not isinstance(item, dict):
                continue
            issue_id = item.get("issue_id") if isinstance(item.get("issue_id"), str) else ""
            if issue_id not in {i["id"] for i in issues} | {"general_bail"}:
                continue
            argument = str(item.get("argument", ""))[:2500]
            if "default bail" in argument.lower() and legal_context["default_bail_due_under_app_rules"] is not True:
                analysis_warnings.append("A generated default-bail argument was withheld because the supplied dates/status do not show it is due.")
                continue
            if issue_id == "ndps_s37" and legal_context["section_37_applies_under_app_rules"] is False:
                analysis_warnings.append("A generated Section 37 argument was withheld because the supplied quantity/sections do not trigger it under the app's rules.")
                continue
            if re.search(r"\bbailable\b", argument, re.I):
                non_bailable = re.search(r"\bnon[- ]bailable\b", argument, re.I) is not None
                bailable_claim = not non_bailable
                if legal_context["bailable_status"] is None or bailable_claim != legal_context["bailable_status"]:
                    analysis_warnings.append("A generated argument making an unsupported or conflicting bailability claim was withheld.")
                    continue
            relevant_ids = {a["id"] for a in authorities if issue_id in a["issues"]}
            refs = [x for x in item.get("source_ids", []) if isinstance(x, str) and x in allowed & relevant_ids] if isinstance(item.get("source_ids", []), list) else []
            if not refs:
                analysis_warnings.append("A suggested argument without an authority retrieved for that issue was withheld.")
                continue
            grounds.append({
                "issue_id": issue_id,
                "heading": str(item.get("heading", ""))[:200],
                "argument": argument,
                "source_ids": refs,
                "weaknesses": [str(x)[:500] for x in item.get("weaknesses", [])[:8]] if isinstance(item.get("weaknesses", []), list) else [],
                "questions_for_advocate": [str(x)[:500] for x in item.get("questions_for_advocate", [])[:8]] if isinstance(item.get("questions_for_advocate", []), list) else [],
            })

    # Validate any explicit citations or quotations produced despite the drafting instructions.
    allowed_ids = [a["id"] for a in authorities]
    validation_text = "\n".join(g["argument"] for g in grounds)
    con = connect()
    try:
        from app.drafting.citation_guard import check_draft
        guard = check_draft(con, validation_text, allowed_ids=allowed_ids)
    finally:
        con.close()

    cautions = analysis.get("overall_cautions", [])
    if not isinstance(cautions, list):
        cautions = []
    if document_truncated:
        cautions.insert(0, f"The document exceeds {_MAX_ANALYSIS_CHARS:,} characters. The model analyzed only the beginning; review the full document for omitted facts.")
    summary = str(analysis.get("summary", ""))[:2000]
    if legal_context["bailable_status"] is None and re.search(r"\bbailable\b", summary, re.I):
        summary = "Summary withheld because the model characterized bailability, which was not supplied in the reviewed facts."
        analysis_warnings.append("The model's bailability characterization was withheld because the reviewed facts do not specify it.")
    if legal_context["default_bail_due_under_app_rules"] is not True and re.search(r"default bail|statutory bail", summary, re.I):
        summary = "Summary withheld because the model raised default bail but the supplied dates/status do not show it is due."
        analysis_warnings.append("The model's default-bail characterization was withheld because the supplied dates/status do not show it is due.")
    if legal_context["bailable_status"] is None:
        analysis_warnings.append("Bailable status was not supplied in the reviewed facts; verify it before relying on the route or grounds.")
    trace = {
        "action": "local_agent_analysis",
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": config.OLLAMA_MODEL,
        "ruleset_id": legal_context["accuracy"]["ruleset_id"],
        "calculated_as_of": legal_context["accuracy"]["calculated_as_of"],
        "masked_document_sha256": hashlib.sha256(body.masked_text.encode("utf-8")).hexdigest(),
        "reviewed_fact_count": len([v for v in reviewed_facts.values() if v not in (None, "", [])]),
        "authorities": [{"id": a["id"], "verification_url": a["verification_url"], "verified_at": a["verified_at"]}
                        for a in authorities],
    }
    append_case_audit(body.case_id, body.password, trace)
    return {
        "model": config.OLLAMA_MODEL,
        "summary": summary,
        "issues": issues,
        "legal_context": legal_context,
        "authorities": authorities,
        "grounds": grounds,
        "analysis_warnings": analysis_warnings,
        "overall_cautions": [str(x)[:500] for x in cautions[:10]],
        "citation_guard": {"ok": guard.ok, "issues": [i.__dict__ for i in guard.issues]},
        "review_required": True,
        "trace": trace,
    }
