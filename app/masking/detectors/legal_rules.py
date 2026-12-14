"""Legal-pattern detectors: names by role / relation / title, addresses, places of incident."""
import re

from .indic_names import GAZETTEER
from .regex import Span

TOK = r"(?:[A-Z][a-z]+|[A-Z]{2,}|[A-Z]\.)"
NAME = rf"{TOK}(?:[ \t]+{TOK}){{0,3}}"
TITLE = r"(?:Mr|Mrs|Ms|Smt|Sri|Shri|Dr|Kum|Miss|Late)"

STOP = set("""
IS WAS THE AND OF IN AT ON HAS HAD WHO AGED VS V STATE COURT POLICE STATION NDPS ACT HON HONBLE SECTION SEC CASE
CRIME FIR PS SI CI INSPECTOR SHO ACCUSED PETITIONER APPLICANT COMPLAINANT VICTIM WITNESS THIS THAT FOR BY WITH TO
FROM OFFENCE OFFENSE UNDER US ALLEGED ALLEGEDLY NOT ALSO OCC AGE R S D W C HE SHE THEY IT HIS HER A AN AS BAIL PERSONS PERSON NO
MR MRS MS SMT SRI SHRI DR KUM MISS LATE HENCE THEREFORE HOWEVER WHEREAS
""".split())

_ROLE_KIND = [
    ("accus", "ACCUSED"), ("petition", "ACCUSED"), ("applic", "ACCUSED"), ("arrest", "ACCUSED"),
    ("victim", "VICTIM"), ("decea", "VICTIM"), ("injur", "VICTIM"),
    ("complain", "COMPLAINANT"), ("inform", "COMPLAINANT"),
    ("witness", "WITNESS"), ("eye", "WITNESS"), ("pw", "WITNESS"), ("lw", "WITNESS"), ("cw", "WITNESS"),
]


def role_kind(word: str) -> str:
    w = word.lower().replace(" ", "")
    if re.fullmatch(r"a[-.]?\d{1,2}", w):
        return "ACCUSED"
    for prefix, kind in _ROLE_KIND:
        if w.startswith(prefix):
            return kind
    return "PERSON"


def _is_initial(tok: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]\.?", tok))


def _key(tok: str) -> str:
    return tok.strip(".,").upper()


def name_span(text: str, s: int, e: int) -> tuple[int, int] | None:
    """Trim stop words at both ends, and leading non-names when a known name is present."""
    toks = [(m.start() + s, m.end() + s, m.group()) for m in re.finditer(r"\S+", text[s:e])]
    while toks and _key(toks[0][2]) in STOP:
        toks.pop(0)
    while toks and _key(toks[-1][2]) in STOP:
        toks.pop()
    if any(t[2].strip(".,").lower() in GAZETTEER for t in toks):
        while toks and not (toks[0][2].strip(".,").lower() in GAZETTEER or _is_initial(toks[0][2])):
            toks.pop(0)
    if not toks:
        return None
    return toks[0][0], toks[-1][1]


def _emit(out, text, m, group, kind, alias_of=None):
    sp = name_span(text, m.start(group), m.end(group))
    if sp:
        out.append(Span(sp[0], sp[1], kind, alias_of))
    return sp


_ROLE = r"(?i:accused|petitioner|applicant|arrestee|victim|deceased|injured|complainant|informant|eye[- ]?witness|witness|PW|LW|CW|A[-.]?\d{1,2})"
_ROLE_FIRST = re.compile(
    rf"\b(?P<role>{_ROLE})\b(?:[\s\-]*(?i:no\.?)?\s*\d{{1,2}})?[\s:,\-]*(?:{TITLE}\.?\s*)?(?P<n>{NAME})"
)
_ROLE_AFTER = re.compile(
    rf"(?P<n>{NAME})[ \t]*,?[ \t]*(?:\([ \t]*(?P<r1>{_ROLE})(?:[\s\-]*\d{{1,2}})?[ \t]*\)"
    rf"|(?i:the|being the|who is the)[ \t]+(?P<r2>{_ROLE}))"
)
_REL = r"(?i:S/o|D/o|W/o|C/o|son of|daughter of|wife of)\.?"
_RELATION = re.compile(rf"(?P<a>{NAME})[ \t]*,?[ \t]*{_REL}[ \t]*(?P<b>{NAME})")
_TITLED = re.compile(rf"\b{TITLE}\.?[ \t]+(?P<n>{NAME})")
_ALIAS = re.compile(rf"(?P<a>{NAME})[ \t]*(?:@|(?i:alias))[ \t]*(?P<b>{NAME})")

