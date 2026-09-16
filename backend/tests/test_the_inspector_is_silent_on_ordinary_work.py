"""The other half of the flow inspector: what it must NOT do.

WHY THIS FILE EXISTS SEPARATELY. An adversarial review of the first version
found six classes of entirely legitimate transformation that failed the step,
including a groupby mean of an integer column -- the most common analysis
operation in this product. Every one was green, because the catching tests
were the only tests. A checker is half specified by what it catches and half by
what it lets through, and only the first half had been written down.

The root cause was the defect class this whole module watches for, reproduced
inside it: three hand-written op-vocabulary sets, written in PANDAS spelling
(`drop_duplicates`, `groupby`, `fillna`, `merge`, `query`, `head`) while the
engine's ops are named `dedupe`, `aggregate`, `impute`, `join`, `filter`,
`select`. Seventeen of twenty-six names were not operations that exist. A
comment above them congratulated the design for sharing one set between three
checks instead of keeping three that could disagree -- while the set disagreed
with the only consumer it has.

Every test here invokes the engine on a real frame. None reads source text.
"""
import pandas as pd
import pytest

from app.engines import flow_inspector as fi
from app.engines.data_engine import transform_dataset


def _flow(path, ops):
    return transform_dataset(path, ops, persist=False)["flow"]


@pytest.fixture
def wide(tmp_path):
    """A float proportion, an integer 0/1 indicator, an integer count, a key."""
    path = tmp_path / "w.csv"
    pd.DataFrame({
        "region": ["n", "s", "e", "w"] * 50,
        "rate": [(i % 199) / 200 for i in range(200)],
        "flag": [i % 2 for i in range(200)],
        "units": [i % 7 for i in range(200)],
        "amount": [float(i) for i in range(200)],
    }).to_csv(path, index=False)
    return str(path)


@pytest.fixture
def joinable(tmp_path):
    left = tmp_path / "left.csv"
    pd.DataFrame({"k": range(200),
                  "amount": [float(i) for i in range(200)]}).to_csv(left, index=False)
    pd.DataFrame({"k": list(range(5)), "extra": [1.0, 2, 3, 4, 5]}).to_csv(
        tmp_path / "few.csv", index=False)
    pd.DataFrame({"k": list(range(200)),
                  "extra": [float(i) for i in range(200)]}).to_csv(
        tmp_path / "all.csv", index=False)
    return str(left)


# ---------------------------------------------------------------------------
# The vocabulary is the engine's, not pandas's
# ---------------------------------------------------------------------------
def test_every_op_the_inspector_exempts_is_an_op_the_engine_has():
    """The worst defect this module has had, as one assertion.

    A name here the engine never emits exempts nothing and guards nothing; a
    real op missing from here halts correct work. One import and one comparison
    make that class of mistake uncommittable.
    """
    from app.engines.data_engine import OP_NAMES

    vocabulary = (fi._MAY_DROP_ROWS | fi._MAY_ADD_ROWS
                  | fi._MAY_RETYPE | fi._MAY_RESCALE)
    assert vocabulary <= set(OP_NAMES), sorted(vocabulary - set(OP_NAMES))


# ---------------------------------------------------------------------------
# Ordinary analysis costs nothing: not a halt, not a note, not a subagent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("ops", [
    pytest.param([{"op": "aggregate", "by": ["region"], "agg": {"units": "mean"}}],
                 id="groupby-mean-of-an-int-column"),
    pytest.param([{"op": "aggregate", "by": ["region"], "agg": {"flag": "sum"}}],
                 id="counting-a-0-1-indicator"),
    pytest.param([{"op": "scale", "columns": ["rate"], "method": "standard"}],
                 id="z-score-scaling-a-proportion"),
    pytest.param([{"op": "select", "columns": ["region", "rate"]}],
                 id="selecting-a-subset-of-columns"),
    pytest.param([{"op": "sort", "by": ["amount"]}], id="sorting"),
    pytest.param([{"op": "filter", "query": "amount > 10"},
                  {"op": "aggregate", "by": ["region"], "agg": {"amount": "mean"}},
                  {"op": "sort", "by": ["amount"]}],
                 id="filter-then-aggregate-then-sort"),
])
def test_ordinary_analysis_costs_nothing(wide, ops):
    """Every one of these failed the step in the first version of this engine.

    They are not edge cases. An inspector that stops correct work is not a
    strict inspector, it is a broken one -- and the run it stops gets no
    grounding from a transform it was right to make, which re-opens the hole the
    grounding rules exist to close.

    The escalation assertion matters as much as the halt one: escalating means
    spending an eight-step language-model worker, and the first version
    escalated every aggregate, select and pivot under a comment promising the
    gate was narrow.
    """
    flow = _flow(wide, ops)
    assert flow["halting"] == 0, f"must not halt: {flow['violations']}"
    assert flow["violations"] == [], f"must not even note: {flow['violations']}"
    assert flow["escalations"] == [], (
        f"must not buy an LLM subagent: {flow['escalations']}")


def test_a_dedupe_is_not_an_unexplained_collapse(tmp_path):
    """`dedupe` drops rows because that is its entire job.

    It halted, because the exemption set said `drop_duplicates` -- pandas's
    name for the operation, which this engine never emits.
    """
    src = tmp_path / "d.csv"
    pd.concat([pd.DataFrame({"a": range(25)})] * 8).to_csv(src, index=False)
    flow = _flow(str(src), [{"op": "dedupe"}])
    assert flow["violations"] == [], flow["violations"]


