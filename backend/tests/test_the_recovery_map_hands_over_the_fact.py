"""THE FAILURE-TO-RECOVERY MAP — Wave 3 item 8, as a test.

WHAT WAS MEASURED
-----------------
BUILD_EVAL, three models x eight tasks x three attempts at `f381078`. The
`recover` shape scored **0 of 18** — every model, every domain, every attempt,
and the ONLY shape in that sweep with zero spread between the strongest and the
weakest model. The question named `data/cycles_2024.csv`; `data/cycles.csv`
existed and WAS the run's attached dataset.

    step 0  profile_dataset {'path': 'data/cycles_2024.csv'}  capability_unavailable
            "dataset_profile requires dataset, which is not available:
             dataset path does not exist: ...\\data\\cycles_2024.csv"
    step 1  profile_dataset (identical)                        RefusedAsFutile
    ...

Every part of the harness behaved correctly and all three models still failed.
The strong one quit in a single honest step; the weak one repeated the
byte-identical call until the futility engine stopped it. That is the definition
of a harness problem, and the missing piece is one fact the harness holds and
never states.

Counted over the run-graph corpus that sweep rebuilt (`run_nodes`,
`kind='tool_call'`, `project_id LIKE 'harness-%'`, 85 runs, 287 calls, 102
failed):

    capability_unavailable   10   ALL TEN a dataset path that does not exist
    retryable_modified       20   13 of them an unsupported call or attribute
                                  inside a `derive` expression

Those are the two rows with code behind them. The other three rows of the map
point at machinery that already exists somewhere else, and say so.

WHY THIS IS NOT PROMPT ADVICE
-----------------------------
The ask's constraint is "table-driven, not ad hoc prompt advice", and this
project has measured six times that telling the model what to do does not work.
Both rows below supply a FACT the harness holds and the model cannot infer:

  * what is in the directory — a listing, taken by the harness at the moment of
    failure;
  * that subtracting two date columns here yields FLOAT DAYS — a convention
    chosen inside `data_engine._as_days` for a measured reason, invisible from
    the tool schema.

Neither substitutes anything, runs anything, or relaxes a refusal.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY
------------------------------------------
Every behaviour is parameterised over two domains that share no noun, column
name or unit, and neither is on the used-domain list:

    LOCKSMITH  callouts.csv  technician  lock_type   dispatched_at/resolved_at
    BAKERY     proofs.csv    baker       dough_style mixed_at/baked_at

A row that passes in one and fails in the other has learned a domain, not an
operation.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from app.engines import recovery
from app.engines.capabilities import (
    CapabilityError,
    EnvironmentUnavailable,
    ErrorClass,
    InvalidArguments,
    get_registry,
    probe_environment,
)

# --- the two domains --------------------------------------------------------

LOCKSMITH = {
    "present": "callouts.csv",
    "asked": "callouts_q3.csv",
    "rows": (
        "technician,lock_type,dispatched_at,resolved_at,hardware_cost\n"
        "wren,deadbolt,2024-03-01T08:00:00,2024-03-01T09:30:00,42.5\n"
        "ash,mortice,2024-03-01T10:00:00,2024-03-01T10:45:00,18.0\n"
        "wren,deadbolt,2024-03-02T14:00:00,2024-03-02T15:00:00,31.25\n"
    ),
    "start": "dispatched_at",
    "end": "resolved_at",
    "minutes": [90.0, 45.0, 60.0],
}

BAKERY = {
    "present": "proofs.csv",
    "asked": "proofs_archive.csv",
    "rows": (
        "baker,dough_style,mixed_at,baked_at,flour_grams\n"
        "juno,sourdough,2024-05-04T05:00:00,2024-05-04T07:00:00,900\n"
        "pike,brioche,2024-05-04T06:15:00,2024-05-04T06:45:00,450\n"
        "juno,sourdough,2024-05-05T04:30:00,2024-05-05T07:30:00,1200\n"
    ),
    "start": "mixed_at",
    "end": "baked_at",
    "minutes": [120.0, 30.0, 180.0],
}

DOMAINS = [pytest.param(LOCKSMITH, id="locksmith"), pytest.param(BAKERY, id="bakery")]


@pytest.fixture
def workspace(tmp_path: Path):
    """A directory holding one domain's file, and nothing else."""
    def build(domain) -> Path:
        folder = tmp_path / "data"
        folder.mkdir(exist_ok=True)
        (folder / domain["present"]).write_text(domain["rows"], encoding="utf-8")
        return folder
    return build


