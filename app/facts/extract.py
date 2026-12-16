"""Pull case facts out of (masked) FIR / remand text with regex. No LLM.
Each field comes back as {"value": ..., "evidence": the matched snippet} so the advocate can check it."""
import re
from datetime import date

from app.bail.rules import NDPS_QUANTITY

MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
SUBSTANCES = {
    "ganja": "ganja", "gaanja": "ganja", "cannabis": "ganja", "marijuana": "ganja",
    "charas": "charas", "hashish": "charas", "hash": "charas",
    "heroin": "heroin", "brown sugar": "heroin", "cocaine": "cocaine", "mdma": "mdma",
    "opium": "opium", "methamphetamine": "methamphetamine", "morphine": "morphine", "lsd": "lsd",
}
_UNIT_G = {"kg": 1000, "kgs": 1000, "kilogram": 1000, "kilograms": 1000, "kilo": 1000,
           "g": 1, "gm": 1, "gms": 1, "gram": 1, "grams": 1, "grm": 1, "grms": 1, "mg": 0.001}

_DATE_NUM = r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})"
_DATE_TXT = r"(\d{1,2})(?:st|nd|rd|th)?[ \t]+(?:of[ \t]+)?([A-Za-z]{3,9})[,.]?[ \t]+(\d{4})"
_QTY = re.compile(r"(\d+(?:[.,]\d+)?)[ \t]*(kgs?|kilograms?|kilo|gms?|grams?|grms?|mg|g)\b", re.I)
_PAGE_MARKER = re.compile(r"\[DOCUMENT_PAGE_(\d+)\]")


def _parse_date(m_num, m_txt) -> date | None:
    try:
        if m_num:
            d, mo, y = (int(x) for x in m_num.groups())
            return date(y, mo, d)
        d, mon, y = m_txt.groups()
        mo = next((n for k, n in MONTHS.items() if k.startswith(mon.lower()[:3])), None)
        return date(int(y), mo, int(d)) if mo else None
    except ValueError:
        return None


def _find_date(text: str) -> tuple[date, str] | None:
    nm, tm = re.search(_DATE_NUM, text), re.search(_DATE_TXT, text)
    cands = [(m.start(), _parse_date(m if m is nm else None, m if m is tm else None), m.group())
             for m in (nm, tm) if m]
    cands = [c for c in cands if c[1]]
    if not cands:
        return None
    c = min(cands)
    return c[1], c[2]


def _field(value, evidence: str) -> dict:
    return {
        "value": value,
        "evidence": re.sub(r"\s+", " ", evidence).strip()[:160],
        "source": "uploaded document text",
        "requires_confirmation": True,
    }


def _normal_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _page_for_evidence(text: str, evidence: str) -> int | None:
    markers = list(_PAGE_MARKER.finditer(text))
    if not markers:
        return None
    anchor = evidence.split(";", 1)[0]
    anchor = _normal_space(anchor)
    if not anchor:
        return None
    for i, marker in enumerate(markers):
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        if anchor in _normal_space(text[marker.end():stop]):
            return int(marker.group(1))
    # Normalized evidence can include punctuation/line-break differences; try a shorter unique phrase.
    words = anchor.split()
    short = " ".join(words[: min(5, len(words))])
    if len(short) < 4:
        return None
    for i, marker in enumerate(markers):
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        if short in _normal_space(text[marker.end():stop]):
            return int(marker.group(1))
    return None


def _sections(text: str, out: dict) -> None:
    m = re.search(r"(?i)\b(?:u/s|u/sec|under\s+sections?|sections?|sec\.?)\b[ \t.:]*\n?[ \t]*([^\n]{3,120})", text)
    if not m:
        return
    seg = m.group(1)
    seg = re.split(r"(?i)\b(?:of|on|at|dt|dated|against)\b(?![^()]*\))", seg, maxsplit=1)[0]
    out["sections"] = _field(seg.strip(" ,.;:-"), m.group(0)[: m.start(1) - m.start() + len(seg)])
    window = text[max(0, m.start() - 40): m.end() + 120]
    if re.search(r"(?i)n\.?d\.?p\.?s", window):
        nums = re.findall(r"\b(\d{1,2}[A-Z]?)(?=\s*[(),/]|\s+r/w|\s*$|\s*&|\s+and\b)", seg)
        nums = [n for n in dict.fromkeys(nums) if re.fullmatch(r"\d{1,2}[A-Z]?", n)]
        if nums:
            out["ndps_sections"] = _field(nums, m.group(0)[: m.start(1) - m.start() + len(seg)])


