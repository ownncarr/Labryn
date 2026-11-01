"""A call already proven futile is not made again.

THE MEASUREMENT, across the 131 recorded runs in the alpha harness:

    44%  of runs contain at least one failed step
    14%  of runs repeat the SAME error class
    120  of 191 total failures are argument errors
     17  of 09B's 39 steps went to one repeating error
     11  of 29 in 08B; 11 of 34 in 05B

`capabilities.ErrorClass` has said what to do about each kind since it was
written — "retry semantics, not prose" — and `RETRYABLE_MODIFIED` means, in as
many words, that re-sending the same arguments cannot work. That is the class
those 120 failures carry. Nothing read it.

These tests pin the taxonomy's contract, and the last group pins that a
transient failure is still allowed to be retried, which is the judgement the
whole thing turns on: refusing everything would be as wrong as refusing
nothing.
"""
import pytest

from app.engines.capabilities import ErrorClass
from app.engines.recovery import (
    LEGACY_ERROR_CLASSES,
    MAX_TRANSIENT_ATTEMPTS,
    Attempt,
    Response,
    assess,
    attempts_from_steps,
    classify,
    fingerprint,
)

ARGS = {"tool": "transform_data", "path": "data/x.csv",
        "ops": [{"op": "aggregate", "by": ["supplier"]}]}


def _failed(tool, args, error_class, step):
    return Attempt(tool=tool, fingerprint=fingerprint(tool, args),
                   error_class=error_class, step=step,
                   detail="InvalidArguments: column(s) ['x_sum'] are not in the frame")


# ----------------------------------------------------------------------
# THE 120-OF-191 CASE
# ----------------------------------------------------------------------
def test_an_identical_call_that_failed_on_bad_arguments_is_not_run_again():
    r = assess("transform_data", ARGS,
               [_failed("transform_data", ARGS, "InvalidArguments", 4)])
    assert r.response is Response.REFUSE
    assert r.refuses
    assert "NOT RUN" in r.note
    assert "only by changing the arguments" in r.note.lower()
    # It says WHERE, so the model can see what it already did.
    assert "step 4" in r.note


def test_the_refusal_quotes_what_failed_last_time():
    """A refusal that does not say what went wrong is just a smaller loop."""
    r = assess("transform_data", ARGS,
               [_failed("transform_data", ARGS, "InvalidArguments", 4)])
    assert "are not in the frame" in r.note


def test_changing_the_arguments_is_allowed_immediately():
    """NON-VACUITY, and the point: the engine refuses REPETITION, not the tool.
    A corrected call is exactly what RETRYABLE_MODIFIED asks for."""
    corrected = {**ARGS, "ops": [{"op": "aggregate", "by": ["supplier"],
                                  "agg": [{"column": "cost", "value": "sum"}]}]}
    r = assess("transform_data", corrected,
               [_failed("transform_data", ARGS, "InvalidArguments", 4)])
    assert r.response is Response.PROCEED


def test_a_first_failure_is_never_refused():
    """NON-VACUITY. Everything must be allowed to fail once."""
    assert assess("transform_data", ARGS, []).response is Response.PROCEED


# ----------------------------------------------------------------------
# A TRANSIENT FAILURE IS THE ONE WORTH REPEATING
# ----------------------------------------------------------------------
def test_a_transient_failure_may_be_retried_unchanged():
    """The taxonomy says "same args, after backoff" for this class. Refusing it
    would break the flaky-network case this allowance exists for."""
    hist = [_failed("fetch_source", ARGS, ErrorClass.RETRYABLE_TRANSIENT.value, 2)]
    r = assess("fetch_source", ARGS, hist)
    assert r.response is Response.ESCALATE
    assert not r.refuses
    assert f"RETRY 2 of {MAX_TRANSIENT_ATTEMPTS}" in r.note


def test_a_transient_failure_stops_being_transient():
    hist = [_failed("fetch_source", ARGS, ErrorClass.RETRYABLE_TRANSIENT.value, i)
            for i in range(MAX_TRANSIENT_ATTEMPTS)]
    r = assess("fetch_source", ARGS, hist)
    assert r.response is Response.REFUSE
    assert "not transient" in r.note


