"""Template-only drafting: petition, authorities table, objections with replies, one-page argument note.
No LLM. Every citation comes from the authorities the advocate selected from the local library."""
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from app.bail.default_bail import days_left, deadline, default_bail_days
from app.bail.rules import NDPS_QUANTITY, Route, categorize, decide_route, s37_applies
from app.accuracy import rules_metadata
from app.research.search import best_paragraph

from .authorities import Authority, load_authorities
from .citation_guard import check_draft

HC = "THE HONOURABLE HIGH COURT FOR THE STATE OF TELANGANA AT HYDERABAD"
LOWER = "IN THE COURT OF THE [[MAGISTRATE / SPECIAL JUDGE]], [[PLACE]]"

ROUTE_TITLE = {
    Route.BAILABLE: "APPLICATION FOR BAIL UNDER SECTION 478 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 (Section 436 Cr.P.C.)",
    Route.REGULAR_COURT: "CRIMINAL PETITION UNDER SECTION 483 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 (Section 439 Cr.P.C.) SEEKING REGULAR BAIL",
    Route.REGULAR_MAGISTRATE: "PETITION UNDER SECTION 480 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 (Section 437 Cr.P.C.) SEEKING REGULAR BAIL",
    Route.ANTICIPATORY: "CRIMINAL PETITION UNDER SECTION 482 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 (Section 438 Cr.P.C.) SEEKING ANTICIPATORY BAIL",
    Route.DEFAULT: "PETITION UNDER SECTION 187(3) OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023 (Section 167(2) Cr.P.C.) SEEKING DEFAULT BAIL",
}

# ground -> (regex on the authority's one-line holding, tags that also qualify, words to find the paragraph)
GROUNDS = {
    "bail_not_punishment": (r"punish|not jail|bail guidelines|bail is the rule", {"bail"}, "bail not punishment liberty pre-trial detention"),
    "prolonged": (r"prolong|speedy|art\.? ?21|detention|custody", {"prolonged"}, "prolonged incarceration custody article 21 speedy trial"),
    "s37": (r"s\.? ?37|reasonable grounds", {"s37"}, "section 37 twin conditions reasonable grounds"),
    "s67": (r"s\.? ?67", {"s67"}, "section 67 statement confession inadmissible"),
    "default": (r"default", {"default"}, "default bail indefeasible right 167(2) charge sheet"),
    "anticipatory": (r"anticipatory", {"anticipatory"}, "anticipatory bail 438 liberty"),
    "arrest": (r"arrest", set(), "arrest safeguards section 41 satisfaction"),
}
PROPOSITION = {
    "bail_not_punishment": "bail is the rule and jail the exception; pre-trial detention must not become punishment",
    "prolonged": "prolonged incarceration without trial infringes Article 21 and can justify bail even where statutory restrictions apply",
    "s37": "section 37 NDPS twin conditions and how they are applied at the bail stage",
    "s67": "statements recorded under section 67 NDPS and their use against the accused",
    "default": "default bail is an indefeasible right once the statutory period expires without a charge sheet",
    "anticipatory": "anticipatory bail is a wide discretion, not time-limited and not to be refused by rote",
    "arrest": "arrest is not automatic; the police must record satisfaction before arresting",
}
PROLONGED_DAYS = 180


@dataclass
class Facts:
    court_name: str = ""
    respondent: str = "THE STATE OF TELANGANA, rep. by its Public Prosecutor"
    petitioner_name: str = ""
    relation: str = ""  # e.g. "S/o Venkat Rao"
    age: int | None = None
    occupation: str = ""
    address: str = ""
    accused_no: str = "1"
    police_station: str = ""
    crime_no: str = ""
    crime_year: str = ""
    sections: str = ""
    arrested: bool | None = None
    arrest_date: date | None = None
    chargesheet_filed: bool | None = None
    bailable: bool | None = None
    before_magistrate: bool | None = None
    death_life_or_min_10yrs: bool | None = None
    extension_granted: bool | None = None
    extended_deadline: date | None = None
    substance: str | None = None
    grams: float | None = None
    ndps_sections: list[str] = field(default_factory=list)
    earlier_bail: str = ""
    denies_allegations: bool = False
    no_antecedents: bool = False
    antecedents: str = ""
    fixed_residence: bool = False
    cooperating: bool = False
    s67_statement_only: bool = False
    trial_delay: bool = False
    s37_basis: str = ""
    extra_facts: str = ""


