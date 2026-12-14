"""All detectors together. Overlaps: longest span wins, then lower priority number."""
from .legal_rules import detect_gazetteer, detect_legal
from .ner import detect_ner
from .regex import Span, detect as detect_ids


def detect_all(text: str) -> list[Span]:
    cands = [(sp, 0) for sp in detect_ids(text)] + detect_legal(text) + detect_gazetteer(text)
    cands.sort(key=lambda c: (-(c[0].end - c[0].start), c[1], c[0].start))
    taken: list[Span] = []
    # NER goes last: it only fills gaps the rules left, so it never overrides them.
    for sp, _ in cands + sorted(detect_ner(text), key=lambda c: -(c[0].end - c[0].start)):
        if all(sp.end <= t.start or sp.start >= t.end for t in taken):
            taken.append(sp)
    return sorted(taken, key=lambda t: t.start)
