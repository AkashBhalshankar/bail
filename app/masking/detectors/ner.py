"""spaCy NER backup for person names the rules and gazetteer miss.

Optional: if spaCy or the model is missing, or BAIL_NER=0, it returns nothing.
Only PERSON is used. Places stay with the rules, because the NER tags suburbs as people.
"""
import os
import re

from .legal_rules import name_span
from .regex import Span

_MODELS = [os.environ["BAIL_NER_MODEL"]] if os.environ.get("BAIL_NER_MODEL") else ["en_core_web_lg", "en_core_web_sm"]
_nlp = None
_failed = False

_NOT_NAME = {
    "court", "act", "section", "code", "police", "station", "state", "government", "magistrate",
    "judge", "bench", "high", "supreme", "ndps", "bnss", "bns", "crpc", "ipc", "article",
    "constitution", "india", "telangana", "hyderabad", "petitioner", "accused", "respondent",
    "prosecution", "counsel", "advocate", "order", "judgment", "bail", "ganja", "contraband",
    "department", "laboratory", "bureau", "commission", "authority", "force", "board", "corporation",
    "bank", "ltd", "limited", "office", "forensic", "excise", "ps", "pp", "smt", "sri", "shri", "mr",
    "mrs", "ms", "dr", "sub-inspector", "inspector", "constable", "sections", "ndps", "hon", "offence", "driver", "farmer", "labourer", "laborer", "coolie", "student",
    "business", "businessman", "agriculture", "mechanic", "cleaner", "painter", "tailor", "unemployed",
    "housewife", "occ", "occupation", "hon'ble", "honourable", "s/o", "d/o", "w/o", "c/o",
    "bihar", "kerala", "karnataka", "maharashtra", "delhi", "gujarat", "punjab", "rajasthan",
    "haryana", "odisha", "assam", "bengal", "tamil", "nadu", "andhra", "pradesh", "uttar", "madhya",
}
# spaCy often tags Indian personal names as ORG or GPE, so these labels are tried too.
_LABELS = {"PERSON", "ORG", "GPE"}
_RANK = re.compile(r"^(?:SI|CI|ASI|PC|HC|WPC|DSP|ACP|SHO|Inspector|Constable|Sub[- ]Inspector|"
                   r"No\.?\s*\d+|A[-.]?\d{1,2})\b[\s.:-]*", re.I)
_BEFORE_CITE = re.compile(r"(?:Justice|Hon'?ble|\bJ\.|\bv\.?|\bvs\.?|\bversus)\s*$", re.I)
_AFTER_CITE = re.compile(r"^\s*(?:v\.?|vs\.?|versus)\s", re.I)


def _load():
    global _nlp, _failed
    if _nlp is None and not _failed:
        if os.environ.get("BAIL_NER", "1") == "0":
            _failed = True
            return None
        try:
            import spacy
        except Exception:
            _failed = True
            return None
        for name in _MODELS:
            try:
                _nlp = spacy.load(name, disable=["parser", "lemmatizer"])
                _nlp.max_length = 2_000_000
                break
            except Exception:
                continue
        else:
            _failed = True
    return _nlp


def available() -> bool:
    return _load() is not None


def detect_ner(text: str) -> list[tuple[Span, int]]:
    nlp = _load()
    if nlp is None or not text.strip():
        return []
    out: list[tuple[Span, int]] = []
    for ent in nlp(text).ents:
        if ent.label_ not in _LABELS:
            continue
        s, e = ent.start_char, ent.end_char
        m = _RANK.match(text[s:e])
        while m and m.end() < e - s:
            s += m.end()
            m = _RANK.match(text[s:e])
        sp = name_span(text, s, e)
        if not sp:
            continue
        s, e = sp
        raw = text[s:e]
        toks = re.findall(r"[^\s,]+", raw)
        if (len(raw) < 3 or any(ch.isdigit() for ch in raw)
                or any(t.strip(".").lower() in _NOT_NAME for t in toks)
                or len(toks) > 4 or not all(t[0].isupper() for t in toks)
                or (ent.label_ != "PERSON" and any(t.isupper() and len(t) > 1 for t in toks))):
            continue
        if _BEFORE_CITE.search(text[max(0, s - 12):s]) or _AFTER_CITE.match(text[e:e + 6]):
            continue  # judge or case-title name: public, must stay for citations
        out.append((Span(s, e, "PERSON"), 3))
    return out
