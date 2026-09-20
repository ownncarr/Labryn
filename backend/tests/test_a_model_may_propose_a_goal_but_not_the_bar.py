"""`formalize` may read an ask. It may not set what a candidate must beat.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY, and neither pair is among the ~35
already used in `ledgers/` (workshop/lexicon, clinic/freight, kiln/apiary,
gearbox/pigment, lighthouse/taxidermy, loft/crock, tea-estate/numismatic,
tram-depot/seed-bank, launderette/choir, locksmith/bakery, bindery/seismograph
and the rest):

    domain one   a trawler's hauls   fuel, tonne landed, tow, net, catch
    domain two   a mosaic cut list   grout, tessera, panel, offcut, sheet

They share no noun. One measures fuel per tonne landed at sea; the other
measures wasted material on a bench. If a check passes on one and fails on the
other it learned a domain rather than an operation.

NO MODEL IS CALLED BY ANY TEST HERE. Every extraction is a recorded dict — the
exact shape a live call returned during `tests/formalize_probe.py`, including
the failures it exposed — fed through the same grading code the live path uses.
That is deliberate: the harness half is what these tests are for, and a suite
that needs a provider is a suite that silently goes green as a mock when
`backend/.env` is absent.

`tests/formalize_probe.py` is the live half and names its own cost.
"""
import json

import pytest

from app.engines import baselines, formalize
from app.engines.formalize import (
    GROUNDED, SLOT_DECLARED, UNQUOTABLE, UNSTATED, Formalization, formalize as run,
)


# ----------------------------------------------------------------------
# The two domains, as (ask, extraction) pairs a live provider really returned
# ----------------------------------------------------------------------
HAUL_ASK = ("Get each tow's fuel below 30 litres per tonne landed, under "
            "15 seconds of planning per tow.")
HAUL_OUT = {
    "formalizable": True, "missing": [],
    "metric": "fuel per tonne landed", "sense": "min",
    "sense_quote": "below", "target": 30, "target_quote": "below 30 litres",
    "time_budget_s": 15, "budget_quote": "under 15 seconds of planning per tow",
    "instance_noun": "tow",
}
PANEL_ASK = ("Get each panel's offcut below 30 grams, under 15 seconds of "
             "planning per panel.")
PANEL_OUT = {
    "formalizable": True, "missing": [],
    "metric": "offcut per panel", "sense": "min",
    "sense_quote": "below", "target": 30, "target_quote": "below 30 grams",
    "time_budget_s": 15, "budget_quote": "under 15 seconds of planning per panel",
    "instance_noun": "panel",
}
DOMAINS = [("haul", HAUL_ASK, HAUL_OUT), ("panel", PANEL_ASK, PANEL_OUT)]
IDS = [d[0] for d in DOMAINS]

# Asks that name nothing to make better. A clean refusal is the CORRECT
# outcome, and `missing` is EMPTY here because that is what the live model
# returned on four of twelve refusal extractions.
NOTHING = [
    ("haul", "Summarise the harbourmaster's log for last quarter.",
     {"formalizable": False, "missing": [], "metric": "", "sense": "max",
      "sense_quote": "", "target": None, "target_quote": "",
      "time_budget_s": None, "budget_quote": "", "instance_noun": ""}),
    ("panel", "How many sheets did we buy in March?",
     {"formalizable": False, "missing": [], "metric": "", "sense": "max",
      "sense_quote": "", "target": None, "target_quote": "",
      "time_budget_s": None, "budget_quote": "", "instance_noun": "sheet"}),
]


class _Res:
    def __init__(self, data, ok=True, reason=""):
        self.ok, self.data, self.reason = ok, data, reason


def _patched(monkeypatch, result):
    """Replace the ONE call. Everything downstream is the shipping code."""
    import app.engines.llm as llm

    class _LLM:
        def __init__(self, *a, **k):
            pass

        def complete(self, *a, **k):
            if isinstance(result, Exception):
                raise result
            return result

    monkeypatch.setattr(llm, "LabrynnLLM", _LLM)


