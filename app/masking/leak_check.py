"""Run before anything goes to an LLM. Block the send if ok is False."""
import re
from dataclasses import dataclass, field

from .detectors.combined import detect_all
from .vault import Vault


@dataclass
class LeakReport:
    leaked_values: list[str] = field(default_factory=list)  # vault values still in text
    leftover_patterns: list[tuple[str, str]] = field(default_factory=list)  # (kind, text)

    @property
    def ok(self) -> bool:
        return not self.leaked_values and not self.leftover_patterns


def leak_check(masked: str, vault: Vault) -> LeakReport:
    rep = LeakReport()
    for value in vault.real_values():
        if re.search(r"(?<![\w])" + re.escape(value) + r"(?![\w])", masked, re.I):
            rep.leaked_values.append(value)
    digits = re.sub(r"\D", "", masked)
    for tok, e in vault.tokens.items():
        if e["kind"] in {"PHONE", "AADHAAR", "ACCOUNT"} and e["norm"] and e["norm"] in digits:
            if e["norm"] not in rep.leaked_values:
                rep.leaked_values.append(e["norm"])
    for sp in detect_all(masked):
        if re.sub(r"\[[A-Z]+_\d+\]", "", sp.text(masked)).strip(" ,"):  # ignore bare mask tokens
            rep.leftover_patterns.append((sp.kind, sp.text(masked)))
    return rep
