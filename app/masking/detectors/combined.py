"""All detectors together. Overlaps: longest span wins, then lower priority number."""
from .legal_rules import detect_gazetteer, detect_legal
from .regex import Span, detect as detect_ids


def detect_all(text: str) -> list[Span]:
    cands = [(sp, 0) for sp in detect_ids(text)] + detect_legal(text) + detect_gazetteer(text)
    cands.sort(key=lambda c: (-(c[0].end - c[0].start), c[1], c[0].start))
    taken: list[Span] = []
    for sp, _ in cands:
        if all(sp.end <= t.start or sp.start >= t.end for t in taken):
            taken.append(sp)
    return sorted(taken, key=lambda t: t.start)