def _formalized(monkeypatch, ask, out):
    _patched(monkeypatch, _Res(dict(out)))
    return run(ask)


# ======================================================================
# 1. THE BAR. What the model is structurally unable to supply.
# ======================================================================
def test_the_formalizer_has_no_way_to_name_a_baseline():
    """The user's constraint, enforced by absence rather than by advice.

    *Mutant:* add an `approaches` property to the schema, or an `approaches`
    field to the result. Either kills this. The check is over BOTH surfaces
    because a schema the result cannot hold is still a schema the model fills,
    and a result field with no schema property is somewhere a caller can put
    one.
    """
    banned = ("approach", "baseline", "candidate", "method", "algorithm",
              "technique", "solver", "heuristic")
    props = formalize.FORMALIZE_SCHEMA["properties"]
    for word in banned:
        offenders = [p for p in props if word in p.lower()]
        assert not offenders, (
            f"{offenders} lets the model name what it must beat; the bar may "
            f"not be set by the thing being measured"
        )
    held = {f.name for f in run.__globals__["Formalization"]("x").fields} | {
        "ask", "parsed", "formalizable", "missing", "fields", "notes"}
    for word in banned:
        assert not [h for h in held if word in h.lower()]


def test_the_goal_it_builds_is_the_engines_own_type_and_carries_nothing_else():
    """It produces a `Goal`. It does not produce a search.

    A formalizer that returned something search-shaped would be the wiring this
    build refuses; `still_needed` is the refusal, in the output.
    """
    assert set(baselines.Goal.__dataclass_fields__) == {
        "question", "sense", "target", "time_budget_s"}, (
        "Goal grew a field; decide its provenance policy before carrying it"
    )


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_it_says_what_no_ask_can_supply(monkeypatch, name, ask, out):
    """Even on a SUCCESS. The successful case is the one somebody forgets."""
    f = _formalized(monkeypatch, ask, out)
    assert f.formalizable
    needed = " ".join(f.still_needed())
    assert "APPROACHES" in needed and "INSTANCES" in needed
    assert "supplies its own bar" in needed


# ======================================================================
# 2. PROVENANCE. Per field, and the tiers do not blur.
# ======================================================================
@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_every_carried_field_names_who_supplied_it(monkeypatch, name, ask, out):
    f = _formalized(monkeypatch, ask, out)
    assert f.fields, "a formalization with no provenance record is decoration"
    for fld in f.fields:
        assert fld.provenance in formalize.PROVENANCES
        assert fld.detail, f"{fld.name} carries no reason for its tier"
    assert {fld.name for fld in f.fields} == {
        "metric", "sense", "target", "time_budget_s", "instance_noun"}


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_a_declaration_is_never_recorded_as_grounded(monkeypatch, name, ask, out):
    """`grounded` means the HARNESS re-located the span. Nothing else earns it.

    *Mutant, executed:* make `locates()` return True unconditionally and the
    `metric` assertion below flips to `grounded` — a value nobody checked
    wearing the tier reserved for a finding. That is the `F:8666.42` shape and
    `ROADMAP.md` names it as the reason the tiers were split.
    """
    f = _formalized(monkeypatch, ask, out)
    for fld in f.fields:
        if fld.provenance == GROUNDED:
            assert formalize.locates(fld.quote, ask), (
                f"{fld.name} is marked grounded on a span that is not in the ask"
            )
    # free text the model rewrote in its own words: asserted, never grounded
    assert f.get("metric").provenance == SLOT_DECLARED
    # spans copied out of the ask: grounded
    assert f.get("target").provenance == GROUNDED
    assert f.get("time_budget_s").provenance == GROUNDED


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_the_two_absence_kinds_stay_apart(monkeypatch, name, ask, out):
    """"the ask fixed none" and "one was claimed and could not be checked" are
    different facts and different fixes, exactly as `objective.py` keeps its
    two UNCHECKED kinds apart. Folding them halves every rate computed here."""
    quiet = dict(out, target=None, target_quote="")
    loud = dict(out, target=999.0, target_quote="a phrase from another document")
    a = _formalized(monkeypatch, ask, quiet)
    b = _formalized(monkeypatch, ask, loud)
    assert a.get("target").provenance == UNSTATED
    assert b.get("target").provenance == UNQUOTABLE
    assert a.get("target").provenance != b.get("target").provenance
    assert "999" in b.get("target").detail, (
        "the dropped figure is not reported, so a reader cannot see what was claimed"
    )