# ---------------------------------------------------------------------------
# A join is where correctness lives in a key that no shape can show
# ---------------------------------------------------------------------------
def test_a_join_whose_key_does_not_match_halts(joinable):
    """195 of 200 rows come back with no value, and pandas never raises.

    It reaches a mean downstream as a smaller denominator nobody announced. The
    check that exists for this was exempt on `join` -- the very operation its own
    docstring cites -- and looked only at columns present BEFORE the op, so a
    joined-in column arriving 97% null was invisible twice over.
    """
    flow = _flow(joinable, [{"op": "join", "right": "few.csv",
                             "on": ["k"], "how": "left"}])
    halting = [v for v in flow["violations"] if v["severity"] == "halt"]
    assert halting, f"a key that does not match must halt: {flow['violations']}"
    assert "195 of 200" in " ".join(v["why"] for v in halting)


def test_a_join_whose_key_matches_is_clean(joinable):
    """The paired control: the check is about the key, not about joining."""
    flow = _flow(joinable, [{"op": "join", "right": "all.csv",
                             "on": ["k"], "how": "left"}])
    assert flow["halting"] == 0, flow["violations"]


def test_a_join_is_always_offered_for_a_second_opinion(joinable):
    """Even a clean join escalates, and it is the one op worth the tokens.

    A join's correctness lives entirely in a key relationship no shape can show:
    a fan-out, a silent inner-join drop, a key unique on one side and not the
    other. That is the case a predicate cannot decide, which is the definition
    of what the subagent is for.
    """
    flow = _flow(joinable, [{"op": "join", "right": "all.csv",
                             "on": ["k"], "how": "left"}])
    assert flow["escalations"] == [0], flow["escalations"]


# ---------------------------------------------------------------------------
# escalations() decides whether a run spends LLM tokens, and had no test at all
# ---------------------------------------------------------------------------
def test_escalation_selects_blindness_not_disapproval():
    """A note is not an escalation; a check that could not RUN is.

    These were conflated, and because the column check fired on every select and
    aggregate, half of all clean transforms bought an eight-step worker. The
    `ran` flag separates "I looked and disliked it" from "I could not look", and
    only the second is worth asking a model about.

    Mutation testing found `escalations()` had NO test: deleting the method
    entirely left the suite green, while it is the gate on real token spend.
    """
    led = fi.FlowLedger()
    led.record("a", "b", "select", fi.Shape(), fi.Shape())
    assert [h.seq for h in led.escalations()] == [0]
    assert any(not v.ran for v in led.violations)


def test_an_unremarkable_handoff_is_not_escalated():
    """The control. If everything escalates, escalating means nothing."""
    led = fi.FlowLedger()
    same = dict(rows=100, columns=("a",), dtypes={"a": "int64"}, nulls={"a": 0})
    led.record("a", "b", "sort",
               fi.Shape("table", **same, authored_by_model=False),
               fi.Shape("table", **same, authored_by_model=False))
    assert led.escalations() == ()


# ---------------------------------------------------------------------------
# An unreadable value is UNKNOWN, not a clean scalar
# ---------------------------------------------------------------------------
def test_an_object_that_cannot_be_read_is_absent_not_scalar():
    """The catch-all used to return `Shape("scalar", ...)`, i.e. known=True.

    Five of the six checks then reported "ran and passed" on a value nothing had
    been able to look at -- the exact fail-open this module's docstring says the
    Check type makes impossible, arriving one layer below the type.
    """
    class Hostile:
        @property
        def columns(self):
            raise RuntimeError("no")

    assert fi.shape_of(Hostile()).known is False

    # AND THE ORDINARY UNRECOGNISED OBJECT, which is the case the catch-all
    # actually served. `Hostile` exits through the exception handler and never
    # reaches it, so asserting only on `Hostile` left the fall-through untested:
    # a mutation restoring `Shape("scalar", ...)` there passed 27 of 27. An
    # object that raises and an object nothing knows how to read are two
    # different paths to the same honest answer, and both need saying.
    assert fi.shape_of(object()).known is False, (
        "an object this module cannot read is UNKNOWN; returning a known scalar "
        "makes five of the six checks report 'ran and passed' on a value "
        "nothing looked at"
    )

    led = fi.FlowLedger()
    found = led.record("a", "b", "select", fi.shape_of(Hostile()),
                       fi.shape_of(Hostile()))
    assert found, "a handoff nothing could read must not pass silently"
    assert all(not v.ran for v in found), [v.why for v in found]


# ---------------------------------------------------------------------------
# The brief the subagent was promised
# ---------------------------------------------------------------------------
def test_the_review_brief_carries_what_the_subagent_was_promised():
    """`subagent.FLOW`'s rules promise one record per operation with the shapes.

    A promise made in one file about text built in another is the drift this
    codebase keeps meeting, so the rendering lives beside the spec -- and this
    asserts it delivers what the rules say it will.
    """
    from app.engines.subagent import SPECS

    led = fi.FlowLedger()
    led.record("data_engine", "data_engine", "aggregate",
               fi.Shape("table", 100, ("a", "b"), {"a": "int64"}, {"a": 0},
                        authored_by_model=False),
               fi.Shape("table", 4, ("a",), {"a": "int64"}, {"a": 0},
                        authored_by_model=False))
    brief = fi.review_brief(led.report(), "which region spends most?")

    assert "which region spends most?" in brief
    assert "aggregate" in brief and "100" in brief and "4" in brief
    assert "dropped: b" in brief
    assert "WHAT IS LEFT FOR YOU" in brief
    assert SPECS["flow"].verdicts[0] == "suspect", (
        "verdicts[0] is what an unfinished run reports; an inspector whose "
        "silence reads as approval is not an inspector"
    )