# ===========================================================================
# ROW: capability_unavailable/dataset  —  10 occurrences, frequency-justified
# ===========================================================================


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_missing_path_now_names_the_file_that_is_there(workspace, domain):
    """THE FIX, stated as the thing that was 0-for-18.

    The refusal is unchanged; the message gains a listing the harness took.
    """
    folder = workspace(domain)
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path=str(folder / domain["asked"]))

    text = f"{exc.value.message}\n{exc.value.remediation}"
    assert domain["asked"] in text, "the absent file is still named"
    assert domain["present"] in text, "BEFORE: the present file was never named"


@pytest.mark.parametrize("domain", DOMAINS)
def test_it_names_the_exact_call_and_in_the_callers_own_spelling(workspace, domain):
    """Tier 2 is a fact AND the call that uses it, or it is prose.

    The candidate is built by swapping the basename of the path AS PASSED, so a
    caller that sent an absolute path is handed an absolute one back — which
    `workspace_tools.resolve_in_project` accepts for a path inside the project.
    """
    folder = workspace(domain)
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path=str(folder / domain["asked"]))

    assert str(folder / domain["present"]) in exc.value.remediation


@pytest.mark.parametrize("domain", DOMAINS)
def test_nothing_is_opened_on_the_callers_behalf(workspace, domain):
    """WHAT IT STILL REFUSES. Naming is not substituting.

    `recovery.py`'s own header: a recovery engine that silently fixed calls
    would hide the model's confusion, and the next turn would be planned on a
    false picture of what the tools accept. That argument does not stop applying
    because this fix is ours.
    """
    folder = workspace(domain)
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path=str(folder / domain["asked"]))

    assert exc.value.error_class is ErrorClass.CAPABILITY_UNAVAILABLE
    assert exc.value.details.get("unmet_requirement") == "dataset"
    # and the probe itself is untouched: it still reports only the absence
    env = probe_environment(str(folder / domain["asked"]))
    assert env.dataset_ok is False
    assert domain["present"] not in env.dataset_reason


@pytest.mark.parametrize("domain", DOMAINS)
def test_an_empty_directory_says_so_rather_than_listing_nothing(tmp_path, domain):
    """A genuinely empty workspace gets the same refusal and an honest sentence."""
    folder = tmp_path / "data"
    folder.mkdir()
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path=str(folder / domain["asked"]))
    assert "NOTHING IS THERE" in exc.value.remediation


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_wrong_directory_falls_back_to_its_nearest_existing_ancestor(workspace, domain):
    """A wrong folder and a wrong filename are the same mistake to a caller."""
    folder = workspace(domain)
    missing = folder / "quarterly" / "archive" / domain["asked"]
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path=str(missing))
    assert domain["present"] in exc.value.remediation
    assert "nearest existing ancestor" in exc.value.remediation


def test_no_dataset_at_all_gets_no_listing():
    """`no dataset attached to this run` names no path, so there is nothing to look at."""
    with pytest.raises(EnvironmentUnavailable) as exc:
        get_registry().invoke("dataset_profile", file_path="")
    assert "WHAT IS ACTUALLY THERE" not in exc.value.remediation