class _Refs:
    """Numbers authorities in order of first use. Accused-side: [1], [2]. Prosecution-side: [P1]."""

    def __init__(self, con, auths: list[Authority]):
        self.con, self.accused = con, [a for a in auths if a.side != "prosecution"]
        self.prosecution = [a for a in auths if a.side == "prosecution"]
        self.order: list[Authority] = []
        self.rows: list[dict] = []
        self.p_order: list[Authority] = []
        self.missing: set[str] = set()

    def _pick(self, ground: str, pool: list[Authority]) -> list[Authority]:
        """Authorities whose one-line holding fits the ground (max 2). If none fit by holding,
        fall back to the issue tags found in the judgment text."""
        rx, tags, _ = GROUNDS[ground]
        by_holding = [a for a in pool if re.search(rx, a.holding, re.I)]
        by_tags = [a for a in pool if tags & a.tags and a not in by_holding]
        return (by_holding + by_tags)[:2]

    def cite(self, ground: str) -> str:
        picked = self._pick(ground, self.accused)
        if not picked:
            self.missing.add(ground)
            return ""
        marks = []
        for a in picked:
            if a not in self.order:
                self.order.append(a)
            n = self.order.index(a) + 1
            para = best_paragraph(self.con, a.id, GROUNDS[ground][2])
            self.rows.append({"n": n, "id": a.id, "name": a.name, "citation": a.citation, "para": para,
                              "proposition": PROPOSITION[ground], "ground": ground})
            marks.append(f"[{n}]")
        return " " + ", ".join(marks)

    def cite_prosecution(self, ground: str) -> list[str]:
        marks = []
        for a in self._pick(ground, self.prosecution):
            if a not in self.p_order:
                self.p_order.append(a)
            marks.append(f"[P{self.p_order.index(a) + 1}]")
        return marks


class _Ph:
    def __init__(self):
        self.items: list[str] = []

    def __call__(self, value, label: str) -> str:
        if value in (None, "", 0):
            if label not in self.items:
                self.items.append(label)
            return f"[[{label}]]"
        return str(value)


def _blk(kind, text, label=""):
    return {"kind": kind, "label": label, "text": text}