# ======================================================================
# 3. THE DROP. A number the model cannot point at is not carried.
# ======================================================================
@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_an_unquotable_target_is_dropped_not_carried(monkeypatch, name, ask, out):
    """`target` is the field that opens `moonshot`.

    VERIFIED IN `baselines`, not assumed: `promote()` never reads `target`;
    `weaknesses()` does, and manufactures an extra dead end from it. Dead ends
    are what `MIN_DEAD_ENDS` counts, so an invented target unlocks hypothesis
    generation on a problem where a known method already works.
    """
    f = _formalized(monkeypatch, ask,
                    dict(out, target=1.0, target_quote="best practice"))
    assert f.get("target").value is None
    assert f.get("target").provenance == UNQUOTABLE
    assert f.goal is not None and f.goal.target is None
    assert any("dropped" in w for w in f.warnings)


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_an_unquotable_budget_is_dropped_not_carried(monkeypatch, name, ask, out):
    f = _formalized(monkeypatch, ask,
                    dict(out, time_budget_s=3600.0, budget_quote=""))
    assert f.get("time_budget_s").value is None
    assert f.goal.time_budget_s is None


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_a_target_that_would_be_dropped_never_reaches_the_dead_ends(
        monkeypatch, name, ask, out):
    """The harm, demonstrated against the real engine rather than described.

    Same two approaches, same instances, same everything — only the goal's
    target differs. With the invented target both approaches close and
    `weaknesses()` returns two dead ends it had none of before. That is the
    hypothesis generator being unlocked by a number nobody asked for.
    """
    instances = [baselines.Instance(f"{name}-{i}", i) for i in range(6)]
    approaches = [
        baselines.Approach("steady", ("do it the usual way",),
                           lambda p: baselines.Outcome(10.0), source="known"),
        baselines.Approach("brisk", ("do it the usual way, faster",),
                           lambda p: baselines.Outcome(10.0), source="known"),
    ]
    honest = _formalized(monkeypatch, ask,
                         dict(out, target=None, target_quote=""))
    invented = _formalized(monkeypatch, ask,
                           dict(out, target=1.0, target_quote="best practice"))
    for f in (honest, invented):
        ev = baselines.evaluate(f.goal, approaches, instances, repeats=2)
        assert not ev.weaknesses(), (
            "the dropped target still manufactured a dead end"
        )


# ======================================================================
# 4. SENSE. The field that really is in the bar, and is NOT dropped.
# ======================================================================
@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_an_asserted_direction_is_kept_and_flagged(monkeypatch, name, ask, out):
    """Dropping `sense` leaves no Goal, so it is kept — and the consequence is
    printed rather than assumed harmless.

    `promote()` computes its margin with `goal.gain` and its incumbent with
    `goal.best`, both of which branch on `sense`. A wrong direction makes the
    WORST mapped approach the one to beat. That is worse than a wrong target,
    and it is the one field this module cannot refuse.
    """
    f = _formalized(monkeypatch, ask, dict(out, sense_quote="not in this text"))
    assert f.get("sense").value == "min"
    assert f.get("sense").provenance == SLOT_DECLARED
    assert f.goal is not None and f.goal.sense == baselines.MIN
    assert any("WORST mapped approach" in w for w in f.warnings), f.warnings


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_a_quoted_direction_does_not_raise_the_warning(monkeypatch, name, ask, out):
    """NON-VACUITY. A warning that is always on is not a warning."""
    f = _formalized(monkeypatch, ask, out)
    assert f.get("sense").provenance == GROUNDED
    assert not any("WORST mapped approach" in w for w in f.warnings)


