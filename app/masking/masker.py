"""Mask text. Detect IDs, names, addresses, places; then replace every known vault variant everywhere."""
import re
from dataclasses import dataclass

from .detectors.combined import detect_all
from .detectors.legal_rules import STOP
from .detectors.regex import Span
from .vault import NAME_KINDS, Vault, normalize


@dataclass
class MaskResult:
    text: str
    spans: list[tuple[int, int, str, str]]  # start, end (in original), kind, token


def _variant_spans(text: str, vault: Vault, taken: list[Span]) -> list[tuple[Span, str]]:
    out = []
    for variant, tok in vault.variants():
        kind = vault.tokens[tok]["kind"]
        pat = re.compile(r"(?<![\w])" + re.escape(variant) + r"(?![\w])", re.I)
        for m in pat.finditer(text):
            s, e = m.span()
            if all(e <= t.start or s >= t.end for t in taken):
                sp = Span(s, e, kind)
                taken.append(sp)
                out.append((sp, tok))
    return out


def add_manual(vault: Vault, kind: str, value: str) -> str:
    """Advocate adds a missed word (e.g. a name). Returns its token."""
    return vault.token_for(kind, value)


def _resolve_name_kinds(text: str, spans: list[Span]) -> dict[str, str]:
    """One person, one role: the first specific role in the text wins over generic PERSON."""
    kind_by_norm: dict[str, str] = {}
    for sp in spans:
        if sp.kind in NAME_KINDS and not sp.alias_of:
            n = normalize("PERSON", sp.text(text))
            if kind_by_norm.get(n, "PERSON") == "PERSON":
                kind_by_norm[n] = sp.kind if sp.kind != "PERSON" else kind_by_norm.get(n, "PERSON")
    return kind_by_norm


def _alias_parts(vault: Vault) -> None:
    """Register single words of multi-word names as variants, if one person only owns that word."""
    owners: dict[str, set[str]] = {}
    for tok, e in vault.tokens.items():
        if e["kind"] in NAME_KINDS:
            for v in list(e["variants"]):
                for w in re.findall(r"[A-Za-z]{4,}", v):
                    if w.upper() not in STOP:
                        owners.setdefault(w.lower(), set()).add(tok)
    for w, toks in owners.items():
        if len(toks) == 1:
            vault.add_variant(next(iter(toks)), w.capitalize())


def mask(text: str, vault: Vault, detect_fn=detect_all) -> MaskResult:
    spans = detect_fn(text)
    kinds = _resolve_name_kinds(text, spans)
    found: list[tuple[Span, str]] = []
    for sp in spans:
        kind = sp.kind
        if kind in NAME_KINDS:
            kind = kinds.get(normalize("PERSON", sp.alias_of or sp.text(text)), kind)
        if sp.alias_of:
            tok = vault.token_for(kind, sp.alias_of)
            vault.add_variant(tok, sp.text(text))
        else:
            tok = vault.token_for(kind, sp.text(text))
        found.append((sp, tok))
    _alias_parts(vault)
    taken = [sp for sp, _ in found]
    found += _variant_spans(text, vault, taken)  # aliases and manual words, all occurrences
    found.sort(key=lambda p: p[0].start)
    out, pos, info = [], 0, []
    for sp, tok in found:
        out.append(text[pos:sp.start])
        out.append(tok)
        info.append((sp.start, sp.end, vault.tokens[tok]["kind"], tok))
        pos = sp.end
    out.append(text[pos:])
    return MaskResult("".join(out), info)


def mask_items(text: str, vault: Vault, items: list[tuple[str, str, str | None]]) -> MaskResult:
    """Mask by value. items = (kind, value, alias_of) in text order, as accepted in the review screen.
    Every occurrence of each value is masked."""
    kind_by_norm: dict[str, str] = {}
    for kind, value, alias_of in items:
        if kind in NAME_KINDS and not alias_of and kind != "PERSON":
            kind_by_norm.setdefault(normalize("PERSON", value), kind)
    for kind, value, alias_of in items:
        if kind in NAME_KINDS:
            kind = kind_by_norm.get(normalize("PERSON", alias_of or value), kind)
        if alias_of:
            vault.add_variant(vault.token_for(kind, alias_of), value)
        else:
            vault.token_for(kind, value)
    _alias_parts(vault)
    found = _variant_spans(text, vault, [])
    found.sort(key=lambda p: p[0].start)
    out, pos, info = [], 0, []
    for sp, tok in found:
        out.append(text[pos:sp.start])
        out.append(tok)
        info.append((sp.start, sp.end, vault.tokens[tok]["kind"], tok))
        pos = sp.end
    out.append(text[pos:])
    return MaskResult("".join(out), info)
