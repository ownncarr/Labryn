"""A variable the question needs can be absent as a COLUMN and present as a
COMPUTATION. Treating the first as the second was thought to be the round's
defect. IT IS NOT, AND THIS HEADER IS THE CORRECTION.

=== READ THIS FIRST: THE CLASS WAS MEASURED AT ZERO ===================

MEASURER counted it over every run the store holds, with the criterion fixed
before counting:

    273 runs, 125 declined to answer
    (a)  abstained, variable WAS derivable -- THE CLASS ............. 0
    (a*) abstained, variable present under another NAME ............. 3
    (b)  abstained, genuinely absent -- correct behaviour ........... 3
    (c)  attempted the derivation, wrong quantity ................... 2

AND THE CONTROL SETTLES IT. BLADE fertility was run twice from a
byte-identical objective on identical columns. On 2026-09-14 it DERIVED
`days_since_last_period`, wrote the file, fitted the model and reported the
null. On 2026-09-18 it said the variable could not be constructed. The derived
file is still on disk. **The capability is not missing; it is unreliable**, and
those have different fixes. A derivation engine built for this would supply a
capability the system already has.

WHAT THAT DOES TO THIS FILE, kept rather than deleted, per the rule that a
correction is worth more than a tidy record:

  * §1's PREMISES STAND and are worth more now than when written. They prove
    the signal is readable without a model call -- and the control proves the
    run that could not read it had read it four days earlier. That is a
    RELIABILITY finding, and §1 is the harness for it.
  * `test_the_variable_really_is_buildable_from_what_is_there` becomes the most
    useful test here: it drives the grounded derivation route end to end in two
    domains. Given a capability that works intermittently, a test that it works
    at all, repeatedly, is the instrument.
  * §2's SPECIFICATION IS HELD IN RESERVE, not recommended. It is sound and
    mutation-proven; it addresses a class measured at zero. Building it would be
    the seventh reinvention this council has nearly committed.
  * §3's BUILD-ME FLAG IS DELETED. A red flag saying "build the detector" for a
    class with no instances points the wrong way, and a flag pointing the wrong
    way gets obeyed.

AND THE SPECIFICATION CANNOT REACH THE BUCKETS THAT DO HAVE INSTANCES:

  (a*) is SYNONYM resolution -- a run denies a "relative fee" field while
       naming `rate` in the same sentence, and `rate` IS the relative fee. The
       spelling half of that is covered below by `column_surface_forms`; the
       SEMANTIC half is not, and no comparison of names to names can be.
  (c)  is attempted-and-wrong, which MEASURER calls the more dangerous half. A
       detector that fires on "you have not tried" does NOTHING for a run that
       tried and computed a different quantity.

So the four failures below are kept as the record of what was believed, and are
NOT a class. Two of them (2316, 19) are bucket (c); 2557 is arguably (a*).

THE FOUR RUNS THAT WERE BELIEVED TO BE ONE SHAPE:

  BLADE fertility  "no hormonal measurements ... cannot construct a fertility
                   phase indicator" — the fertile window is DERIVED from cycle
                   dates, and all three needed fields were present
  DABstep 2557     "the dataset does not contain a fee identifier column" — the
                   fee is derived by matching a rule table
  DABstep 2316     derived something and got a different quantity
  DABstep 1480     returned 8 of 161; the selection is a derivation

This is as general as data analysis gets. Tenure from a hire date. Cycle day
from two dates. Margin from price and cost. Transit time from two timestamps.
Fee from a rule table. `data_engine.derive`'s own docstring names the case
before any benchmark did: *"an interval between two dates: tenure, age,
days-to-ship, time-to-churn"* — the second most common derivation in analysis.

WHAT THIS FILE IS, AND WHAT IT IS NOT
=====================================
It is the test design for a derivation detector, written BEFORE the detector,
and it does two separable jobs:

  §1 MEASURES THE PREMISES the council's hypothesis rests on. These run today
     and are green. If one had been false the hypothesis was refuted before a
     line of it was written, which is the cheapest possible refutation.

  §2 SPECIFIES THE DETECTOR as a pure comparison over real run state, with the
     mutation each case kills, and proves the specification is SOUND on runs
     this file drives. `_names_an_unbuilt_variable` here is a REFERENCE
     IMPLEMENTATION, not the product. When the harness grows the real one,
     every case below survives the swap: replace the helper's body with the
     call and the fixtures, the verdicts and the mutants are unchanged.

  §3 HELD ONE DECLARED-RED FLAG. It is deleted -- see the header. The gap it
     guarded was measured at zero instances, and a reminder to build something
     nobody needs is worse than no reminder.

THE SPECIFICATION IS NOT "IS THIS DERIVABLE"
--------------------------------------------
The harness cannot know that `tenure_days` is buildable from two dates without
knowing what tenure is, and a detector that knew would be a special case
wearing a general noun — the standing constraint, exactly. So the claim it
makes is weaker, checkable, and general:

    You named a variable. It is not a column. You have not tried to build it.

"Not derivable" is answered by ATTEMPTING and failing, not by the harness
ruling in advance. That is what makes the two-sided condition satisfiable at
all, and it is why the third case below is "a derivation was attempted" rather
than "the variable is genuinely absent" — the harness cannot compute the
second, and a detector that pretends to would be tuned on the four failures.

TWO VOCABULARIES, MECHANICALLY
------------------------------
Every case runs over a workforce table AND a logistics table, sharing no noun
with each other or with any benchmark. ADVERSARY's veto question — *would a
user with a hire-date column and a tenure question be helped?* — is answered by
a parametrize rather than by an argument. If a detector passes on one and fails
on the other, it was never general.
"""



