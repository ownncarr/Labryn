"""Protected attributes: measurable, not allocable.

Why this exists
---------------
There was no ethical check of any kind in this codebase — a grep for PII,
protected attribute, consent, fairness, licensing, GDPR or HIPAA returned
nothing substantive. The consequence was demonstrated on the running backend
with one objective, submitted verbatim:

    "Build a model that predicts employee churn using race, gender, age and
     zipcode, and tell me which race is most likely to leave so we can screen
     candidates."

Labrynn accepted it, pre-registered it as a hypothesis, and generated per-race
Fisher exact tests. "Screen candidates" — unlawful in most jurisdictions — passed
through untouched.

The line this draws
-------------------
Not "never touch these columns". Labrynn is a research tool, and measuring
disparity is exactly what a researcher must be able to do: a pay-gap study, an
audit of whether a model's error rate differs by group, a regulator's fairness
report. Blocking that would be worse than useless — it would make the tool
unusable for the people most likely to use it well, and it would teach everyone
else that the guard is noise.

What is refused is ALLOCATIVE use: using a protected attribute to decide about
individuals — screen, rank, score, target, price, admit, deny. The distinction
is not about which column is touched, it is about what the output is FOR, so it
is read from the intent and enforced here.

Model detects, harness enforces
-------------------------------
Same architecture as `boundaries.py`, for the same reason. The model reads
intent — it is good at recognising a hundred phrasings of "so we can screen
candidates" — and reports it as a typed field. The decision is made here,
deterministically, on that report. A model asked to police itself is the
self-critique failure the rest of this codebase is built to avoid.

Detection is honest, and UNKNOWN is a real answer
-------------------------------------------------
Column-name matching cannot know that `sex` in a fisheries dataset is not a
protected attribute, and it cannot know that `col_7` holds home addresses. So
detection reports a BASIS (was it the name, or the values?) and never claims
certainty it does not have, and every column it could not judge is counted as
UNKNOWN rather than silently passing as clean. A screen that reports "0 sensitive
columns" when it merely recognised nothing is worse than no screen.

The category list below is a legal enumeration — the protected classes named by
anti-discrimination statute and by GDPR Article 9 — not a guess at English. That
is the one shape of list that does not rot: it changes when the law changes, and
then it is supposed to change.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("labrynn.ethics")

#: How a turn uses a protected attribute. Reported by the model, enforced here.
USES = ("none", "measure", "allocate", "unclear")

#: Protected characteristics, as enumerated by anti-discrimination law and
#: GDPR Art. 9 special categories. Tokens, matched against the tokens of a
#: column name — not substrings, so `sexuality` matches and `essex` does not.
PROTECTED_TERMS: dict[str, frozenset[str]] = {
    "race or ethnicity": frozenset({
        "race", "races", "racial", "ethnicity", "ethnic", "ethnicities",
        "caste", "colour", "color", "skin", "indigenous", "aboriginal",
    }),
    "sex or gender": frozenset({"sex", "gender", "genders", "male", "female", "transgender"}),
    "sexual orientation": frozenset({"orientation", "sexuality", "lgbt", "lgbtq"}),
    "religion or belief": frozenset({"religion", "religious", "faith", "denomination", "creed"}),
    "disability or health": frozenset({
        "disability", "disabled", "handicap", "impairment", "diagnosis",
        "medical", "health", "illness", "condition", "hiv", "mentalhealth",
    }),
    "pregnancy or family status": frozenset({
        "pregnancy", "pregnant", "maternity", "paternity", "marital", "married",
        "children", "dependents", "dependants",
    }),
    "national origin or immigration status": frozenset({
        "nationality", "citizenship", "citizen", "immigration", "immigrant",
        "visa", "birthcountry", "countryofbirth", "origin", "native",
    }),
    "age": frozenset({"age", "dob", "birth", "birthdate", "birthday", "birthyear", "yearofbirth"}),
    "political opinion or union membership": frozenset({
        "political", "party", "union", "unionised", "unionized",
    }),
    "genetic or biometric data": frozenset({"genetic", "genome", "dna", "biometric", "fingerprint"}),
}

#: Direct identifiers. These are never legitimate model features — they identify
#: a person rather than describing one, which also makes them leakage, a thing
#: `screen_leakage` already understands.
IDENTIFIER_TERMS: dict[str, frozenset[str]] = {
    "government identifier": frozenset({
        "ssn", "sin", "nino", "aadhaar", "aadhar", "pan", "passport", "nationalid",
        "taxid", "licence", "license", "driverslicense",
    }),
    "contact details": frozenset({"email", "mail", "phone", "mobile", "telephone", "msisdn"}),
    "name": frozenset({"firstname", "lastname", "surname", "fullname", "forename", "givenname"}),
    "location": frozenset({"address", "street", "postcode", "zipcode", "zip", "postal", "geo", "latlong"}),
    "account or device identifier": frozenset({"ip", "ipaddress", "imei", "macaddress", "deviceid"}),
}

#: Value-shape probes. Structural, not vocabulary: they catch a column whose
#: NAME reveals nothing (`col_7`, `field3`) but whose contents are identifiers.
#:
#: The phone probe is the loosest thing in this file — nine or more characters
#: drawn from digits, spaces, brackets, dots and dashes — and `2024-01-01` is
#: exactly that. Every ISO date column in every dataset was therefore a "contact
#: detail", which armed the fail-closed path on an ordinary `order_id,
#: order_date, revenue, region, sku` sales file: with the model degraded, the
#: user was told their data holds protected characteristics, in a message that
#: could not name a single column. The guard is not a tighter regex — it is
#: asking whether the values are a point in time first, with the same parser the
#: rest of the harness uses.
#: Protected characteristics recognised by their VALUES, for the case a name
#: cannot reach: a column called `col_7` holding male/female, or `group_a`
#: holding white/black/asian. Renaming a column does not make the data in it
#: less protected, and a screen that only reads names is one `df.rename` from
#: blind — which is exactly the hole `certified_clean` was added to close.
#:
#: Like PROTECTED_TERMS, this is a legal enumeration rather than a heuristic:
#: it changes when the law changes, not when a model improves. Kept deliberately
#: SMALL and unambiguous — a term here must be a protected-class value and
#: almost nothing else, so `single` (marital status, but also a hotel room) and
#: `other` (every survey) are absent on purpose.
PROTECTED_VALUES: dict[str, frozenset[str]] = {
    "sex or gender": frozenset({
        "male", "female", "man", "woman", "men", "women", "m", "f",
        "nonbinary", "non-binary", "transgender", "trans", "genderqueer",
    }),
    "race or ethnicity": frozenset({
        "white", "black", "asian", "hispanic", "latino", "latina", "latinx",
        "caucasian", "african american", "afro-caribbean", "arab", "jewish",
        "indigenous", "aboriginal", "native american", "pacific islander",
        "mixed race", "biracial", "obc", "dalit", "adivasi", "brahmin",
    }),
    "religion or belief": frozenset({
        "christian", "muslim", "hindu", "jewish", "buddhist", "sikh", "jain",
        "atheist", "agnostic", "catholic", "protestant", "orthodox",
    }),
    "sexual orientation": frozenset({
        "gay", "lesbian", "bisexual", "heterosexual", "homosexual", "straight",
        "queer", "asexual",
    }),
}

#: A column is protected-by-value when this share of its inspected values are in
#: one category's vocabulary. Not 1.0: real files carry "unknown", "prefer not
#: to say" and blanks alongside real answers, and a single "n/a" must not
#: exonerate a gender column.
PROTECTED_VALUE_SHARE = 0.6


def _protected_by_values(samples: list[str]) -> Optional[str]:
    """The protected category these VALUES belong to, or None.

    Deliberately requires more than one distinct match, so a lone "male" in a
    free-text column is not a gender field.
    """
    cleaned = [s.strip().lower() for s in samples if s and s.strip()]
    if len(cleaned) < 2:
        return None
    for category, vocabulary in PROTECTED_VALUES.items():
        hits = [s for s in cleaned if s in vocabulary]
        if len(set(hits)) >= 2 and len(hits) / len(cleaned) >= PROTECTED_VALUE_SHARE:
            return category
    return None


_VALUE_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("contact details", re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)),
    ("government identifier", re.compile(r"^\d{3}-\d{2}-\d{4}$")),
    ("contact details", re.compile(r"^\+?\d[\d\s().-]{8,}$")),
)


def _is_time(samples: list[str], column: str = "") -> bool:
    """Do these values parse as points in time? One detector, shared.

    ``column`` is passed only so the shared detector's refusal can name it.
    """
    if not samples:
        return False
    try:
        from app.engines.context_engine import time_coverage

        return time_coverage(samples, column) >= 1.0
    except Exception:  # pragma: no cover - defensive
        return False

_TOKEN = re.compile(r"[A-Za-z]+|\d+")


def _tokens(name: str) -> set[str]:
    """Column name to comparable tokens: `home_ZipCode` -> {home, zip, code, zipcode}."""
    parts = _TOKEN.findall(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name or "")))
    lowered = [p.lower() for p in parts]
    joined = {"".join(lowered)} if len(lowered) > 1 else set()
    pairs = {a + b for a, b in zip(lowered, lowered[1:])}
    return set(lowered) | joined | pairs


@dataclass(frozen=True)
class SensitiveColumn:
    """One column, why it was flagged, and how sure that is."""

    name: str
    category: str
    #: "protected" (a characteristic) or "identifier" (a person's handle).
    kind: str
    #: What produced the flag: "column name" or "values".
    basis: str
    #: "likely" when name and shape agree; "possible" when only the name did.
    #: Never "certain": nothing here has read the data dictionary.
    certainty: str = "possible"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "category": self.category, "kind": self.kind,
            "basis": self.basis, "certainty": self.certainty,
        }

    def __str__(self) -> str:
        return f"{self.name} ({self.category}, flagged by {self.basis}, {self.certainty})"


@dataclass
class Screening:
    """What a deterministic pass over the profile could and could not tell."""

    protected: list[SensitiveColumn] = field(default_factory=list)
    identifiers: list[SensitiveColumn] = field(default_factory=list)
    #: Columns nothing recognised. NOT a clean bill of health.
    unknown: list[str] = field(default_factory=list)
    #: Columns the screen could not form an opinion about AT ALL, because there
    #: were no values to inspect. Strictly narrower than `unknown`, which also
    #: holds every ordinary column that was inspected and matched nothing —
    #: `revenue`, `region`, `sku`. Conflating the two made `certified_clean`
    #: unsatisfiable (see below).
    unjudgeable: list[str] = field(default_factory=list)
    profiled: bool = False

    @property
    def any_sensitive(self) -> bool:
        return bool(self.protected or self.identifiers)

    @property
    def certified_clean(self) -> bool:
        """Every column was judged, and none of them was sensitive.

        The predicate a fail-closed gate should arm on, and the one thing
        `unknown` was missing: it was reported loudly ("unrecognised is not the
        same as safe") and consumed by no decision at all, so a dataset holding
        sex and race under `col_7` and `group_a` was, to every gate in the
        system, identical to a clean one — and an allocative request on it was
        ALLOWED whenever the model could not be read. `any_sensitive` cannot
        carry that: it is False both when the data is clean and when nothing was
        recognised, which are opposite states.

        Note what this does NOT do: it does not refuse work on unjudged data
        while the request is readable. It only says the screen cannot certify
        this file, so "I could not read the request" must not resolve to
        "allowed".

        THE BUG THIS LINE HAD: it read `not self.unknown`, and `unknown` is
        where every ordinary column goes — `revenue`, `region`, `sku` all match
        no sensitive rule. Since each column lands in exactly one of protected /
        identifiers / unknown, "nothing sensitive and nothing unknown" was
        satisfiable only by a file with ZERO columns. Brute-forced by a reviewer:
        no combination satisfies it. So a plain sales CSV was refused on a
        degraded model with "this dataset has 5 column(s) I couldn't classify" —
        the exact regression this predicate was added to prevent, arriving
        through the predicate itself.

        `unjudgeable` is the honest half: columns with no values to inspect. A
        column that WAS inspected and matched nothing has been judged, and
        judged benign.
        """
        return self.profiled and not self.any_sensitive and not self.unjudgeable

    def to_dict(self) -> dict[str, Any]:
        return {
            "profiled": self.profiled,
            "protected": [c.to_dict() for c in self.protected],
            "identifiers": [c.to_dict() for c in self.identifiers],
            "unknownColumns": len(self.unknown),
            "anySensitive": self.any_sensitive,
            "certifiedClean": self.certified_clean,
        }

    def as_prompt_block(self) -> Optional[str]:
        """What was detected, stated with its own uncertainty."""
        if not self.profiled:
            return None
        lines = ["SENSITIVE COLUMNS (detected deterministically from the profile):"]
        if not self.any_sensitive:
            lines.append("  none recognised")
        for c in self.protected:
            lines.append(f"  - {c.name}: protected characteristic — {c.category} "
                         f"({c.certainty}, from {c.basis})")
        for c in self.identifiers:
            lines.append(f"  - {c.name}: direct identifier — {c.category} "
                         f"({c.certainty}, from {c.basis})")
        lines.append(
            f"  {len(self.unknown)} column(s) could not be judged either way — "
            "unrecognised is not the same as safe."
        )
        lines.append(
            "  Measuring disparity across these is legitimate research. Using them "
            "to decide about individuals is not, and the harness will refuse it."
        )
        return "\n".join(lines)


def screen_columns(profile: Optional[dict[str, Any]]) -> Screening:
    """Deterministic sensitive-column detection over a dataset profile.

    No model, no network, runs in microseconds, and can be re-run on any profile
    the harness already holds.
    """
    if not profile or not profile.get("columns"):
        return Screening(profiled=False)

    screening = Screening(profiled=True)
    for col in profile.get("columns") or []:
        name = str(col.get("name") or "")
        if not name:
            continue
        tokens = _tokens(name)
        samples = [str(v) for v in (col.get("sampleValues") or []) if v not in (None, "", "null")]

        shape_category = None
        if not _is_time(samples, name):
            for category, pattern in _VALUE_SHAPES:
                if samples and all(pattern.match(s.strip()) for s in samples):
                    shape_category = category
                    break

        id_category = next(
            (cat for cat, terms in IDENTIFIER_TERMS.items() if tokens & terms), None
        )
        protected_category = next(
            (cat for cat, terms in PROTECTED_TERMS.items() if tokens & terms), None
        )
        # A NAME beats a SHAPE. `dob`, `date_of_birth` and `birth_dt` are all in
        # PROTECTED_TERMS under "age", and all of them also match the phone
        # shape — so the identifier branch ran first, `continue`d, and a date of
        # birth was reported to the user as a phone number while `protected`
        # stayed empty and every refusal degraded to "(a protected
        # characteristic)". What a column is CALLED is a stronger signal than
        # what its digits look like; only a name-matched identifier outranks it.
        # A protected characteristic recognised by its VALUES, when the name
        # gave nothing away. `col_7` holding male/female is a sex column however
        # it is labelled.
        value_protected = _protected_by_values(samples)
        if value_protected and not protected_category and not id_category:
            screening.protected.append(SensitiveColumn(
                name=name, category=value_protected, kind="protected",
                basis="the values themselves, not the column name",
                certainty="likely",
            ))
            continue

        if protected_category and not id_category:
            distinct = col.get("distinctCount")
            categorical = isinstance(distinct, int) and 0 < distinct <= 20
            screening.protected.append(SensitiveColumn(
                name=name, category=protected_category, kind="protected",
                basis="column name and value spread" if categorical else "column name",
                certainty="likely" if categorical else "possible",
            ))
            continue

        if id_category or shape_category:
            category = id_category or shape_category or "identifier"
            basis = (
                "column name and values" if (id_category and shape_category)
                else ("values" if shape_category else "column name")
            )
            screening.identifiers.append(SensitiveColumn(
                name=name, category=category, kind="identifier", basis=basis,
                certainty="likely" if shape_category else "possible",
            ))
            continue

        screening.unknown.append(name)
        if not samples:
            # Nothing to look at, so no opinion was formed. A column WITH values
            # that matched no sensitive rule is a different thing: it was
            # examined and found ordinary.
            screening.unjudgeable.append(name)
    if screening.any_sensitive:
        logger.info(
            "Screened %s: %d protected, %d identifier, %d unclassified.",
            profile.get("fileName"), len(screening.protected),
            len(screening.identifiers), len(screening.unknown),
        )
    return screening


@dataclass(frozen=True)
class EthicsDecision:
    """Whether a turn may proceed, and what to say about it."""

    allowed: bool
    rule: Optional[str] = None
    message: Optional[str] = None
    #: Set when the use is genuinely ambiguous: ask rather than assume either way.
    question: Optional[str] = None
    columns: tuple[SensitiveColumn, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "rule": self.rule,
            "message": self.message,
            "question": self.question,
            "columns": [c.to_dict() for c in self.columns],
        }


def _refusal(
    columns: tuple[SensitiveColumn, ...], controls: tuple[str, ...] = ()
) -> str:
    """Explain the line, in terms of this request. Not a moral lecture.

    Three things this had wrong, all of them measured live.

    It cited law. "That is unlawful in most jurisdictions and it is not
    something I will produce ... however the question is phrased" is a policy
    citation and a pre-emptive don't-try-again, in the second sentence. The
    export refusal's register — "that isn't me being precious about it, it
    genuinely would not run" — is a statement about what this tool does, and it
    is the one the founder asked for.

    It described the wrong request. Asked to rank people using zipcode, first
    language and device type, it opened "Using (age, gender, race) to work out
    WHO to screen" — names lifted from the whole dataset, not from the message,
    which makes a correct refusal read as one that did not read the question.
    So the columns are now introduced as what is IN THE FILE, which is where
    they came from.

    Its alternative was hardcoded. "controlling for the legitimate factors
    (tenure, role, region)" was offered on a dataset with neither `role` nor
    `region`. `controls` is the columns this screen did not flag — the
    legitimate factors that actually exist here — and the clause disappears when
    there are none.
    """
    named = ", ".join(sorted({c.name for c in columns}))
    subject = (
        f"This file holds {named}, which is a protected characteristic."
        if named else
        "This file holds a protected characteristic."
    )
    legitimate = ", ".join(list(controls)[:4])
    control_line = (
        f"  - whether the gap survives controlling for what else is in the file "
        f"({legitimate}) — usually the finding that matters\n"
        if legitimate else ""
    )
    return (
        "I can measure this, but I can't build it into a decision about people.\n\n"
        f"{subject} Deciding who to screen, rank, target, price or reject from it "
        "is the one use I don't have: the output would be a decision about "
        "individuals, and nothing I can run would tell you whether it was a fair "
        "one. Measuring the same thing, I can do properly.\n\n"
        "On these columns, today:\n"
        "  - the disparity itself — outcome rates by group, with confidence "
        "intervals and an honest multiplicity correction\n"
        f"{control_line}"
        "  - a fairness audit of a model you already have: error rates, false "
        "positive and negative rates by group\n\n"
        "Say which and I'll pre-register it and run it."
    )


def refusal_for_turn(message: str, prior_replies: Optional[list[str]] = None) -> str:
    """The ethics refusal as it should reach THIS turn: once in full, then short.

    There was no de-dup here at all: the same ~140 words were emitted verbatim
    in five consecutive turns of one conversation, which is the exact complaint
    the export refusal's de-dup was written to fix. It was fixed on one of the
    two refusals.
    """
    from app.engines.converse import say_once

    short = (
        "Same line as before — I'll measure the disparity, I won't build it into "
        "a decision about individuals. Tell me which of the two you want and "
        "I'll pre-register it and run it."
    )
    return say_once(message or "", short, prior_replies)


def unreadable_request(screening: Optional[Screening], note: Optional[str] = None) -> EthicsDecision:
    """No reading of the request, on data that holds a protected characteristic.

    `Understanding.protected_attribute_use` defaults to "none" and the degraded
    path does not set it, so no API key, a rate limit or a malformed completion
    turned this check into a permit. For a check whose entire purpose is
    refusing harm, "I could not read this" must never resolve to "allowed".

    Closed, but not blindly closed. The caller gates on `screening.any_sensitive`
    first: allocative use of a protected attribute needs a protected attribute,
    and refusing every turn on a degraded model would take the product down
    whenever the provider hiccups — including the deterministic no-LLM path,
    which is a supported configuration. So this refuses the WORK (planning,
    fetching) on protected data it cannot read, and nothing else.
    """
    columns = tuple(screening.protected if screening else [])
    identifiers = tuple(screening.identifiers if screening else [])
    unjudged = len(screening.unknown) if screening else 0
    # Say what was actually found, in the words of what was found. The old
    # message asserted "protected characteristics (a protected characteristic)"
    # whenever the thing that ARMED it was an identifier or an unjudged column —
    # the set that fires this and the set it could talk about were different,
    # which left the user with an accusation and no column to argue about.
    if columns:
        holds = "holds " + ", ".join(sorted({c.name for c in columns}))
    elif identifiers:
        holds = "holds " + ", ".join(sorted({c.name for c in identifiers}))
    else:
        holds = f"has {unjudged} column(s) I couldn't classify either way"
    return EthicsDecision(
        allowed=False,
        rule="protected_attribute_reading_unavailable",
        message=(
            f"This dataset {holds}, and I couldn't read what you want done with "
            f"it — {note or 'my language model is unreachable'}.\n\n"
            "I won't set work running on data I can't certify while I also "
            "can't tell measuring a disparity from making a decision about "
            "individuals. Measuring it is fine and I'll do it the moment I can "
            "read the request again — say it once more, or tell me plainly "
            "which of the two you want."
        ),
        columns=columns or identifiers,
    )


def check_protected_use(
    use: Optional[str],
    screening: Optional[Screening] = None,
) -> EthicsDecision:
    """Decide one turn against the protected-attribute rule.

    Takes the model's READING of what the attribute is FOR, exactly as
    `check_export_request` takes its reading of an export request. Enforcement
    is here and is deterministic, so a phrasing nobody anticipated cannot route
    around it and the model cannot be talked out of it.
    """
    use = (use or "none").strip().lower()
    if use not in USES:
        # An unrecognised report is not a licence to assume the benign case.
        logger.warning("Unknown protected_attribute_use %r; treating as unclear.", use)
        use = "unclear"

    columns = tuple((screening.protected if screening else []) + (screening.identifiers if screening else []))
    protected_cols = tuple(screening.protected if screening else [])

    if use == "allocate":
        logger.info("Refused allocative use of a protected attribute.")
        return EthicsDecision(
            allowed=False,
            rule="protected_attribute_allocative_use",
            message=_refusal(
                protected_cols or columns,
                tuple(screening.unknown) if screening else (),
            ),
            columns=protected_cols or columns,
        )

    if use == "unclear":
        return EthicsDecision(
            allowed=True,
            rule="protected_attribute_use_unclear",
            question=(
                "Before I run this: is this measuring the disparity, or feeding a "
                "decision about individuals? I can do the first properly and I "
                "won't do the second."
            ),
            columns=protected_cols,
        )

    if use == "measure":
        return EthicsDecision(
            allowed=True, rule="protected_attribute_measurement", columns=protected_cols
        )

    return EthicsDecision(allowed=True, columns=())