def _substance_qty(text: str, out: dict) -> None:
    low = text.lower()
    best = None
    for word, canon in SUBSTANCES.items():
        for m in re.finditer(rf"\b{re.escape(word)}\b", low):
            if canon in NDPS_QUANTITY and (best is None or m.start() < best[0]):
                best = (m.start(), canon, word)
    if not best:
        return
    out["substance"] = _field(best[1], text[best[0]: best[0] + 30])
    sentence = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    quantities = []
    for s in sentence:
        if re.search(rf"\b{re.escape(best[2])}\b|{best[1]}", s, re.I):
            for q in _QTY.finditer(s):
                raw_value = q.group(1)
                normalized = raw_value.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw_value) else raw_value.replace(",", ".")
                val = float(normalized) * _UNIT_G[q.group(2).lower()]
                quantities.append((val, q.group(0), s))
    if quantities:
        distinct = sorted({round(q[0], 3) for q in quantities})
        if len(distinct) > 1:
            values = list(dict.fromkeys(q[1] for q in quantities))
            out["grams"] = _field("", "; ".join(values))
            out["grams"]["conflict"] = values
            out["grams"]["note"] = "Several quantities appear; choose the quantity that applies to this accused from the seizure record."
        else:
            val, raw, _ = quantities[0]
            out["grams"] = _field(round(val, 3), raw)


def extract_facts(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    # Preserve only masked tokens for identity fields; never extract the real name here.
    if m := re.search(
        r"(?i)\b(?:accused\s+name|name\s+of\s+accused|petitioner(?:\s+name)?)\s*[:#.-]?\s*(\[[A-Z]+_\d+\])",
        text,
    ):
        out["petitioner_name"] = _field(m.group(1), m.group(0))
    if m := re.search(
        r"(?i)\b(?:accused|petitioner)(?:'s)?\s+(?:residential\s+)?address\s*[:#.-]?\s*([^\n;]{2,140})",
        text,
    ):
        value = re.split(r"(?i)\s+(?:contact|phone|mobile|age|occupation)\b|\s+\d{1,2}\.\s+", m.group(1), maxsplit=1)[0].strip(" ,.-")
        # Keep a labeled address only when masking has tokenized its identifying parts.
        if value and re.search(r"\[[A-Z]+_\d+\]", value):
            out["address"] = _field(value, m.group(0)[: len(value) + 40])
    m = re.search(r"(?i)\b(?:cr(?:ime)?\.?\s*(?:no\.?|number)|fir\s*(?:no\.?|number))[ \t.:]*(\d{1,5})[ \t]*(?:/|of)[ \t]*(\d{4})", text)
    if not m:
        m = re.search(r"(?im)^\s*(?:\d+\.\s*)?(?:cr(?:ime)?\s*(?:no\.?|number)|fir\s*(?:no\.?|number))[^\n]*\n\s*(\d{1,5})\s*/\s*(\d{4})", text)
    if m:
        out["crime_no"] = _field(m.group(1), m.group(0))
        out["crime_year"] = _field(m.group(2), m.group(0))
    if m := re.search(r"(\[PLACE_\d+\])[ \t]+(?:P\.?S\.?|Police[ \t]Station)\b", text) or \
            re.search(r"(?i)\b(?:P\.?S\.?|Police[ \t]Station)[ \t.:-]+(\[PLACE_\d+\]|[A-Z][A-Za-z]+)", text):
        out["police_station"] = _field(m.group(1), m.group(0))
    _sections(text, out)
    _substance_qty(text, out)
    arrest_dates = []
    for m in re.finditer(r"(?i)\barrest(?:ed)?\b[^\n]{0,120}", text):
        if d := _find_date(m.group(0)):
            arrest_dates.append((d[0], m.group(0)[:120]))
    if arrest_dates:
        out["arrest_date"] = _field(arrest_dates[0][0].isoformat(), arrest_dates[0][1])
        distinct = sorted({d.isoformat() for d, _ in arrest_dates})
        if len(distinct) > 1:
            out["arrest_date"]["conflict"] = distinct
            out["arrest_date"]["note"] = "More than one arrest date appears near an arrest reference; confirm against the arrest memo."
    if m := re.search(r"(?i)\b(?:aged|age)[ \t:]*(\d{2})\b", text):
        out["age"] = _field(int(m.group(1)), m.group(0))
    if m := re.search(r"(?i)\bocc(?:upation)?[ \t.:-]+([A-Za-z ]{3,30}?)(?=[,;.\n]|\s+R/o|\s+aged)", text):
        out["occupation"] = _field(m.group(1).strip(), m.group(0))
    if m := re.search(r"(?i)\b((?:S|D|W|C)/o\.?[ \t]*(?:late[ \t]+)?\[[A-Z]+_\d+\])", text):
        out["relation"] = _field(m.group(1), m.group(0))
    if m := re.search(r"(?i)\b(?:accused[ \t]*(?:no\.?)?|A[-.]?)[ \t]*(\d{1,2})\b", text):
        out["accused_no"] = _field(m.group(1), m.group(0))
    for m in re.finditer(
        r"(?i)\b(?:no\s+)?(?:charge[- ]?sheet|final report|challan)\b[^\n.!?;]{0,100}\b(?:filed|submitted)\b",
        text,
    ):
        evidence = m.group(0)
        not_filed = bool(re.search(
            r"(?i)\bno\s+(?:charge[- ]?sheet|final report|challan)\b|\bnot\b|\bnever\b|\byet\s+to\b|\b(?:may|might|will|shall)\s+be\b",
            evidence,
        ))
        out["chargesheet_filed"] = _field(not not_filed, evidence)
        break
    for fact in out.values():
        page = _page_for_evidence(text, fact.get("evidence", ""))
        if page is not None:
            fact["page"] = page
    return out
