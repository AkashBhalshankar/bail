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
    return {"value": value, "evidence": re.sub(r"\s+", " ", evidence).strip()[:160]}


def _sections(text: str, out: dict) -> None:
    m = re.search(r"(?i)\b(?:u/s|u/sec|under\s+sections?|sections?|sec\.?)[ \t.:]*([^\n]{3,120})", text)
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
                val = float(q.group(1).replace(",", ".")) * _UNIT_G[q.group(2).lower()]
                quantities.append((val, q.group(0), s))
    if quantities:
        val, raw, s = max(quantities)
        out["grams"] = _field(round(val, 3), raw)
        if len({round(q[0], 3) for q in quantities}) > 1:
            out["grams"]["note"] = "several quantities found, largest taken: " + ", ".join(
                dict.fromkeys(q[1] for q in quantities))


def extract_facts(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if m := re.search(r"(?i)\b(?:cr(?:ime)?\.?\s*no\.?|fir\s*no\.?)[ \t.:]*(\d{1,5})[ \t]*(?:/|of)[ \t]*(\d{4})", text):
        out["crime_no"] = _field(m.group(1), m.group(0))
        out["crime_year"] = _field(m.group(2), m.group(0))
    if m := re.search(r"(\[PLACE_\d+\])[ \t]+(?:P\.?S\.?|Police[ \t]Station)\b", text) or \
            re.search(r"(?i)\b(?:P\.?S\.?|Police[ \t]Station)[ \t.:-]+(\[PLACE_\d+\]|[A-Z][A-Za-z]+)", text):
        out["police_station"] = _field(m.group(1), m.group(0))
    _sections(text, out)
    _substance_qty(text, out)
    if m := re.search(r"(?i)\barrest(?:ed)?\b[^\n]{0,80}", text):
        if d := _find_date(m.group(0)):
            out["arrest_date"] = _field(d[0].isoformat(), m.group(0)[:120])
    if m := re.search(r"(?i)\b(?:aged|age)[ \t:]*(\d{2})\b", text):
        out["age"] = _field(int(m.group(1)), m.group(0))
    if m := re.search(r"(?i)\bocc(?:upation)?[ \t.:-]+([A-Za-z ]{3,30}?)(?=[,;.\n]|\s+R/o|\s+aged)", text):
        out["occupation"] = _field(m.group(1).strip(), m.group(0))
    if m := re.search(r"(?i)\b((?:S|D|W|C)/o\.?[ \t]*(?:late[ \t]+)?\[[A-Z]+_\d+\])", text):
        out["relation"] = _field(m.group(1), m.group(0))
    if m := re.search(r"(?i)\b(?:accused[ \t]*(?:no\.?)?|A[-.]?)[ \t]*(\d{1,2})\b", text):
        out["accused_no"] = _field(m.group(1), m.group(0))
    if m := re.search(r"(?i)\b(charge[- ]?sheet|final report|challan)[^\n]{0,60}(filed|submitted)", text):
        out["chargesheet_filed"] = _field(True, m.group(0))
    return out