def generate(con: sqlite3.Connection, f: Facts, authority_ids: list[str], today: date | None = None) -> dict:
    today = today or date.today()
    ph = _Ph()
    auths = load_authorities(con, authority_ids)
    refs = _Refs(con, auths)

    category = categorize(f.substance, f.grams) if f.substance and f.grams is not None else None
    limit = default_bail_days(ndps_category=category, ndps_sections=set(f.ndps_sections),
                              death_life_or_min_10yrs=bool(f.death_life_or_min_10yrs))
    if ((category == Category.COMMERCIAL or set(f.ndps_sections) & {"19", "24", "27A"})
            and f.extension_granted and f.extended_deadline and f.arrest_date):
        limit = max(limit, (f.extended_deadline - f.arrest_date).days)
    custody = (today - f.arrest_date).days if f.arrested and f.arrest_date else None
    route = decide_route(
        bailable=f.bailable, arrested=f.arrested, chargesheet_filed=f.chargesheet_filed,
        days_in_custody=custody or 0, default_limit=limit, before_magistrate=bool(f.before_magistrate),
    )
    s37 = s37_applies(category, set(f.ndps_sections))
    court = f.court_name or (HC if route.route in (Route.REGULAR_COURT, Route.ANTICIPATORY) else LOWER)
    prolonged = custody is not None and (custody >= PROLONGED_DAYS or f.trial_delay)

    # ---- heading
    b = [
        _blk("center_bold", court),
        _blk("center", "CRIMINAL PETITION No. [[NUMBER]] of " + str(today.year)),
        _blk("left", "Between:"),
        _blk("left", f"{ph(f.petitioner_name, 'PETITIONER NAME')}{', ' + f.relation if f.relation else ''}   ... PETITIONER (Accused No. {ph(f.accused_no, 'ACCUSED NUMBER')})"),
        _blk("left", "And"),
        _blk("left", f"{f.respondent}   ... RESPONDENT"),
        _blk("center_bold", ROUTE_TITLE[route.route]),
        _blk("para", "The humble petitioner above named respectfully submits as follows:"),
        _blk("center_bold", "FACTS"),
    ]

    # ---- facts
    facts = []
    who = f"The petitioner, {ph(f.petitioner_name, 'PETITIONER NAME')}"
    if f.relation:
        who += f", {f.relation}"
    who += f", aged about {ph(f.age, 'AGE')} years, {ph(f.occupation, 'OCCUPATION')}, is a resident of {ph(f.address, 'ADDRESS')}."
    if f.fixed_residence:
        who += " The petitioner has a permanent residence at the said address and is not likely to abscond."
    facts.append(who)
    facts.append(
        f"The petitioner is arrayed as Accused No. {ph(f.accused_no, 'ACCUSED NUMBER')} in Crime No. {ph(f.crime_no, 'CRIME NO')}/{ph(f.crime_year, 'YEAR')} "
        f"of {ph(f.police_station, 'POLICE STATION')} Police Station, registered for the offences punishable under {ph(f.sections, 'SECTIONS')}."
    )
    if f.arrested:
        facts.append(
            f"The petitioner was arrested on {ph(f.arrest_date.strftime('%d-%m-%Y') if f.arrest_date else '', 'ARREST DATE')} "
            + (f"and has been in judicial custody for {custody} days as on the date of this petition." if custody is not None else "and the custody period must be confirmed from the remand record.")
        )
    else:
        facts.append("The petitioner apprehends arrest by the police in connection with the said crime.")
    if category:
        small, commercial = NDPS_QUANTITY[f.substance.lower().replace("hashish", "charas")]
        facts.append(
            f"The allegation is that {f.grams:g} grams of {f.substance} was seized. Under the table of small and commercial quantities, "
            f"{f.substance} up to {small:g} grams is a small quantity and {commercial:g} grams and above is a commercial quantity. "
            f"The quantity alleged is therefore a {category.value} quantity."
        )
    if f.chargesheet_filed is True:
        facts.append("The investigation is complete and the charge sheet has been filed. The trial is pending.")
    elif f.arrested and f.chargesheet_filed is False:
        facts.append("The investigation is pending and no charge sheet has been filed as on the date of this petition.")
    elif f.arrested:
        facts.append("The charge-sheet status must be confirmed from the latest court record.")
    if route.route == Route.DEFAULT and f.arrest_date:
        if f.extension_granted is True:
            deadline_fact = f"The Court extended the investigation deadline to {f.extended_deadline.strftime('%d-%m-%Y') if f.extended_deadline else '[[EXTENDED DEADLINE]]'} under its order."
        elif f.extension_granted is False:
            deadline_fact = "No court-approved extension was recorded in the reviewed papers."
        else:
            deadline_fact = "[[ADVOCATE TO CONFIRM whether a court-approved extension exists]]."
        facts.append(
            f"The period of {limit} days prescribed for completing the investigation expired on "
            f"{deadline(f.arrest_date, limit).strftime('%d-%m-%Y')}. {deadline_fact} "
            "[[ADVOCATE TO CONFIRM the charge-sheet filing date and default-bail application timing]]."
        )
    facts.append(f.earlier_bail.strip() or ph("", "EARLIER BAIL HISTORY"))
    if f.extra_facts.strip():
        facts.append(f.extra_facts.strip())
    for i, t in enumerate(facts, 1):
        b.append(_blk("numbered", t, f"{i}."))

    # ---- grounds
    b.append(_blk("center_bold", "GROUNDS"))
    grounds: list[tuple[str, str]] = []  # (short title for the note, text)
    if f.denies_allegations:
        grounds.append(("Denies allegations", "The petitioner is innocent and has been falsely implicated. The petitioner denies the allegations made in the case."))
    if s37:
        basis = f.s37_basis.strip() or ph("", "BASIS FOR REASONABLE GROUNDS UNDER SECTION 37")
        reasons = []
        if category == Category.COMMERCIAL:
            reasons.append("the alleged commercial quantity")
        if set(f.ndps_sections) & {"19", "24", "27A"}:
            reasons.append("charged NDPS section(s) " + ", ".join(sorted(set(f.ndps_sections) & {"19", "24", "27A"})))
        trigger = " and ".join(reasons) or "the charged NDPS offence"
        text = (
            f"Section 37 of the NDPS Act applies because of {trigger}. The Court has to be satisfied that there are "
            f"reasonable grounds for believing that the petitioner is not guilty and is not likely to commit any offence while on bail. {basis}"
            + refs.cite("s37")
        )
        if prolonged:
            text += (
                f" The petitioner has been in custody for {custody or '[[CUSTODY DAYS]]'} days and the trial is not likely to conclude soon. "
                "The rigour of section 37 does not bar bail where incarceration has been prolonged." + refs.cite("prolonged")
            )
        grounds.append(("Section 37 NDPS", text))
    elif category:
        grounds.append((
            "Section 37 not applicable",
            f"The quantity alleged is a {category.value} quantity. Section 37 of the NDPS Act does not apply, and the petition is to be decided on the ordinary principles of bail."
            + refs.cite("bail_not_punishment"),
        ))
    if f.s67_statement_only:
        grounds.append((
            "Section 67 statement",
            "The prosecution relies on a statement recorded under section 67 of the NDPS Act. Such a statement cannot be used as a confession against the petitioner." + refs.cite("s67"),
        ))
    if prolonged and not s37:
        grounds.append((
            "Prolonged custody",
            f"The petitioner has been in custody for {custody or '[[CUSTODY DAYS]]'} days and the trial is not likely to conclude soon. Continued detention infringes the petitioner's right under Article 21 of the Constitution."
            + refs.cite("prolonged"),
        ))
    if route.route == Route.DEFAULT:
        grounds.append((
            "Default bail",
            "The petitioner became entitled to default bail on the expiry of the statutory period without a charge sheet. This is an indefeasible right, and the petitioner is ready to furnish bail."
            + refs.cite("default"),
        ))
    if route.route == Route.ANTICIPATORY:
        grounds.append((
            "Anticipatory bail",
            "The petitioner seeks protection from arrest. [[ADVOCATE TO ADD: cooperation, custodial interrogation, and case-specific reasons]]. The power to grant anticipatory bail is discretionary." + refs.cite("anticipatory") + refs.cite("arrest"),
        ))
    if route.route != Route.DEFAULT:
        grounds.append((
            "Bail not punishment",
            "The object of bail is to secure the presence of the accused at the trial, not to punish. Pre-trial detention should not become punishment." + refs.cite("bail_not_punishment"),
        ))
    if f.chargesheet_filed is True:
        grounds.append(("Charge sheet filed", "The charge sheet has been filed. [[ADVOCATE TO CONFIRM: whether further custody is required and the evidence is secured]]."))
    personal = []
    if f.no_antecedents:
        personal.append("The petitioner has no previous criminal antecedents.")
    if f.cooperating:
        personal.append("The petitioner undertakes to cooperate with the investigation and the trial, not to tamper with evidence or influence witnesses, and to abide by any conditions imposed by this Hon'ble Court, and is ready to furnish sureties.")
    if personal:
        grounds.append(("Personal circumstances", " ".join(personal)))
    for i, (_, t) in enumerate(grounds):
        b.append(_blk("lettered", t, f"({chr(65 + i)})"))

    # ---- prayer
    pl = f"Crime No. {ph(f.crime_no, 'CRIME NO')}/{ph(f.crime_year, 'YEAR')} of {ph(f.police_station, 'POLICE STATION')} Police Station"
    prayer = {
        Route.REGULAR_COURT: f"enlarge the petitioner on bail in {pl}, pending trial, on such conditions as this Hon'ble Court deems fit",
        Route.REGULAR_MAGISTRATE: f"enlarge the petitioner on bail in {pl}, pending trial, on such conditions as this Court deems fit",
        Route.BAILABLE: f"release the petitioner on bail in {pl} on the bond the Court considers proper",
        Route.ANTICIPATORY: f"direct that, in the event of arrest in {pl}, the petitioner be released on bail on such conditions as this Hon'ble Court deems fit",
        Route.DEFAULT: f"declare that the petitioner is entitled to default bail in {pl} and direct release on the petitioner furnishing bail bonds",
    }[route.route]
    b.append(_blk("center_bold", "PRAYER"))
    b.append(_blk("para", f"It is therefore prayed that this Court may be pleased to {prayer}, and pass such other order as it deems fit in the interest of justice."))
    b.append(_blk("left", f"Place: [[PLACE]]          Date: {today.strftime('%d-%m-%Y')}"))
    b.append(_blk("right", "Advocate for the Petitioner"))

    # ---- objections
    objections = _objections(f, route.route, category, s37, custody, prolonged, refs, ph)

    petition_text = _to_text(b)
    # ---- authorities tables
    table = sorted(refs.rows, key=lambda r: (r["n"], r["ground"]))
    seen, dedup = set(), []
    for r in table:
        k = (r["n"], r["ground"])
        if k not in seen:
            seen.add(k)
            dedup.append(r)
    p_table = [{"n": f"P{i}", "id": a.id, "name": a.name, "citation": a.citation, "proposition": a.holding or "prosecution side"}
               for i, a in enumerate(refs.p_order, 1)]

    note = _note(f, route, category, s37, custody, limit, grounds, objections, refs, today, ph)
    full_text = petition_text + "\n" + "\n".join(o["objection"] + " " + o["reply"] for o in objections)
    guard = check_draft(con, full_text, n_refs=len(refs.order), n_prosecution_refs=len(refs.p_order),
                        allowed_ids=[a.id for a in auths])

    warnings = [rules_metadata(today)["notice"]]
    wanted = {"s37": s37, "prolonged": prolonged, "default": route.route == Route.DEFAULT,
              "anticipatory": route.route == Route.ANTICIPATORY, "s67": f.s67_statement_only,
              "bail_not_punishment": route.route != Route.DEFAULT}
    for g in sorted(refs.missing & {k for k, v in wanted.items() if v}):
        warnings.append(f"No authority selected for: {g.replace('_', ' ')}. Search the library and pick one.")
    unused = [a.name for a in auths if a not in refs.order and a not in refs.p_order]
    if unused:
        warnings.append("Selected but not cited in the draft: " + "; ".join(unused))
    unverified = [a.name for a in auths if not a.verified]
    if unverified:
        warnings.append(f"{len(unverified)} authorit{'y is' if len(unverified) == 1 else 'ies are'} not yet verified by an advocate. Check every citation and paragraph against the official report before filing.")

    placeholders = sorted(set(re.findall(r"\[\[([^\]]+)\]\]", full_text + court + "\n".join(x["text"] for x in note))))
    return {
        "route": {"route": route.route.value, "bnss": route.bnss, "crpc": route.crpc, "label": route.label},
        "category": category.value if category else None,
        "s37": s37,
        "custody_days": custody,
        "default_bail_limit_days": limit,
        "default_bail_days_left": days_left(f.arrest_date, limit, today) if f.arrest_date and f.arrested and not f.chargesheet_filed else None,
        "petition": b,
        "text": petition_text,
        "authorities": dedup,
        "prosecution_authorities": p_table,
        "objections": objections,
        "note": note,
        "placeholders": placeholders,
        "warnings": warnings,
        "guard": {"ok": guard.ok, "issues": [i.__dict__ for i in guard.issues]},
        "accuracy": rules_metadata(today),
    }