import pandas as pd
import pytest


# ---------------------------------------------------------------------------
# Two domains. No benchmark vocabulary in either, and nothing shared between
# them but the SHAPE: two dates, an interval nobody stored, a question about it.
# ---------------------------------------------------------------------------
class Domain:
    def __init__(self, name, frame, wanted, expression, question, hypothesis,
                 falsifier, present, underscored):
        self.name = name
        self.frame = frame
        self.wanted = wanted
        self.expression = expression
        self.question = question
        self.hypothesis = hypothesis
        self.falsifier = falsifier
        #: A column that really is there, for the "already a column" case.
        self.present = present
        #: A column whose name CONTAINS AN UNDERSCORE, so that writing it the
        #: way a person writes it is a different string. Named per domain and
        #: not taken as "the last column": `salary` has no underscore, so
        #: `.replace("_", " ")` was a no-op and the spelling case was VACUOUS
        #: for the workforce domain. Found by mutation -- dropping
        #: `column_surface_forms` killed only the logistics half.
        self.underscored = underscored


WORKFORCE = Domain(
    name="workforce",
    frame=pd.DataFrame({
        "employee_id": [1, 2, 3, 4, 5, 6],
        "hired_on": ["2018-01-04", "2019-06-01", "2017-03-15",
                     "2021-11-02", "2016-08-30", "2020-02-17"],
        "left_on": ["2023-01-04", "2024-06-01", "2022-03-15",
                    "2024-11-02", "2023-08-30", "2024-02-17"],
        "salary": [50000, 61000, 72000, 48000, 83000, 55000],
    }),
    wanted="tenure_days",
    expression="left_on - hired_on",
    question="does a longer tenure go with a higher salary?",
    hypothesis="Employees with longer tenure are paid more.",
    falsifier="no association between tenure_days and salary",
    present="salary",
    underscored="hired_on",
)

LOGISTICS = Domain(
    name="logistics",
    frame=pd.DataFrame({
        "consignment": [11, 12, 13, 14, 15, 16],
        "dispatched_on": ["2024-01-02", "2024-01-05", "2024-02-11",
                          "2024-02-20", "2024-03-03", "2024-03-19"],
        "delivered_on": ["2024-01-09", "2024-01-08", "2024-02-21",
                         "2024-02-23", "2024-03-14", "2024-03-21"],
        "weight_kg": [12.5, 3.0, 44.1, 7.2, 19.8, 2.4],
    }),
    wanted="transit_days",
    expression="delivered_on - dispatched_on",
    question="do heavier consignments take longer to arrive?",
    hypothesis="Heavier consignments spend longer in transit.",
    falsifier="no association between weight_kg and transit_days",
    present="weight_kg",
    underscored="delivered_on",
)

DOMAINS = [WORKFORCE, LOGISTICS]
IDS = [d.name for d in DOMAINS]


