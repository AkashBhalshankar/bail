"""All names and places below are fake."""
from app.masking import masker
from app.masking.detectors.combined import detect_all
from app.masking.leak_check import leak_check
from app.masking.unmasker import unmask
from app.masking.vault import Vault


def found(text):
    return {(s.kind, s.text(text)) for s in detect_all(text)}


def test_relation_and_address():
    t = "Raju Kumar S/o Venkat Rao, R/o H.No 1-2-3, Gachibowli Colony, Hyderabad, aged 30 years, is accused."
    f = found(t)
    assert ("PERSON", "Raju Kumar") in f
    assert ("PERSON", "Venkat Rao") in f
    assert ("ADDRESS", "H.No 1-2-3, Gachibowli Colony, Hyderabad") in f


def test_role_first_and_after():
    assert ("ACCUSED", "Suresh Babu") in found("The accused Suresh Babu was arrested.")
    assert ("ACCUSED", "Suresh Babu") in found("Suresh Babu (A1) was arrested.")
    assert ("ACCUSED", "Suresh Babu") in found("Suresh Babu, the accused, denied it.")
    assert ("VICTIM", "Anitha Devi") in found("The victim Anitha Devi gave a statement.")
    assert ("COMPLAINANT", "Mahesh") in found("complainant Mahesh lodged the FIR")
    assert ("WITNESS", "Ramesh Goud") in found("PW-1 Ramesh Goud deposed.")


def test_title():
    assert ("PERSON", "Lakshmi Narayana") in found("Smt. Lakshmi Narayana appeared.")


def test_gazetteer_unknown_context():
    assert ("PERSON", "Praveen Kumar") in found("Statement of Praveen Kumar was recorded.")


def test_stopwords_not_swallowed():
    t = "RAJU KUMAR WAS ARRESTED BY THE POLICE"
    assert ("PERSON", "RAJU KUMAR") in found(t)
    assert not any("WAS" in v for _, v in found(t))


def test_hon_ble_court_not_masked():
    assert found("The Hon'ble Court may grant bail to the petitioner.") == set()


def test_place():
    f = found("Seized near Miyapur X Road and PS Kukatpally registered Cr.No 12/2026.")
    assert ("PLACE", "Miyapur X Road") in f
    assert ("PLACE", "Kukatpally") in f


def test_alias_at():
    v = Vault()
    r = masker.mask("Raju @ Raju Kumar sold ganja. Raju Kumar fled.", v)
    assert "Raju" not in r.text
    assert len(v.tokens) == 1


def test_one_person_one_token_first_role_kept():
    v = Vault()
    t = "Ramesh Goud S/o Late Narayana. The accused Ramesh Goud denies. PW-2 Ramesh Goud was present."
    r = masker.mask(t, v)
    assert "Ramesh" not in r.text and "Goud" not in r.text
    assert r.text.count("[ACCUSED_1]") == 3  # generic first mention upgraded; later PW role ignored
    assert not any(k.startswith("[WITNESS") for k in v.tokens)


def test_part_alias_unique_only():
    v = Vault()
    t = "Suresh Babu S/o Ravi Chary, R/o Hyderabad. Suresh denied. Babu fled."
    r = masker.mask(t, v)
    assert "Suresh" not in r.text and "Babu" not in r.text


def test_full_case_roundtrip_and_leak_check():
    t = (
        "Petition by Raju Kumar S/o Venkat Rao, R/o H.No 4-5-6, Miyapur Colony, Hyderabad, aged 30 years, "
        "arrested near Miyapur X Road on 14/02/2026 with 3 kg ganja. Complainant Mahesh Reddy, phone 9876543210, "
        "PW-1 Anitha Devi. Section 20(b)(ii)(B) NDPS."
    )
    v = Vault()
    r = masker.mask(t, v)
    for secret in ["Raju", "Kumar", "Venkat", "4-5-6", "Miyapur", "Mahesh", "Reddy", "9876543210", "Anitha", "Devi"]:
        assert secret not in r.text, secret
    for kept in ["14/02/2026", "3 kg ganja", "Section 20(b)(ii)(B) NDPS", "Petition by"]:
        assert kept in r.text, kept
    assert leak_check(r.text, v).ok
    back = unmask(r.text, v).text
    for real in ["Raju Kumar", "Venkat Rao", "H.No 4-5-6, Miyapur Colony, Hyderabad", "Miyapur X Road", "Mahesh Reddy", "Anitha Devi"]:
        assert real in back, real


def test_leak_check_catches_missed_name():
    assert not leak_check("Statement of Praveen Kumar", Vault()).ok