_PLACE_SUFFIX = (
    r"(?:Village|Colony|Road|Cross[ \t]Roads?|X[ \t]Roads?|Bus[ \t]Stand|Market|Chowrasta|Junction|Temple|"
    r"Mosque|Church|Hospital|School|Bazaar|Nagar|Circle|Metro[ \t]Station|Railway[ \t]Station|Park|Hills?|Basti)"
)
_PLACE_NEAR = re.compile(
    rf"(?i:\b(?:near|at|in|opposite|opp\.?|behind|beside))[ \t]+(?P<p>{NAME}[ \t]+{_PLACE_SUFFIX})\b"
)
_PLACE_PS = re.compile(rf"(?P<p>{NAME})[ \t]+(?:Police[ \t]Station|P\.S\.?|PS)\b")
_PS_PLACE = re.compile(rf"\b(?:P\.S\.?|PS|Police[ \t]Station)[ \t]+(?P<p>{NAME})")

_ADDR_RO = re.compile(
    r"(?i:R/o\.?|resident of|residing at|r/at)[ \t]*(?P<a>[^;\n]{3,200}?)"
    r"(?=(?i:,?[ \t]+aged\b|,?[ \t]+age\b|,?[ \t]+occ\b|,?[ \t]+occupation\b)|\.(?=[ \t]+[A-Z][a-z])|\.[ \t]*$|;|$)",
    re.M,
)
_ADDR_HNO = re.compile(
    r"(?i:\b(?:H\.?[ \t]?No|D\.?[ \t]?No|Door[ \t]No|Flat[ \t]No|Plot[ \t]No|House[ \t]No)\.?)[ \t]*[\w\-/]+"
    r"(?:,[ \t]*+(?!(?i:aged|age|occ|occupation|is|was|who|and|arrested|accused)\b)[^,.;\n]+){0,4}"
)


def detect_legal(text: str) -> list[tuple[Span, int]]:
    """Return (span, priority) pairs. Lower priority wins ties."""
    out: list[tuple[Span, int]] = []

    def add(kind, m, grp, prio, alias_of=None):
        tmp: list[Span] = []
        _emit(tmp, text, m, grp, kind, alias_of)
        out.extend((sp, prio) for sp in tmp)

    for m in _ROLE_FIRST.finditer(text):
        add(role_kind(m.group("role")), m, "n", 1)
    for m in _ROLE_AFTER.finditer(text):
        add(role_kind(m.group("r1") or m.group("r2")), m, "n", 1)
    for m in _RELATION.finditer(text):
        add("PERSON", m, "a", 2)
        add("PERSON", m, "b", 2)
    for m in _TITLED.finditer(text):
        add("PERSON", m, "n", 2)
    for m in _ALIAS.finditer(text):
        a = name_span(text, m.start("a"), m.end("a"))
        b = name_span(text, m.start("b"), m.end("b"))
        if a and b:
            out.append((Span(a[0], a[1], "PERSON"), 2))
            out.append((Span(b[0], b[1], "PERSON", alias_of=text[a[0]:a[1]]), 2))

    for m in _ADDR_RO.finditer(text):
        a = m.group("a").rstrip(" ,")
        if a:
            out.append((Span(m.start("a"), m.start("a") + len(a), "ADDRESS"), 1))
    for m in _ADDR_HNO.finditer(text):
        out.append((Span(m.start(), m.end(), "ADDRESS"), 1))

    for rx in (_PLACE_NEAR, _PLACE_PS, _PS_PLACE):
        for m in rx.finditer(text):
            if rx is _PLACE_NEAR:
                out.append((Span(m.start("p"), m.end("p"), "PLACE"), 2))
            else:
                add("PLACE", m, "p", 2)
    return out


def detect_gazetteer(text: str) -> list[tuple[Span, int]]:
    out: list[tuple[Span, int]] = []
    for m in re.finditer(NAME, text):
        toks = [(t.start() + m.start(), t.end() + m.start(), t.group()) for t in re.finditer(r"\S+", m.group())]
        run: list[tuple[int, int, str]] = []

        def flush():
            if any(t[2].strip(".,").lower() in GAZETTEER for t in run):
                while run and _is_initial(run[-1][2]) and run[-1][2].strip(".,").lower() not in GAZETTEER:
                    run.pop()
                if run:
                    out.append((Span(run[0][0], run[-1][1], "PERSON"), 3))
            run.clear()

        for t in toks:
            if t[2].strip(".,").lower() in GAZETTEER or _is_initial(t[2]):
                run.append(t)
            else:
                flush()
        flush()
    return out
