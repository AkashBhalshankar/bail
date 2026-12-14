"""Default bail day limits and deadline counter. Source: plan.md section 7."""
from datetime import date, timedelta

from .rules import Category


def default_bail_days(
    *,
    ndps_category: Category | None = None,
    death_life_or_min_10yrs: bool = False,
) -> int:
    """NDPS commercial: 180. NDPS small/intermediate: 60. Others: 90 if death/life/min 10 yrs, else 60.
    Verify intermediate-quantity rule with the advocate."""
    if ndps_category is not None:
        return 180 if ndps_category == Category.COMMERCIAL else 60
    return 90 if death_life_or_min_10yrs else 60


def deadline(arrest_date: date, limit_days: int) -> date:
    return arrest_date + timedelta(days=limit_days)


def days_left(arrest_date: date, limit_days: int, today: date | None = None) -> int:
    """Negative means the limit has passed."""
    today = today or date.today()
    return (deadline(arrest_date, limit_days) - today).days