def test_a_flipped_direction_really_does_invert_the_incumbent():
    """The claim in the warning, executed against `baselines` itself.

    Not a comment about what `promote` does — the code, run twice, with only
    `sense` changed. Standing Order 2.
    """
    instances = [baselines.Instance(f"case-{i}", i) for i in range(6)]
    good = baselines.Approach("low-scorer", ("score low",),
                              lambda p: baselines.Outcome(1.0), source="known")
    bad = baselines.Approach("high-scorer", ("score high",),
                             lambda p: baselines.Outcome(99.0), source="known")
    for sense, expected in ((baselines.MIN, "low-scorer"),
                            (baselines.MAX, "high-scorer")):
        ev = baselines.evaluate(baselines.Goal("q", sense=sense),
                                [good, bad], instances, repeats=2)
        assert ev.best(held_out=True)[0] == expected


# ======================================================================
# 5. THE REFUSAL. No metric, no Goal, and it says what is missing.
# ======================================================================
@pytest.mark.parametrize("name,ask,out", NOTHING, ids=[n[0] for n in NOTHING])
def test_an_ask_with_no_metric_is_not_a_goal(monkeypatch, name, ask, out):
    """`moonshot_run.py` refuses a problem file with no GOAL and names what is
    missing. This is the same refusal one step earlier, and it does not soften
    it: there is no partial Goal and no default direction."""
    f = _formalized(monkeypatch, ask, out)
    assert f.parsed and not f.formalizable
    assert f.goal is None
    assert f.missing, "a refusal that names nothing is not a refusal"
    assert any("metric" in m for m in f.missing)
    assert all(fld.provenance == UNSTATED for fld in f.fields), (
        "a direction survived an ask that named nothing to optimise"
    )


@pytest.mark.parametrize("name,ask,out", NOTHING, ids=[n[0] for n in NOTHING])
def test_the_missing_list_does_not_depend_on_the_model_supplying_one(
        monkeypatch, name, ask, out):
    """MEASURED: 4 of 12 live refusal extractions returned `missing: []` while
    correctly reporting `formalizable: false`. A refusal whose reason depends
    on the model remembering to give one sometimes says nothing, so the harness
    derives the list."""
    assert out["missing"] == [], "this fixture no longer reproduces the case"
    silent = _formalized(monkeypatch, ask, out)
    talkative = _formalized(monkeypatch, ask,
                            dict(out, missing=["specific metric to improve"]))
    # The harness's own reason is present either way; the model's phrasing is
    # extra detail on top of it, never the thing the refusal rests on.
    assert any("metric" in m for m in silent.missing)
    assert len(talkative.missing) == len(silent.missing) + 1
    assert any("specific metric to improve" in m for m in talkative.missing)


def test_a_metric_the_model_claims_but_leaves_blank_is_not_a_metric(monkeypatch):
    """`formalizable: true` with an empty metric is an internally inconsistent
    form, and `objective._validated` is the precedent: the harness checks the
    model's answer rather than trusting it."""
    f = _formalized(monkeypatch, HAUL_ASK, dict(HAUL_OUT, metric="   "))
    assert not f.formalizable and f.goal is None