# ---------------------------------------------------------------------------
# Driving a real run. Nothing is simulated: the columns reach the ledger
# because `profile_dataset` put them there, and the feature reaches
# `registered` because `record_hypothesis` put it there.
# ---------------------------------------------------------------------------
class _ScriptedLLM:
    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        if not self._actions:
            return CompletionResult(ok=False, source="unavailable",
                                    reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


@pytest.fixture
def run(temp_workspace, monkeypatch):
    """Drive a real AgentLoop over a real CSV with a scripted model."""
    from app.engines import agent_loop as al

    def _drive(domain, actions, pid):
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        domain.frame.to_csv(data / "records.csv", index=False)
        monkeypatch.setattr(al, "LabrynnLLM", _ScriptedLLM(actions))
        loop = al.AgentLoop(pid, dataset_path="data/records.csv", max_steps=10,
                            save_pipeline=False)
        return loop, loop.run(domain.question)

    return _drive


def _profile():
    return {"thought": "see what is here", "tool": "profile_dataset",
            "path": "data/records.csv"}


def _claim(domain, feature):
    return {"thought": "state the claim", "tool": "record_hypothesis",
            "hypothesis": domain.hypothesis, "falsifier": domain.falsifier,
            "feature": feature}


def _derive(domain):
    return {"thought": "build the variable", "tool": "transform_data",
            "path": "data/records.csv", "output_path": "data/derived.csv",
            "ops": [{"op": "derive", "name": domain.wanted,
                     "expression": domain.expression}]}


def _give_up(domain):
    return {"thought": "it is not here", "tool": "finish",
            "answer": f"The dataset does not contain a {domain.wanted} column."}


# ===========================================================================
# §1. THE PREMISES. Green today, and the hypothesis dies here if they are not.
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_at_the_moment_of_the_abstention_the_run_held_both_facts(run, domain):
    """THE HYPOTHESIS, MEASURED RATHER THAN ARGUED — and it holds.

    The council's claim is that at the moment a run says "the dataset does not
    contain X", the run state ALREADY holds both halves of the contradiction
    and nothing compares them. This drives exactly that run and looks.

    Both halves are present:
      * `registered` carries the feature the run itself named
      * `ledger.known_columns()` carries the columns that exist
      * and the feature is in neither the columns nor their prose forms

    If this had failed, the round's plan was refuted for a fraction of the cost
    of building on it. It did not fail, in two unrelated domains, so the signal
    is genuinely there to be read WITHOUT A MODEL CALL.
    """
    from app.engines.antihallucination import column_surface_forms

    loop, result = run(domain, [_profile(), _claim(domain, domain.wanted),
                                _give_up(domain)], f"proj-premise-{domain.name}")

    assert result.stopped_reason == "finished", result.stopped_reason
    assert domain.wanted in result.answer, "premise: the run abstained citing absence"

    features = {str((v or {}).get("feature") or "").strip()
                if isinstance(v, dict) else str(getattr(v, "feature", "") or "").strip()
                for v in loop.registered.values()}
    assert domain.wanted in features, (
        f"the run named {domain.wanted!r} and the harness did not keep it")

    columns = loop.ledger.known_columns()
    assert columns, "premise: profiling recorded no columns at all"
    assert domain.wanted.lower() not in columns, (
        "premise: the variable must NOT be a column, or there is nothing to derive")

    forms = {f for f, _ in column_surface_forms(loop.ledger.known_columns_original())}
    assert domain.wanted.lower() not in forms, (
        "premise: and it must not be a mere spelling of one")


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_variable_really_is_buildable_from_what_is_there(run, domain):
    """NON-VACUITY FOR THE WHOLE ROUND.

    "It was not a column" is only a defect if the thing could have been built.
    This builds it, through the grounded route, with no new code: one `derive`
    op over the two columns the profile already found.

    Without this the round is chasing runs that correctly reported a variable
    was unavailable, and every test above it would be satisfied by a dataset
    that genuinely lacked what the question needed.
    """
    loop, result = run(domain, [_profile(), _derive(domain),
                                {"thought": "done", "tool": "finish",
                                 "answer": f"{domain.wanted} was computed."}],
                       f"proj-buildable-{domain.name}")

    assert result.stopped_reason == "finished", result.stopped_reason
    columns = loop.ledger.known_columns()
    assert domain.wanted.lower() in columns, (
        f"{domain.wanted} was not built from {domain.expression!r}; the "
        f"derivation this round is about does not actually work, and every "
        f"conclusion above assumes it does. Ledger held: {sorted(columns)}")


def test_a_hypothesis_that_names_nothing_is_not_a_request(run):
    """The planner registers hypotheses with NO feature, and they are not requests.

    MEASURED, outside the suite's fixtures: a run driven in a plain process
    finishes with `registered == {'plan-h1': {...feature: ''}, 'plan-h2': ...,
    'plan-h3': ...}` before the model has recorded anything at all. A detector
    that counted those would fire on every run that ever planned, which is
    every run. `step_budget._testable` already applies exactly this filter --
    "a hypothesis that names no feature cannot be tested" -- and is the
    precedent to copy rather than a second rule to invent.

    THE FEATURELESS RECORD IS INJECTED, NOT WAITED FOR, AND THAT IS A FINDING.
    The same run under this suite's fixtures finishes with `registered == {}`:
    the planner's entries do not appear. So the structure every test in this
    repository reasons about is THINNER under test than in a real process, and
    a detector validated only on suite-shaped run state would meet its first
    featureless hypothesis in production. Constructing the record here is the
    honest way to cover the case; hoping the planner supplies it would make
    this test pass by accident and prove nothing.

    *Mutant:* drop the `if feature:` filter. Every planned run gets refused.
    """
    loop, _ = run(WORKFORCE, [_profile(), _give_up(WORKFORCE)], "proj-planner")

    loop.registered["plan-h1"] = {"hypothesis": "something is associated with "
                                                "something", "feature": ""}
    loop.registered["plan-h2"] = {"hypothesis": "a second planner stub",
                                  "feature": "   "}
    assert _names_an_unbuilt_variable(loop) == set(), (
        "the planner's own featureless hypotheses were read as derivation "
        "requests; the detector would fire on every run that ever planned")

    # NON-VACUITY: the same structure with a feature in it IS a request, so the
    # silence above is the filter working rather than the helper being inert.
    loop.registered["plan-h3"] = {"hypothesis": "a named one",
                                  "feature": WORKFORCE.wanted}
    assert _names_an_unbuilt_variable(loop) == {WORKFORCE.wanted}


# ===========================================================================
# §2. THE SPECIFICATION. A reference implementation, and the cases it must get
#     right. Swap the body for the harness's call and none of this changes.
# ===========================================================================
def _names_an_unbuilt_variable(loop) -> set[str]:
    """REFERENCE IMPLEMENTATION of the detector. Not the product.

    Reads only structures the run already maintains:
      * `registered`          what the run said it needs
      * `ledger.known_columns()` / `known_columns_original()`  what exists
      * `column_surface_forms`   so a spelling is not a missing column
      * `state.steps_so_far`     whether a build was ever attempted

    It knows nothing about tenure, transit, cycles or fees, and could not be
    made to: it never inspects a NAME's meaning, only whether that name is
    among the columns and whether the run has tried to make it one.
    """
    from app.engines.antihallucination import column_surface_forms

    columns = {str(c).lower() for c in loop.ledger.known_columns()}
    columns |= {f for f, _ in column_surface_forms(loop.ledger.known_columns_original())}

    attempted = set()
    for step in getattr(loop.state, "steps_so_far", []) or []:
        for op in ((step.args or {}).get("ops") or []):
            if isinstance(op, dict) and op.get("name"):
                attempted.add(str(op["name"]).strip().lower())

    wanted = set()
    for record in loop.registered.values():
        feature = (str((record or {}).get("feature") or "").strip()
                   if isinstance(record, dict)
                   else str(getattr(record, "feature", "") or "").strip())
        if feature:
            wanted.add(feature)

    return {f for f in wanted
            if f.lower() not in columns and f.lower() not in attempted}


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_it_fires_when_a_named_variable_was_never_built(run, domain):
    """CASE 1 — the failing shape, in two domains.

    *Mutant:* a detector that reads only the columns, or only the hypotheses.
    Either half alone is silent here; the signal is the comparison.
    """
    loop, _ = run(domain, [_profile(), _claim(domain, domain.wanted),
                           _give_up(domain)], f"proj-fires-{domain.name}")
    assert _names_an_unbuilt_variable(loop) == {domain.wanted}


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_it_is_silent_when_the_variable_is_already_a_column(run, domain):
    """CASE 2 — the first half of the two-sided condition.

    *Mutant:* fire whenever a hypothesis names a feature. That passes CASE 1
    and makes the detector a nuisance on every correct run — which is how a
    guard gets switched off, and this codebase has the scar.
    """
    loop, _ = run(domain, [_profile(), _claim(domain, domain.present),
                           _give_up(domain)], f"proj-present-{domain.name}")
    assert _names_an_unbuilt_variable(loop) == set()


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_spelling_of_a_real_column_is_not_a_missing_variable(run, domain):
    """CASE 3 — the false positive that would make it unusable.

    A researcher writes "weight kg" for `weight_kg` and "hired on" for
    `hired_on`. A detector doing set membership on raw strings calls both of
    those missing and demands a derivation of a column that is right there.

    *Mutant:* drop `column_surface_forms` and compare literally.
    `column_surface_forms` already exists for the anti-hallucination gate, for
    this exact reason; the detector must not grow a second answer to it.
    """
    spelled = domain.underscored.replace("_", " ")
    assert spelled != domain.underscored, (
        "premise: this case is vacuous unless the spelling really differs")
    loop, _ = run(domain, [_profile(), _claim(domain, spelled), _give_up(domain)],
                  f"proj-spelling-{domain.name}")
    assert _names_an_unbuilt_variable(loop) == set(), (
        f"{spelled!r} is how a person writes {domain.underscored!r}")


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_it_goes_quiet_once_the_run_has_tried(run, domain):
    """CASE 4 — the second half, and the honest answer to "not derivable".

    THE HARNESS CANNOT PROVE A VARIABLE IS UNBUILDABLE. Proving it requires
    knowing what the variable MEANS, which is the one thing the standing
    constraint forbids this route from knowing. So the claim is never "this is
    derivable" — it is "you have not tried", and an attempt answers it whether
    or not the attempt succeeded.

    That is what keeps the detector bounded. A run that tried and could not
    build the thing is free to say so, once, and is not asked again; a run that
    never tried is asked exactly once. Without this the detector is a loop, and
    a guard that cannot be satisfied is a guard that gets removed.

    *Mutant:* fire on `wanted - columns` alone, ignoring the attempt. That
    passes CASES 1-3 and re-refuses a run that has already complied.
    """
    loop, _ = run(domain, [_profile(), _claim(domain, domain.wanted),
                           _derive(domain),
                           {"thought": "done", "tool": "finish",
                            "answer": f"{domain.wanted} was computed."}],
                  f"proj-tried-{domain.name}")
    assert _names_an_unbuilt_variable(loop) == set()


@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_failed_attempt_still_counts_as_having_tried(run, domain):
    """CASE 5 — and it is the case that decides whether the detector is honest.

    The run asks for a derivation over a column that does not exist. The op
    fails. The variable is STILL not a column. If the detector fires again, a
    run that did exactly what it was told is told to do it again — with no new
    information — and that is the circling this repository has already paid
    for twice.

    *Mutant:* count only SUCCESSFUL attempts. It reads as stricter and is
    strictly worse: it turns one refusal into an unbounded one.
    """
    broken = {"thought": "build it", "tool": "transform_data",
              "path": "data/records.csv", "output_path": "data/derived.csv",
              "ops": [{"op": "derive", "name": domain.wanted,
                       "expression": "no_such_column * 2"}]}
    loop, _ = run(domain, [_profile(), _claim(domain, domain.wanted), broken,
                           _give_up(domain)], f"proj-failed-{domain.name}")

    assert domain.wanted.lower() not in {str(c).lower()
                                         for c in loop.ledger.known_columns()}, (
        "premise: the derivation was supposed to FAIL and leave no column")
    assert _names_an_unbuilt_variable(loop) == set()


def test_the_detector_never_reads_a_variables_meaning():
    """CASE 6 — ADVERSARY's veto, answered by construction rather than by fixture.

    Every other case could in principle be passed by a detector carrying a list
    of known derivations. This one cannot: the reference implementation is
    asserted to contain no domain vocabulary at all, so the two domains above
    are evidence of generality rather than two special cases that happen to
    both be covered.

    *Mutant:* a detector with a table of derivable names.
    """
    import inspect
    import re

    source = inspect.getsource(_names_an_unbuilt_variable)
    body = "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))
    body = re.sub(r'"""[\s\S]*?"""', "", body, count=1)
    for noun in ("tenure", "transit", "fertile", "cycle", "fee", "margin",
                 "date", "day", "interval", "salary", "weight"):
        assert noun not in body.lower(), (
            f"the detector's logic mentions {noun!r}; a route that knows what a "
            f"variable MEANS is a special case wearing a general noun")


# ===========================================================================
# §3. THE FLAG IS GONE. `test_the_harness_itself_notices` lived here with
# `xfail(strict=True)`, asserting that no method on `AgentLoop` compares
# registered features against known columns, so that "the gap cannot be assumed
# closed". The gap was then measured: zero instances in 273 runs, and the
# flagship case had been solved by this same system four days earlier.
#
# A strict xfail is a good instrument pointed at a real gap and a bad one
# pointed at a hypothesis. Left in place it would have gone green the moment
# somebody built the detector -- rewarding the build -- for a class with no
# members. Deleted rather than relaxed, because a flag that no longer means
# anything is how a suite teaches people to ignore flags.
#
# The specification above is what survives, and it survives as a DESIGN ON THE
# SHELF. If the class ever acquires instances, §2 is ready and mutation-proven.
# ===========================================================================
