"""Accuracy metadata and abstention helpers for advocate-reviewed outputs."""
from datetime import date

RULESET_ID = "bail-rules-v2"
REVIEW_REQUIRED = "Reference links only; rules are not auto-synced. Confirm the facts, current law, court forum, and relevant order before relying on a result."

LEGAL_SOURCES = [
    {"id": "india_code", "name": "India Code — Central and State legislation", "url": "https://www.indiacode.nic.in/"},
    {"id": "supreme_court", "name": "Supreme Court of India — eSCR judgments", "url": "https://scr.sci.gov.in/scrsearch/"},
    {"id": "ecourts", "name": "eCourts — judgments and orders", "url": "https://judgments.ecourts.gov.in/"},
    {"id": "ndps_36a4", "name": "Supreme Court — NDPS Act section 36A(4) in M. Ravindran", "url": "https://api.sci.gov.in/supremecourt/2020/8936/8936_2020_39_1501_24488_Judgement_26-Oct-2020.pdf"},
]
RULE_REFERENCES = [
    "BNSS s.187(3) / former CrPC s.167(2): investigation periods and default bail",
    "NDPS Act s.36A(4): 180-day cases and court-approved extension up to one year",
    "NDPS Act s.37: commercial quantity and ss.19, 24, 27A bail restrictions",
    "NDPS quantity thresholds: verify against the latest Central Government notification",
]


def rules_metadata(as_of: date) -> dict:
    return {
        "ruleset_id": RULESET_ID,
        "calculated_as_of": as_of.isoformat(),
        "review_status": "advocate_verification_required",
        "notice": REVIEW_REQUIRED,
        "sources_checked_automatically": False,
        "sources": LEGAL_SOURCES,
        "rule_references": RULE_REFERENCES,
    }


def review_status(missing: list[str], conflicts: list[str] | None = None) -> dict:
    conflicts = conflicts or []
    return {
        "status": "needs_review" if missing or conflicts else "review_required",
        "missing_facts": missing,
        "conflicts": conflicts,
        "review_required": True,
    }


def valid_ndps_extension(start: date, extended_deadline: date) -> bool:
    """Section 36A(4) extension must be after 180 days and not exceed one year."""
    baseline = date.fromordinal(start.toordinal() + 180)
    try:
        one_year = date(start.year + 1, start.month, start.day)
    except ValueError:  # leap-day arrest date
        one_year = date(start.year + 1, 2, 28)
    return baseline < extended_deadline <= one_year