def _objections(f, route, category, s37, custody, prolonged, refs: _Refs, ph) -> list[dict]:
    out = []

    def add(objection, reply, *grounds):
        marks = "".join(refs.cite(g) for g in grounds)
        out.append({"objection": objection, "reply": reply + marks})

    if s37:
        pm = refs.cite_prosecution("s37")
        reply = "Section 37 is not an absolute bar. The Court only has to find reasonable grounds at the bail stage. " + (
            f"The petitioner has been in custody for {custody if custody is not None else '[[CUSTODY DAYS]]'} days and the trial is not likely to end soon." if prolonged else "[[ADVOCATE TO COMPLETE: why the twin conditions are met here]]"
        )
        if pm:
            reply += f" The prosecution may rely on {', '.join(pm)}. Distinguish on facts: [[ADVOCATE TO COMPLETE: how those cases differ]]."
        trigger = "the alleged commercial quantity" if category == Category.COMMERCIAL else "charged NDPS section(s) " + ", ".join(sorted(set(f.ndps_sections) & {"19", "24", "27A"}))
        add(f"Section 37 NDPS applies because of {trigger}.", reply, "s37", "prolonged")
    add("The offence is grave and a menace to society, so bail should be refused.",
        "Gravity of the charge alone is not a ground to refuse bail. Bail is not to be withheld as a punishment.", "bail_not_punishment")
    if f.arrested:
        add("The petitioner may abscond or tamper with witnesses if released.",
            ("The petitioner has a fixed residence" if f.fixed_residence else "[[ADVOCATE TO CONFIRM: residence and ties to the jurisdiction]]")
            + (", is ready to give sureties" if f.cooperating else "")
            + (" and will abide by any conditions the Court imposes." if f.cooperating else ". [[ADVOCATE TO ADD suitable undertakings/conditions]]."))
    if f.arrested and not f.chargesheet_filed and route != Route.DEFAULT:
        add("The investigation is at an early stage and custodial interrogation is needed.",
            "The seizure is already made and the material evidence is with the police. [[ADVOCATE TO COMPLETE: why custody is no longer needed]]")
    if f.antecedents.strip():
        add("The petitioner has criminal antecedents.", f"{f.antecedents.strip()} [[ADVOCATE TO COMPLETE: status of those cases]]")
    if f.s67_statement_only:
        add("A statement under section 67 NDPS implicates the petitioner.",
            "A statement recorded under section 67 of the NDPS Act cannot be used as a confession against the accused.", "s67")
    if route == Route.DEFAULT:
        add("A charge sheet was filed, or an extension was granted, so there is no default.",
            "The right to default bail accrued on the expiry of the statutory period. [[ADVOCATE TO CONFIRM: petition filed before the charge sheet or extension]]", "default")
    return out


