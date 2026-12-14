"""Regex detectors for structured IDs. Favour over-masking."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str
    alias_of: str | None = None  # same person as this text (e.g. after "@" or "alias")

    def text(self, s: str) -> str:
        return s[self.start:self.end]


# Verhoeff checksum (Aadhaar)
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_ok(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def _aadhaar_ok(m: re.Match) -> bool:
    digits = re.sub(r"\D", "", m.group(0))
    return len(digits) == 12 and verhoeff_ok(digits)


# (kind, pattern, priority, group, validator). Lower priority number wins ties.
_RULES = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), 0, 0, None),
    ("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), 1, 0, _aadhaar_ok),
    ("GSTIN", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"), 1, 0, None),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), 2, 0, None),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), 2, 0, None),
    ("PHONE", re.compile(r"(?<!\d)(?:(?:\+91|91|0)[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), 3, 0, None),
    ("VEHICLE", re.compile(r"\b[A-Z]{2}[\s-]?\d{1,2}[\s-]?[A-Z]{1,3}[\s-]?\d{4}\b"), 4, 0, None),
    ("VOTER", re.compile(r"\b[A-Z]{3}\d{7}\b"), 4, 0, None),
    ("PASSPORT", re.compile(r"\b[A-Z]\d{7}\b"), 5, 0, None),
    (
        "DOB",
        re.compile(
            r"(?:D\.?O\.?B\.?|date of birth|born on)\s*[:\-]?\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})",
            re.I,
        ),
        3, 1, None,
    ),
    ("ACCOUNT", re.compile(r"(?<![\d.])\d{9,18}(?![\d])"), 6, 0, None),
    ("PINCODE", re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)"), 7, 0, None),
]
_PRIORITY = {k: p for k, _, p, _, _ in _RULES}


def detect(text: str) -> list[Span]:
    cands: list[tuple[int, int, int, str]] = []
    for kind, rx, prio, grp, ok in _RULES:
        for m in rx.finditer(text):
            if ok and not ok(m):
                continue
            cands.append((m.start(grp), m.end(grp), prio, kind))
    # longest first, then priority; keep non-overlapping
    cands.sort(key=lambda c: (-(c[1] - c[0]), c[2]))
    taken: list[Span] = []
    for s, e, _, kind in cands:
        if all(e <= t.start or s >= t.end for t in taken):
            taken.append(Span(s, e, kind))
    return sorted(taken, key=lambda t: t.start)