@pytest.mark.parametrize("tool", ["fetch_source", "fetch_api", "open_page", "read_page"])
def test_dead_urls_do_not_disable_a_resource_tool(tool):
    history = [
        _failed(tool, {"url": f"https://example.org/missing-{index}.csv"},
                ErrorClass.TERMINAL_PERMANENT.value, index)
        for index in (1, 2)
    ]
    new_url = {"url": "https://example.org/working.csv"}
    assert assess(tool, new_url, history).response is Response.PROCEED
    assert assess(tool, {"url": "https://example.org/missing-1.csv"}, history).response is Response.REFUSE


def test_resource_argument_failures_still_trigger_the_circling_guard():
    history = [
        _failed("fetch_source", {"url": f"bad-{index}"}, "InvalidArguments", index)
        for index in (1, 2)
    ]
    assert assess("fetch_source", {"url": "bad-3"}, history).response is Response.REFUSE


@pytest.mark.parametrize("kind", [
    ErrorClass.RETRYABLE_MODIFIED,
    ErrorClass.TERMINAL_PERMANENT,
    ErrorClass.CAPABILITY_UNAVAILABLE,
])
def test_every_non_transient_class_refuses_an_identical_repeat(kind):
    r = assess("t", ARGS, [_failed("t", ARGS, kind.value, 1)])
    assert r.response is Response.REFUSE, kind


def test_an_unclassified_error_is_never_refused_on_a_guess():
    """An error whose retry semantics are unknown gets named, not blocked —
    refusing on a guess would stop work the taxonomy never condemned."""
    r = assess("t", ARGS, [_failed("t", ARGS, "SomethingNobodyMapped", 1)])
    assert r.response is Response.ESCALATE
    assert "not classified" in r.note


# ----------------------------------------------------------------------
# CIRCLING WITH DIFFERENT ARGUMENTS
# ----------------------------------------------------------------------
def test_repeated_failures_with_different_arguments_are_refused_not_narrated():
    """THIS TEST USED TO PIN THE OPPOSITE, and the reversal was measured.

    The rule here was "different arguments are evidence of effort, so say it is
    circling and let it through". Across 62 benchmark runs the word "CIRCLING"
    appears ONCE — because the branch that emitted it sits after an `if
    identical:` that returns unconditionally, so a model alternating two
    fingerprints never reached it. Where it did reach the model it was ignored:
    `crofoot` spent 15 of its 21 steps on `test_precedence` and `caschools` 8 of
    13 on `reproduce`, each attempt a different spelling of one mistake.

    "The next shape might be the right one" was the premise, and it was checked:
    replayed over the BLADE corpus, no run anywhere ever succeeded with a tool
    after two distinct shapes of it had failed non-transiently.
    """
    hist = [_failed("transform_data", {**ARGS, "n": i}, "InvalidArguments", i)
            for i in range(3)]
    r = assess("transform_data", {**ARGS, "n": 99}, hist)
    assert r.response is Response.REFUSE
    # THE REFUSAL IS WHAT THIS TEST IS FOR, and it is unchanged. The needle
    # used to be the sentence "the arguments are not the problem", which was
    # removed after FIELD_SCOUT measured it wrong twice in one survey -- one
    # run needed a different query parameter on the same endpoint and later
    # found it; another needed four preamble lines trimmed off a CSV.
    #
    # THE TWO MEASUREMENTS DO NOT ACTUALLY CONFLICT, and separating them is the
    # point. This docstring's BLADE replay supports "a third attempt will not
    # succeed" -- a claim about OUTCOMES. The removed sentence asserted "the
    # arguments are fine" -- a claim about CAUSE, which nothing measured and
    # which is odd on its face, since a tool whose arguments were fine would
    # have worked. The brake keeps the supported half and drops the other.
    #
    # If someone with the BLADE corpus can show a run that DID succeed with a
    # tool after two distinct non-transient failures, that refutes the refusal
    # itself and this test should change, not just its needle.
    assert "DIFFERENT ways" in r.note
    assert "arguments are not the problem" not in r.note
    assert "STILL COSTS YOU A STEP" in r.note