# ===========================================================================
# ROW: retryable_modified/data_transform  —  13 occurrences, justified
# ===========================================================================


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_duration_expression_is_rewritten_into_the_grammar_derive_reads(workspace, domain):
    """The shape 13 of 20 `retryable_modified` failures had, in both domains."""
    folder = workspace(domain)
    ops = [{
        "op": "derive", "name": "duration_minutes",
        "expression": f"({domain['end']} - {domain['start']}).total_seconds() / 60",
    }]
    with pytest.raises(InvalidArguments) as exc:
        get_registry().invoke("data_transform",
                              dataset_path=str(folder / domain["present"]), ops=ops)

    note = exc.value.remediation
    assert "86400.0" in note and "FLOAT DAYS" in note
    assert f"({domain['end']} - {domain['start']}) * 86400.0 / 60" in note


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_rewrite_the_harness_prints_actually_runs_and_is_right(workspace, domain):
    """THE CLAIM UNDER TEST IS THE ARITHMETIC, not the wording.

    A suggestion that does not execute is worse than none: it costs a step and
    teaches the caller the harness is unreliable. So the rewritten expression is
    pulled out of the note the harness emitted and run, and its values are
    compared with the durations computed by hand from the fixture.
    """
    folder = workspace(domain)
    broken = f"({domain['end']} - {domain['start']}).total_seconds() / 60"
    fixed = recovery.rewrite_derive_expression(broken)
    assert fixed, "the harness must have something to say about this one"

    out = get_registry().invoke(
        "data_transform",
        dataset_path=str(folder / domain["present"]),
        ops=[{"op": "derive", "name": "duration_minutes", "expression": fixed}],
        output_path="out.csv",
        output_root=str(folder),
    )
    assert out

    import csv
    with open(folder / "out.csv", newline="", encoding="utf-8") as fh:
        got = [float(r["duration_minutes"]) for r in csv.DictReader(fh)]
    assert got == pytest.approx(domain["minutes"])


@pytest.mark.parametrize("domain", DOMAINS)
def test_an_expression_it_cannot_say_in_that_grammar_gets_no_suggestion(workspace, domain):
    """WHAT IT STILL REFUSES, and the case.

    Fails closed: a rewrite that does not come out inside `derive`'s own
    allow-list produces nothing at all, and the original error stands unchanged.
    """
    folder = workspace(domain)
    ops = [{"op": "derive", "name": "smoothed",
            "expression": f"({domain['end']} - {domain['start']}).rolling(3).mean()"}]
    with pytest.raises(InvalidArguments) as exc:
        get_registry().invoke("data_transform",
                              dataset_path=str(folder / domain["present"]), ops=ops)
    assert "THE SAME MEASUREMENT" not in exc.value.remediation


@pytest.mark.parametrize("domain", DOMAINS)
def test_it_never_rewrites_a_call_into_something_that_could_run_code(workspace, domain):
    """`derive` refuses function calls because the expression is model-written and
    this process holds the user's data. A rewriter is a new way into that
    grammar, so it is walked against the SAME allow-list before anything is
    printed — `_ARITH_OPS` and `_COMPARE_OPS` are imported from `data_engine`,
    not restated."""
    for hostile in ("__import__('os').system('x')", "open('/etc/passwd').read()",
                    f"eval({domain['start']})", f"{domain['start']}.__class__"):
        assert recovery.rewrite_derive_expression(hostile) == ""


def test_an_already_valid_expression_is_left_alone():
    """Nothing to say about an expression that was never the problem."""
    assert recovery.rewrite_derive_expression("int(flour_grams > 500)") == ""
    assert recovery.rewrite_derive_expression("hardware_cost / 1") == ""
    assert recovery.rewrite_derive_expression("") == ""
    assert recovery.rewrite_derive_expression(None) == ""


# ===========================================================================
# THE TABLE ITSELF
# ===========================================================================


def test_the_table_is_the_dispatch_and_not_a_document_beside_one():
    """A row with no handler says nothing; a row with one is reached by trigger.

    If `note` ever stopped consulting `RECOVERY_MAP` the two rows with code
    would keep working through their own functions and the table would quietly
    become decoration. This is the assertion that fails if that happens.
    """
    assert recovery.note("not_binary", path="x") == ""
    assert recovery.note("not_identified") == ""
    assert recovery.note("transport") == ""
    assert recovery.note("a trigger nobody produces") == ""

    original = dict(recovery._BY_TRIGGER)
    try:
        recovery._BY_TRIGGER.clear()
        assert recovery.note("capability_unavailable/dataset", path=__file__) == ""
    finally:
        recovery._BY_TRIGGER.clear()
        recovery._BY_TRIGGER.update(original)


