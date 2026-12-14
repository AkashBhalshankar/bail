from datetime import date

import pytest

from app.bail.default_bail import days_left, default_bail_days
from app.bail.rules import Category, categorize, decide_route, s37_applies


@pytest.mark.parametrize(
    "sub,grams,cat",
    [
        ("ganja", 500, Category.SMALL),
        ("ganja", 3000, Category.INTERMEDIATE),
        ("ganja", 25000, Category.COMMERCIAL),
        ("heroin", 5, Category.SMALL),
        ("heroin", 250, Category.COMMERCIAL),
        ("hashish", 500, Category.INTERMEDIATE),
    ],
)
def test_categorize(sub, grams, cat):
    assert categorize(sub, grams) == cat


def test_unknown_substance():
    with pytest.raises(ValueError):
        categorize("sugar", 10)


def test_s37():
    assert s37_applies(Category.COMMERCIAL)
    assert not s37_applies(Category.SMALL)
    assert not s37_applies(Category.INTERMEDIATE)
    assert s37_applies(Category.SMALL, {"27A"})


def test_default_days():
    assert default_bail_days(ndps_category=Category.COMMERCIAL) == 180
    assert default_bail_days(ndps_category=Category.INTERMEDIATE) == 60
    assert default_bail_days(death_life_or_min_10yrs=True) == 90
    assert default_bail_days() == 60


def test_ganja_3kg_vs_25kg():
    small = categorize("ganja", 3000)
    big = categorize("ganja", 25000)
    assert not s37_applies(small) and default_bail_days(ndps_category=small) == 60
    assert s37_applies(big) and default_bail_days(ndps_category=big) == 180


def test_routes():
    kw = dict(chargesheet_filed=False)
    assert decide_route(bailable=True, arrested=True, **kw).bnss == "s.478"
    assert decide_route(bailable=False, arrested=False, **kw).bnss == "s.482"
    assert decide_route(bailable=False, arrested=True, days_in_custody=61, **kw).bnss == "s.187(3)"
    assert decide_route(bailable=False, arrested=True, days_in_custody=10, **kw).bnss == "s.483"
    assert (
        decide_route(bailable=False, arrested=True, days_in_custody=10, before_magistrate=True, **kw).bnss
        == "s.480"
    )
    assert decide_route(bailable=False, arrested=True, days_in_custody=90, chargesheet_filed=True).bnss == "s.483"


def test_days_left():
    assert days_left(date(2026, 1, 1), 60, today=date(2026, 2, 1)) == 29
    assert days_left(date(2026, 1, 1), 60, today=date(2026, 4, 1)) < 0