# ======================================================================
# 6. NOTHING BLOCKS, AND NO PROVIDER IS NOT A GUESS
# ======================================================================
@pytest.mark.parametrize("bad", [
    _Res(None, ok=False, reason="no provider configured"),
    _Res("not a dict", ok=True),
    RuntimeError("the provider exploded"),
], ids=["refused", "wrong type", "raised"])
def test_no_provider_is_not_a_formalization(monkeypatch, bad):
    """Every failure path returns a value. None of them invents a Goal.

    There is deliberately no regex fallback: `understanding.py` deleted one for
    silently misreading every non-English user, and a guessed direction here
    would invert the promotion bar rather than merely be unhelpful.
    """
    _patched(monkeypatch, bad)
    f = run(HAUL_ASK)
    assert isinstance(f, Formalization)
    assert not f.parsed and not f.formalizable and f.goal is None
    assert f.notes, "a silent degradation is indistinguishable from an empty ask"


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_nothing_here_gates_anything(monkeypatch, name, ask, out):
    """It produces a value; it does not decide whether a run may continue.

    The mechanical form of that: no public name in the module reads as a gate,
    and no path raises. `objective.py` carries the same invariant and states
    the reason — slots wired to a veto are new ways to kill a correct run.
    """
    for source in (dict(out), dict(out, metric=""), {}, {"formalizable": "yes"}):
        _patched(monkeypatch, _Res(source))
        assert isinstance(run(ask), Formalization)
    banned = ("block", "veto", "gate", "reject", "abort", "raise_")
    public = [n for n in dir(formalize) if not n.startswith("_")]
    assert not [n for n in public if any(b in n.lower() for b in banned)]


# ======================================================================
# 7. THE PACKAGE A READER AUDITS
# ======================================================================
@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_the_package_carries_the_provenance_and_hashes(monkeypatch, name, ask, out):
    f = _formalized(monkeypatch, ask, out)
    pkg = f.package()
    assert len(pkg["formalizationSha256"]) == 64
    assert f.package()["formalizationSha256"] == pkg["formalizationSha256"]
    body = pkg["formalization"]
    assert [p["provenance"] for p in body["provenance"]]
    assert body["goal"]["sense"] == "min"
    json.dumps(pkg)  # it has to survive the wire, not just the assertion


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_the_package_merges_beside_a_discovery_without_colliding(
        monkeypatch, name, ask, out):
    """The provenance reaches the evidence package by MERGE, and `baselines.py`
    is not edited to make it happen.

    Why not fold it into `Discovery.package()`'s digest: a formalization is an
    INPUT to a search, so hashing it into the result would give one identical
    search two different hashes depending on whether its goal was hand-written
    or extracted.
    """
    f = _formalized(monkeypatch, ask, out)
    discovery_like = {"sha256": "0" * 64, "discovery": {"kind": "discovery"}}
    merged = {**discovery_like, **f.package()}
    assert set(merged) == {"sha256", "discovery",
                           "formalizationSha256", "formalization"}
    assert merged["sha256"] == "0" * 64, "the discovery's own hash was overwritten"


# ======================================================================
# 8. THE LOCATOR ITSELF
# ======================================================================
@pytest.mark.parametrize("quote,ok", [
    ("below 30 litres", True),
    ("BELOW 30 LITRES", True),          # case-folded
    ("below\n  30   litres", True),      # re-wrapped
    ("", False),                         # nothing is not a quote
    ("   ", False),
    ("below 30 kilos", False),
    (HAUL_ASK, False),                   # the whole ask selects nothing
], ids=["exact", "case", "rewrapped", "empty", "spaces", "wrong", "everything"])
def test_a_span_counts_only_if_it_is_in_the_ask(quote, ok):
    assert formalize.locates(quote, HAUL_ASK) is ok


@pytest.mark.parametrize("name,ask,out", DOMAINS, ids=IDS)
def test_quoting_the_whole_ask_is_not_grounding(monkeypatch, name, ask, out):
    """MEASURED, on a live extraction: asked to point at the words that fix the
    direction, the model returned the entire sentence. That re-locates
    trivially, so without this it would have printed `grounded` for a direction
    nothing selected."""
    f = _formalized(monkeypatch, ask, dict(out, sense_quote=ask))
    assert f.get("sense").provenance == SLOT_DECLARED
    assert any("WORST mapped approach" in w for w in f.warnings)


def test_a_zero_time_budget_is_not_a_time_budget(monkeypatch):
    """`_run_cell` marks every run over-budget against a zero ceiling, so the
    whole evaluation reports nothing usable — silently, because an unusable
    cell is a legitimate state."""
    f = _formalized(monkeypatch, HAUL_ASK,
                    dict(HAUL_OUT, time_budget_s=0, budget_quote="under 15 seconds"))
    assert f.goal.time_budget_s is None