def test_circling_is_reachable_for_a_model_alternating_two_shapes():
    """THE BUG THE REORDER FIXES, and it is not reachable from the rule alone.

    A,B,A,B: every call after the second matches `identical`, and the check that
    notices a tool has failed two different ways used to live BELOW that block's
    unconditional return. The verdict is the same either way here — both are
    refusals — so this asserts the thing that actually differed: WHICH rule
    answered, and therefore what the model was told.
    """
    hist = [_failed("reproduce", {"a": 1}, "InvalidArguments", 0),
            _failed("reproduce", {"b": 2}, "InvalidArguments", 1)]
    r = assess("reproduce", {"a": 1}, hist)
    assert r.response is Response.REFUSE
    assert "DIFFERENT ways" in r.note, (
        "the identical-call guard answered first again; the circling check is "
        "back below its unconditional return and is unreachable"
    )
    assert "byte-for-byte" not in r.note


def test_a_transient_tool_may_still_try_another_shape():
    """`run_python` reports ExecutionFailed, and iterating on a script that
    raised is the whole method. Circling must not touch it."""
    hist = [_failed("run_python", {"code": f"x{i}"}, "ExecutionFailed", i)
            for i in range(4)]
    r = assess("run_python", {"code": "x99"}, hist)
    assert not r.refuses, "circling counted transient shapes and killed the sandbox"
    # The old prose escalation survives, and this is where it belongs: a run
    # iterating on a script IS worth a word, and it is the one place where the
    # next shape really might be the right one.
    assert r.response is Response.ESCALATE and "CIRCLING" in r.note


def test_one_failure_with_different_arguments_does_not_escalate():
    hist = [_failed("transform_data", {**ARGS, "n": 1}, "InvalidArguments", 1)]
    assert assess("transform_data", {**ARGS, "n": 2}, hist).response is Response.PROCEED


def test_another_tools_failures_do_not_count():
    """NON-VACUITY for the tool key: a run where several different tools each
    failed once is not circling."""
    hist = [_failed("a", ARGS, "InvalidArguments", 1),
            _failed("b", ARGS, "InvalidArguments", 2),
            _failed("c", ARGS, "InvalidArguments", 3)]
    assert assess("d", ARGS, hist).response is Response.PROCEED


# ----------------------------------------------------------------------
# FINGERPRINTING
# ----------------------------------------------------------------------
def test_argument_order_is_not_a_different_call():
    assert fingerprint("t", {"a": 1, "b": 2}) == fingerprint("t", {"b": 2, "a": 1})


def test_the_models_commentary_is_not_a_different_call():
    """`thought` changes every turn. Counting it would make every repeat look
    novel and the engine would never fire."""
    assert (fingerprint("t", {"thought": "first try", "path": "x"})
            == fingerprint("t", {"thought": "let me try again", "path": "x"}))


def test_a_real_argument_change_is_a_different_call():
    assert fingerprint("t", {"path": "x"}) != fingerprint("t", {"path": "y"})


def test_the_same_arguments_to_a_different_tool_are_different():
    assert fingerprint("a", {"path": "x"}) != fingerprint("b", {"path": "x"})


# ----------------------------------------------------------------------
# HISTORY IS DERIVED FROM THE RUN, NOT KEPT BESIDE IT
# ----------------------------------------------------------------------
def test_history_comes_from_the_steps_the_loop_already_records():
    steps = [
        {"index": 1, "tool": "profile_dataset", "args": {}, "ok": True},
        {"index": 2, "tool": "transform_data", "args": ARGS, "ok": False,
         "error_class": "InvalidArguments", "observation": "boom"},
    ]
    hist = attempts_from_steps(steps)
    assert len(hist) == 1 and hist[0].tool == "transform_data"
    assert assess("transform_data", ARGS, hist).response is Response.REFUSE


def test_successful_steps_are_not_history():
    steps = [{"index": 1, "tool": "t", "args": ARGS, "ok": True}]
    assert attempts_from_steps(steps) == []