def _note(f, route, category, s37, custody, limit, grounds, objections, refs: _Refs, today, ph) -> list[dict]:
    n = [_blk("title", "ARGUMENT NOTE (one page)")]
    n.append(_blk("para", f"Case: {f.petitioner_name or '[[PETITIONER NAME]]'}, Crime No. {f.crime_no or '[[CRIME NO]]'}/{f.crime_year or '[[YEAR]]'} of {f.police_station or '[[POLICE STATION]]'} PS. Offences: {f.sections or '[[SECTIONS]]'}."))
    st = f"Route: {route.label}, BNSS {route.bnss} (CrPC {route.crpc})."
    if f.arrested:
        st += f" In custody {custody} days." if custody is not None else " Custody period needs confirmation from the remand record."
    if category:
        st += f" Quantity: {category.value}."
    if s37 is True:
        st += " Section 37 applies under the recorded quantity/sections."
    elif f.substance or f.ndps_sections:
        st += " Section 37 status: not triggered under the recorded rules." if s37 is False else " Section 37 status needs quantity/section review."
    n.append(_blk("para", st))
    n.append(_blk("heading", "Points to argue"))
    for i, (title, text) in enumerate(grounds, 1):
        marks = " ".join(sorted(set(re.findall(r"\[\d+\]", text))))
        n.append(_blk("bullet", f"{title}. {marks}".strip(), f"{i}."))
    n.append(_blk("heading", "Authorities to hand up"))
    for i, a in enumerate(refs.order, 1):
        n.append(_blk("bullet", f"[{i}] {a.name}, {a.citation or 'citation to add'}", "-"))
    for i, a in enumerate(refs.p_order, 1):
        n.append(_blk("bullet", f"[P{i}] (prosecution may cite) {a.name}, {a.citation or 'citation to add'}", "-"))
    n.append(_blk("heading", "Expect these objections"))
    for o in objections:
        n.append(_blk("bullet", o["objection"], "-"))
    n.append(_blk("para", "Ask: enlarge on bail on such conditions as the Court deems fit."))
    return n


def _to_text(blocks: list[dict]) -> str:
    out = []
    for x in blocks:
        out.append((x["label"] + " " if x["label"] else "") + x["text"])
    return "\n\n".join(out)