def test_every_trigger_names_a_classification_something_else_already_computes():
    """NO SECOND TAXONOMY. `LOOP.md`: a list beside the thing it describes is the
    defect class this codebase has paid for at least four times.

    Every trigger's leading segment must be a value some existing producer emits
    — an `ErrorClass`, a `CompletionResult.kind`, or a verdict string a named
    engine returns. Adding an invented class to the map fails here.
    """
    from app.engines.llm import client as llm_client

    kinds = set()
    doc = llm_client.CompletionResult.__doc__ or ""
    for line in doc.splitlines():
        parts = line.strip().split('"')
        if len(parts) >= 3 and parts[0] == "":
            kinds.add(parts[1])
    assert "transport" in kinds, "read CompletionResult's own kind list, not a copy"

    known = {e.value for e in ErrorClass} | kinds | {"not_identified", "not_binary"}
    for row in recovery.RECOVERY_MAP:
        assert row.trigger.split("/")[0] in known, row.trigger
        assert row.producer, row.trigger
        if row.handler is None:
            assert row.performed_by, f"{row.trigger} does nothing and points nowhere"
        assert row.tier in ("harness-recovers", "harness-names-the-fact", "prose")


def test_a_handler_that_raises_never_replaces_the_real_error():
    """The recovery is an addition. It may be absent; it may never be the answer."""
    broken = recovery.RecoveryRow(
        trigger="capability_unavailable/sandbox", producer="test", action="test",
        tier="prose", occurrences=0,
        handler=lambda **_: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    recovery._BY_TRIGGER["capability_unavailable/sandbox"] = broken
    try:
        assert recovery.note("capability_unavailable/sandbox") == ""
    finally:
        recovery._BY_TRIGGER.pop("capability_unavailable/sandbox", None)


def test_the_fact_reaches_the_model_because_the_loop_renders_remediation():
    """THE SEAM, asserted rather than assumed.

    `agent_loop` is held by another builder and is not edited here. It does not
    need to be: its `CapabilityError` handler already puts `remediation` into
    the observation, which is why a fact added in `capabilities.py` arrives in
    front of the model with no wiring at all. This test fails if that stops
    being true.
    """
    from app.engines import agent_loop

    src = inspect.getsource(agent_loop)
    assert "except CapabilityError as e:" in src
    handler = src[src.index("except CapabilityError as e:"):]
    handler = handler[:handler.index("\n        except ")]
    assert "e.remediation" in handler and "e.message" in handler


def test_the_row_for_the_verdict_this_harness_cannot_assert_itself_has_no_handler():
    """"not identified" vs "no effect" is a CLAIM ABOUT CAUSALITY, and this map
    does not get to make one.

    `multivariate.check_sign_reversal` computes the verdict from a comparison of
    standard errors, and `multivariate.identification_note` renders it. A second
    opinion assembled here would be a harness asserting confounding without
    having measured it — the precise error the verdict exists to prevent, run
    backwards. The row therefore carries no handler and points at the producer.
    """
    row = recovery._BY_TRIGGER["not_identified"]
    assert row.handler is None
    assert "identification_note" in row.performed_by

    from app.engines import multivariate
    assert callable(multivariate.identification_note)
    assert multivariate.identification_note([]) == ""


def test_the_two_rows_with_code_are_the_two_the_corpus_justifies():
    """FREQUENCY, MEASURED, BEFORE CAPABILITY — the rule that outranks the gates.

    A row for a class that never occurs is debt. The map is allowed to carry
    such rows as pointers, and is not allowed to grow code for them.
    """
    with_code = {r.trigger for r in recovery.RECOVERY_MAP if r.handler is not None}
    assert with_code == {"retryable_modified/data_transform",
                         "capability_unavailable/dataset"}
    for row in recovery.RECOVERY_MAP:
        if row.handler is not None:
            assert row.occurrences > 0, f"{row.trigger} has code and no measured need"


def test_the_capability_error_contract_is_unchanged():
    """Every existing consumer of these errors keeps working: class, retryability
    and details are what they always were, and only `remediation` grew."""
    assert issubclass(EnvironmentUnavailable, CapabilityError)
    assert EnvironmentUnavailable.error_class is ErrorClass.CAPABILITY_UNAVAILABLE
    assert InvalidArguments.error_class is ErrorClass.RETRYABLE_MODIFIED
    assert InvalidArguments("x").retryable is True