# ----------------------------------------------------------------------
# DRIFT: the loop's own error strings must all be classified
# ----------------------------------------------------------------------
def test_every_error_string_the_loop_can_return_is_classified():
    """DERIVED, NOT ASSUMED. `_execute` returns hand-rolled strings beside the
    `ErrorClass` values, so the vocabulary reaching `recovery` is mixed. This
    reads the literals out of `agent_loop`'s own source: a new one added there
    and not mapped here would silently fall through to "unclassified", and the
    engine would stop refusing the case it exists for."""
    import ast
    import inspect

    from app.engines import agent_loop

    tree = ast.parse(inspect.getsource(agent_loop))

    # STRUCTURE, not text. A regex for `False, "X"` also matches a CALL that
    # happens to take those two arguments — it picked up `detail` from an
    # unrelated keyword — and this codebase has already paid once for a
    # tripwire that scanned prose instead of parsing. `_execute` returns
    # `(observation, ok, error_class)`, so the shape to look for is a Return
    # whose value is a 3-tuple ending in a string with False before it.
    returned = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Tuple):
            continue
        parts = node.value.elts
        if len(parts) != 3:
            continue
        ok, err = parts[1], parts[2]
        if not (isinstance(ok, ast.Constant) and ok.value is False):
            continue
        if isinstance(err, ast.Constant) and isinstance(err.value, str):
            returned.add(err.value)

    assert returned, "no error strings found — the scan itself broke"
    unmapped = {e for e in returned if classify(e) is None and e != "RefusedAsFutile"}
    assert not unmapped, (
        f"error classes the recovery engine cannot reason about: {sorted(unmapped)}. "
        f"Map them in LEGACY_ERROR_CLASSES."
    )


def test_the_enum_values_classify_directly():
    for kind in ErrorClass:
        assert classify(kind.value) is kind


def test_the_legacy_map_only_holds_strings_the_enum_does_not():
    """NON-VACUITY: a legacy entry shadowing a real enum value would silently
    re-route a classified error."""
    for legacy in LEGACY_ERROR_CLASSES:
        with pytest.raises(ValueError):
            ErrorClass(legacy)


# ----------------------------------------------------------------------
# THE LOOP, not just `assess` — where the flip-flop was found
# ----------------------------------------------------------------------
def _drive(tool, args, error_class, attempts=8):
    """Replay the loop's own cycle: assess, maybe run, record the step."""
    steps, executed = [], 0
    for i in range(1, attempts + 1):
        recovery = assess(tool, args, attempts_from_steps(steps))
        if recovery.refuses:
            cls = "RefusedAsFutile"
        else:
            cls = error_class
            executed += 1
        steps.append({"index": i, "tool": tool, "args": args, "ok": False,
                      "error_class": cls, "observation": "boom"})
    return executed


def test_a_futile_call_is_executed_exactly_once():
    """REGRESSION, and only an end-to-end replay found it.

    A refusal is recorded on the step with `error_class="RefusedAsFutile"` —
    this module's own verdict. That string was not in `LEGACY_ERROR_CLASSES`,
    so `classify` returned None, and the NEXT identical call read "the last
    attempt had unknown retry semantics" and was allowed through. The engine
    flip-flopped — refuse, execute, refuse, execute — and saved half the steps
    it exists to save. Every unit test of `assess` still passed.
    """
    assert _drive("transform_data", ARGS, "InvalidArguments") == 1


def test_this_modules_own_verdict_is_classified():
    """The specific hole: an engine that cannot read its own output."""
    assert classify("RefusedAsFutile") is ErrorClass.TERMINAL_PERMANENT


def test_a_later_unreadable_failure_cannot_un_prove_an_earlier_one():
    """A call proven futile stays futile. Reading only the MOST RECENT attempt
    let a weaker or unknown later class reopen a settled question."""
    hist = [
        _failed("t", ARGS, "InvalidArguments", 1),       # proves it
        _failed("t", ARGS, "SomethingNobodyMapped", 2),  # says nothing
    ]
    assert assess("t", ARGS, hist).response is Response.REFUSE


def test_a_transient_failure_still_gets_its_full_allowance():
    """NON-VACUITY for the fix above: strengthening the refusal must not eat
    the one class where repeating unchanged is correct."""
    assert _drive("fetch_source", ARGS,
                  ErrorClass.RETRYABLE_TRANSIENT.value) == MAX_TRANSIENT_ATTEMPTS
