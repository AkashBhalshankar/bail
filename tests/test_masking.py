"""All data below is fake."""
import pytest

from app.masking import masker
from app.masking.detectors.regex import _D, _P, detect, verhoeff_ok
from app.masking.leak_check import leak_check
from app.masking.unmasker import unmask
from app.masking.vault import Vault, WrongPassword


def make_aadhaar(first11: str) -> str:
    inv = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]
    c = 0
    for i, ch in enumerate(reversed(first11)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return first11 + str(inv[c])


AAD = make_aadhaar("23456789012")
AAD_SPACED = f"{AAD[:4]} {AAD[4:8]} {AAD[8:]}"

DOC = (
    f"Accused holds Aadhaar {AAD_SPACED}, PAN ABCDE1234F, phone 98765 43210 and "
    "9876543210, email raju.k@example.com, vehicle TS 09 EA 1234, "
    "account 123456789012345, IFSC SBIN0001234, pincode 500001, DOB: 12/03/1990. "
    "Seized on 14/02/2026, 3 kg ganja, section 20(b) NDPS."
)


def kinds(text):
    return {(s.kind, s.text(text)) for s in detect(text)}


def test_verhoeff():
    assert verhoeff_ok(AAD)
    assert not verhoeff_ok(AAD[:-1] + str((int(AAD[-1]) + 1) % 10))


def test_detects_each_kind():
    k = kinds(DOC)
    assert ("AADHAAR", AAD_SPACED) in k
    assert ("PAN", "ABCDE1234F") in k
    assert ("PHONE", "98765 43210") in k
    assert ("PHONE", "9876543210") in k
    assert ("EMAIL", "raju.k@example.com") in k
    assert ("VEHICLE", "TS 09 EA 1234") in k
    assert ("ACCOUNT", "123456789012345") in k
    assert ("IFSC", "SBIN0001234") in k
    assert ("PINCODE", "500001") in k
    assert ("DOB", "12/03/1990") in k


def test_bad_aadhaar_not_aadhaar():
    bad = AAD[:-1] + str((int(AAD[-1]) + 1) % 10)
    assert all(s.kind != "AADHAAR" for s in detect(f"id {bad}"))


def test_legal_facts_kept():
    m = masker.mask(DOC, Vault()).text
    for keep in ["14/02/2026", "3 kg ganja", "section 20(b) NDPS"]:
        assert keep in m


def test_same_value_same_token():
    v = Vault()
    m = masker.mask(DOC, v).text
    assert m.count("[PHONE_1]") == 2  # "98765 43210" and "9876543210" are one number


def test_mask_unmask_roundtrip():
    v = Vault()
    r = masker.mask(DOC, v)
    assert leak_check(r.text, v).ok
    back = unmask(r.text, v).text
    # variants: first-seen spelling is restored for repeated numbers
    assert AAD_SPACED in back and "ABCDE1234F" in back and "raju.k@example.com" in back
    assert "[" not in back


def test_manual_word_masked_everywhere_with_aliases():
    v = Vault()
    tok = masker.add_manual(v, "ACCUSED", "Raju Kumar")
    v.token_for("ACCUSED", "RAJU KUMAR")  # same person, other spelling
    text = "Raju Kumar was arrested. RAJU KUMAR denies it. Raju Kumar's bail."
    r = masker.mask(text, v)
    assert tok == "[ACCUSED_1]"
    assert "Raju" not in r.text
    assert r.text.count("[ACCUSED_1]") == 3
    assert unmask(r.text, v).text.count("Raju Kumar") >= 2


def test_leak_check_blocks_real_name():
    v = Vault()
    masker.add_manual(v, "ACCUSED", "Raju Kumar")
    rep = leak_check("Petition for Raju Kumar", v)
    assert not rep.ok and "Raju Kumar" in rep.leaked_values


def test_leak_check_blocks_leftover_pattern():
    rep = leak_check("call 9876543210 now", Vault())
    assert not rep.ok and rep.leftover_patterns[0][0] == "PHONE"


def test_leak_check_passes_clean():
    v = Vault()
    r = masker.mask(DOC, v)
    assert leak_check(r.text, v).ok


def test_unmask_tolerance_and_unknown():
    v = Vault()
    masker.add_manual(v, "ACCUSED", "Raju Kumar")
    out = unmask("[ACCUSED_1]'s plea; accused_1 and Accused 1 agree; [WITNESS_9] lied.", v)
    assert out.text.startswith("Raju Kumar's plea; Raju Kumar and Raju Kumar agree")
    assert out.unknown_tokens == ["[WITNESS_9]"]


def test_vault_encrypt_roundtrip(tmp_path):
    v = Vault()
    masker.mask(DOC, v)
    p = tmp_path / "vault.enc"
    v.save(p, "s3cret")
    assert b"ABCDE1234F" not in p.read_bytes()
    v2 = Vault.load(p, "s3cret")
    assert v2.tokens == v.tokens
    assert v2.token_for("PAN", "ABCDE1234F") == v.token_for("PAN", "ABCDE1234F")
    with pytest.raises(WrongPassword):
        Vault.load(p, "wrong")
