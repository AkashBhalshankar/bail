import pytest

from app.masking.detectors.ner import available, detect_ner

pytestmark = pytest.mark.skipif(not available(), reason="spaCy model not installed")


def names(text):
    return [text[s.start:s.end] for s, _ in detect_ner(text)]


def test_finds_name_without_role_cue():
    assert "Prasad Rao Chowdary" in names("It is said that Prasad Rao Chowdary met the broker.")


def test_strips_rank_prefix():
    assert names("Information was given to SI Ramesh Naidu at night.") == ["Ramesh Naidu"]


def test_skips_case_title_and_judge():
    t = "Reliance on Arnesh Kumar v. State of Bihar and Justice Krishna Iyer."
    assert names(t) == []


def test_skips_legal_words():
    assert names("The Telangana High Court and the NDPS Act apply.") == []


def test_env_off(monkeypatch):
    import app.masking.detectors.ner as n
    monkeypatch.setattr(n, "_nlp", None)
    monkeypatch.setattr(n, "_failed", False)
    monkeypatch.setenv("BAIL_NER", "0")
    assert n.detect_ner("Prasad Rao Chowdary met Suresh Babu.") == []
