"""Three ways the refusal guard could be walked straight past.

1. `fingerprint` dropped `thought`/`tool` and NOTHING ELSE, so the identical
   call that `assess` exists to refuse became a fresh call the moment one extra
   argument was spelled `""` or `null`. `_nullable` deliberately teaches models
   to spell "unused" as null, so this is not a corner case -- it is the house
   style, and varying WHICH key is nulled produced a new fingerprint every time.

2. `classify` returns None for a string it does not know, every caller reads
   None as "no opinion", and `assess` read "no opinion" as PROCEED -- forever.
   MEASURED: `InvalidArguments` refuses on the 1st identical retry;
   `WorkspacePathError` refused on none of the first five. That is the error
   that ate 4 of 7 steps in a measured run.

3. An empty-argument evasion of (1) combined with (2) is unbounded.

Nothing here asserts on source text: every case drives `assess`.
"""
import pytest

from app.engines.capabilities import ErrorClass
from app.engines.recovery import (
    MAX_TRANSIENT_ATTEMPTS, Attempt, Response, assess, classify, fingerprint,
    meaningful_args,
)

ARGS = {"path": "data/x.csv", "regex": "fee"}


def _history(tool, args, error_class, n):
    """n prior failures of this exact call, as the loop would have recorded."""
    return [Attempt(tool=tool, fingerprint=fingerprint(tool, args),
                    error_class=error_class, step=i, detail="boom")
            for i in range(1, n + 1)]


# ----------------------------------------------------------------------
# 1. THE EMPTY-ARGUMENT EVASION
# ----------------------------------------------------------------------
@pytest.mark.parametrize("empty", ["", None, [], {}])
def test_an_empty_extra_argument_is_the_same_call(empty):
    assert fingerprint("read_file", ARGS) == fingerprint(
        "read_file", {**ARGS, "unused": empty})


def test_the_evasion_no_longer_gets_a_step():
    """THE MEASURED EVASION, end to end: identical -> REFUSE, + an empty arg
    -> used to PROCEED."""
    history = _history("read_file", ARGS, "InvalidArguments", 1)
    assert assess("read_file", ARGS, history).response is Response.REFUSE
    assert assess("read_file", {**ARGS, "unused": ""}, history).response is Response.REFUSE
    assert assess("read_file", {**ARGS, "other": None}, history).response is Response.REFUSE


def test_a_real_argument_change_is_still_a_new_call():
    """NON-VACUITY. The guard must not swallow a genuine correction."""
    history = _history("read_file", ARGS, "InvalidArguments", 1)
    assert assess("read_file", {**ARGS, "offset": 200}, history).response is Response.PROCEED


def test_the_loop_and_the_guard_share_one_predicate():
    """agent_loop's `meaningful_args` must BE recovery's, not a copy of it."""
    from app.engines import agent_loop
    assert agent_loop.meaningful_args is meaningful_args


# ----------------------------------------------------------------------
# 2. THE UNCLASSIFIED ERROR
# ----------------------------------------------------------------------
def test_an_unknown_class_still_has_no_opinion():
    """Unchanged, deliberately: refusing on a guess is the thing not to do."""
    assert classify("WorkspacePathError") is None


def test_an_unknown_class_is_refused_once_the_transient_allowance_is_spent():
    seen = [assess("edit_file", ARGS, _history("edit_file", ARGS, "WorkspacePathError", n)
                   ).response for n in range(1, 6)]
    assert seen[:MAX_TRANSIENT_ATTEMPTS - 1] == [
        Response.ESCALATE] * (MAX_TRANSIENT_ATTEMPTS - 1)
    assert seen[MAX_TRANSIENT_ATTEMPTS - 1:] == [
        Response.REFUSE] * (len(seen) - MAX_TRANSIENT_ATTEMPTS + 1)


def test_the_allowance_is_no_stricter_than_the_most_forgiving_known_class():
    """FAIL OPEN. An unknown failure may never be refused sooner than one the
    taxonomy says to repeat."""
    for n in range(1, 6):
        unknown = assess("t", ARGS, _history("t", ARGS, "WorkspacePathError", n))
        transient = assess("t", ARGS, _history("t", ARGS, "ExecutionFailed", n))
        assert classify("ExecutionFailed") is ErrorClass.RETRYABLE_TRANSIENT
        assert (unknown.response is Response.REFUSE) == (
            transient.response is Response.REFUSE), n


def test_the_refusal_says_what_failed():
    note = assess("edit_file", ARGS,
                  _history("edit_file", ARGS, "WorkspacePathError", 4)).note
    assert "NOT RUN" in note and "boom" in note


def test_a_first_attempt_is_never_refused():
    assert assess("edit_file", ARGS, []).response is Response.PROCEED
