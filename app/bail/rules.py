"""Bail route and NDPS rules. Source: plan.md section 7. Must be verified by an advocate."""
from dataclasses import dataclass
from enum import Enum


class Category(str, Enum):
    SMALL = "small"
    INTERMEDIATE = "intermediate"
    COMMERCIAL = "commercial"


# grams: (small, commercial). Verify against current notification.
NDPS_QUANTITY = {
    "ganja": (1000, 20000),
    "charas": (100, 1000),
    "heroin": (5, 250),
    "cocaine": (2, 100),
    "mdma": (0.5, 10),
    "opium": (25, 2500),
    "methamphetamine": (2, 50),
    "morphine": (5, 250),
    "lsd": (0.002, 0.1),
}

# Sections where s.37 applies regardless of quantity.
S37_SECTIONS = {"19", "24", "27A"}


def categorize(substance: str, grams: float) -> Category:
    key = substance.strip().lower()
    if key == "hashish":
        key = "charas"
    if key not in NDPS_QUANTITY:
        raise ValueError(f"unknown substance: {substance}")
    small, commercial = NDPS_QUANTITY[key]
    if grams <= small:
        return Category.SMALL
    if grams >= commercial:
        return Category.COMMERCIAL
    return Category.INTERMEDIATE


def s37_applies(category: Category | None, sections: set[str] | None = None) -> bool:
    """Twin conditions: commercial quantity, or ss.19, 24, 27A."""
    if sections and sections & S37_SECTIONS:
        return True
    return category == Category.COMMERCIAL


class Route(str, Enum):
    BAILABLE = "bailable"
    ANTICIPATORY = "anticipatory"
    DEFAULT = "default"
    REGULAR_COURT = "regular_court"
    REGULAR_MAGISTRATE = "regular_magistrate"


@dataclass(frozen=True)
class RouteInfo:
    route: Route
    bnss: str
    crpc: str
    label: str


ROUTES = {
    Route.BAILABLE: RouteInfo(Route.BAILABLE, "s.478", "s.436", "Bail in bailable offence"),
    Route.ANTICIPATORY: RouteInfo(Route.ANTICIPATORY, "s.482", "s.438", "Anticipatory bail"),
    Route.DEFAULT: RouteInfo(Route.DEFAULT, "s.187(3)", "s.167(2)", "Default (statutory) bail"),
    Route.REGULAR_COURT: RouteInfo(
        Route.REGULAR_COURT, "s.483", "s.439", "Regular bail (High Court / Special / Sessions Court)"
    ),
    Route.REGULAR_MAGISTRATE: RouteInfo(
        Route.REGULAR_MAGISTRATE, "s.480", "s.437", "Regular bail (Magistrate)"
    ),
}


def decide_route(
    *,
    bailable: bool,
    arrested: bool,
    chargesheet_filed: bool,
    days_in_custody: int = 0,
    default_limit: int = 60,
    before_magistrate: bool = False,
) -> RouteInfo:
    """Order: bailable, not arrested, default bail, else regular."""
    if bailable and arrested:
        return ROUTES[Route.BAILABLE]
    if not arrested:
        return ROUTES[Route.ANTICIPATORY]
    if not chargesheet_filed and days_in_custody > default_limit:
        return ROUTES[Route.DEFAULT]
    return ROUTES[Route.REGULAR_MAGISTRATE if before_magistrate else Route.REGULAR_COURT]
