"""Put real values back into LLM output. Tolerates [ACCUSED_1]'s, ACCUSED_1, Accused 1, lowercase."""
import re
from dataclasses import dataclass, field

from .vault import Vault

_BRACKETED = re.compile(r"\[\s*([A-Za-z]+)[_ ]\s*(\d+)\s*\]")
_LOOSE = re.compile(r"(?<![\w])([A-Za-z]+)[_ ](\d+)(?![\w])")


@dataclass
class UnmaskResult:
    text: str
    unknown_tokens: list[str] = field(default_factory=list)


def _real(vault: Vault, tok: str) -> str | None:
    e = vault.tokens.get(tok)
    return e["variants"][0] if e else None


def unmask(text: str, vault: Vault, strict: bool = False) -> UnmaskResult:
    """strict: only [KIND_n] tokens. Use for our own documents, where 'Accused 1' is plain words."""
    unknown: list[str] = []

    def bracketed(m: re.Match) -> str:
        tok = f"[{m.group(1).upper()}_{m.group(2)}]"
        real = _real(vault, tok)
        if real is None:
            unknown.append(tok)
            return m.group(0)
        return real

    text = _BRACKETED.sub(bracketed, text)
    if strict:
        return UnmaskResult(text, sorted(set(unknown)))

    def loose(m: re.Match) -> str:
        real = _real(vault, f"[{m.group(1).upper()}_{m.group(2)}]")
        return real if real is not None else m.group(0)  # only known tokens, avoid false hits

    text = _LOOSE.sub(loose, text)
    return UnmaskResult(text, sorted(set(unknown)))
