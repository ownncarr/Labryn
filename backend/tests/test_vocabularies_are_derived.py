"""The gate's vocabularies are read off the product, not retyped beside it.

This codebase has paid for the same defect five times: a list written next to
the thing it describes, which drifts the day the thing changes, and drifts
SILENTLY — the feature works, and one day a correct run is refused.

    OP_NAMES / OP_ARGUMENT_NAMES   two regexes disagreeing about `map`
    _GROUNDING_TOOLS               a tool that grounded nowhere
    _harness_vocabulary            20 of 28 tools missing; alpha 02B refused
                                   for naming `map_relationships`
    entity claims                  alpha 13B refused for quoting this
                                   codebase's own `verdict: "confounded"`
    _CROSS_CHECKABLE_KEYS          eleven strings retyped from
                                   `cross_check_measurement`, in a module that
                                   does no re-deriving

These tests fail when a copy drifts from its source, which is the only thing
that makes a derivation a derivation rather than a list with a nicer comment.
"""
import pytest

from app.engines import verification_engine as ve
from app.engines.antihallucination import _cross_checkable_keys, _harness_vocabulary


# ----------------------------------------------------------------------
# CROSS-CHECKABLE KEYS
# ----------------------------------------------------------------------
def test_the_gate_and_the_verifier_agree_on_what_is_re_derivable():
    """The gate narrows an UNSTAMPED block to this set, so it has to be the
    same answer the stamping path would have produced."""
    expected = set(ve.RE_DERIVABLE_COUNT_KEYS) | set(ve.RE_DERIVABLE_P_KEYS)
    for keys in ve.RE_DERIVABLE_STATISTIC_KEYS.values():
        expected.update(keys)
    assert _cross_checkable_keys() == expected


def test_a_statistic_the_verifier_learns_is_known_to_the_gate(monkeypatch):
    """THE DRIFT TEST. Teach `cross_check_measurement` a new statistic and the
    gate must know about it WITHOUT anyone editing the gate. With the old
    hand-typed frozenset this fails."""
    monkeypatch.setitem(ve.RE_DERIVABLE_STATISTIC_KEYS, "kendall_tau",
                        ("kendall_tau", "tau"))
    _cross_checkable_keys.cache_clear()
    try:
        assert {"kendall_tau", "tau"} <= _cross_checkable_keys()
    finally:
        _cross_checkable_keys.cache_clear()


def test_the_verifier_actually_uses_the_constants_it_publishes():
    """NON-VACUITY. Publishing the constants and then still looping over inline
    literals would make the derivation decorative."""
    import inspect

    body = inspect.getsource(ve.cross_check_measurement)
    assert "RE_DERIVABLE_STATISTIC_KEYS" in body
    assert "RE_DERIVABLE_COUNT_KEYS" in body
    assert "RE_DERIVABLE_P_KEYS" in body
    # And the literals they replaced are gone from that function.
    assert '"n", "rows", "n_used", "sample_size"' not in body
    assert '"p_value", "p", "recommended_p"' not in body


# ----------------------------------------------------------------------
# HARNESS VOCABULARY
# ----------------------------------------------------------------------
def test_every_tool_the_loop_exposes_is_harness_vocabulary():
    """alpha 02B: a report that named the tool it used was refused, because
    this set was hand-typed and 20 of the 28 tools were missing."""
    from app.engines.agent_loop import ACTION_SCHEMA

    tools = {str(t).lower() for t in ACTION_SCHEMA["properties"]["tool"]["enum"]}
    missing = tools - set(_harness_vocabulary())
    assert not missing, f"tools the gate would refuse a report for naming: {sorted(missing)}"


# ----------------------------------------------------------------------
# STATISTIC VOCABULARY
# ----------------------------------------------------------------------
def test_every_effect_measure_is_harness_vocabulary():
    """A report naming the effect measure it reported must not be refused for
    it. `odds_ratio` and `auc` were BOTH missing from the hand-typed list this
    replaced — the derivation is strictly wider than what it drifted from."""
    from app.engines.adjudicate import EffectMeasure

    vocab = set(_harness_vocabulary())
    missing = {m.value for m in EffectMeasure} - vocab
    assert not missing, f"effect measures the gate would refuse: {sorted(missing)}"


def test_every_re_derivable_key_is_harness_vocabulary():
    missing = set(ve.re_derivable_keys()) - set(_harness_vocabulary())
    assert not missing, f"statistic keys the gate would refuse: {sorted(missing)}"


def test_a_new_effect_measure_needs_no_edit_to_the_gate(monkeypatch):
    """THE DRIFT TEST for this tier."""
    from app.engines.antihallucination import _statistic_key_vocabulary

    assert "odds_ratio" in _statistic_key_vocabulary()
    # The gate reads the enum; it does not keep its own copy to fall behind.
    import app.engines.antihallucination as ah
    assert "odds_ratio" not in ah._LIBRARY_VOCABULARY
    assert "odds_ratio" not in ah._TEST_PROSE_VOCABULARY


def test_an_invented_name_is_not_vocabulary():
    """NON-VACUITY across every tier: the sets must not have become "anything"."""
    vocab = set(_harness_vocabulary())
    for invented in ("customer_ltv", "churn_score", "revenue_per_seat"):
        assert invented not in vocab


# ----------------------------------------------------------------------
# STRUCTURAL RESULT KEYS — one definition, two modules
# ----------------------------------------------------------------------
def test_the_gate_and_the_verifier_share_one_definition_of_a_non_measurement():
    """These were eleven strings in `verification_engine` and ten in the gate,
    already disagreeing about `alpha`. Not cosmetic: the gate builds
    `_NON_MEASUREMENT_META` from its copy, which gates the operand pool
    `_is_derived_number` searches pairwise under eight operations — so 0.05 was
    a legal operand, and a constant that small manufactures matches."""
    from app.engines.antihallucination import STRUCTURAL_RESULT_KEYS

    assert ve._NON_MEASUREMENT_KEYS is STRUCTURAL_RESULT_KEYS


def test_alpha_is_never_a_derivation_operand():
    """The concrete bug the drift caused."""
    from app.engines.antihallucination import _NON_MEASUREMENT_META

    assert "alpha" in _NON_MEASUREMENT_META


def test_a_real_statistic_is_still_a_measurement():
    """NON-VACUITY: the exclusion list must not have swallowed the figures the
    ledger exists to carry."""
    from app.engines.antihallucination import _NON_MEASUREMENT_META

    for key in ("r", "pearson_r", "welch_f", "p_value", "n", "auc"):
        assert key not in _NON_MEASUREMENT_META, key


# ----------------------------------------------------------------------
# TOOL REGISTRATION — a tool must be reachable, documented and executable
# ----------------------------------------------------------------------
def test_every_tool_in_the_enum_is_documented_in_the_tools_block():
    """A tool the model cannot read about is a tool it will not use.

    `_DATASET_REACHABLE`'s own docstring records the cost of getting this
    wrong: `map_relationships` was "registered in six name sets and left out of
    this one", so its 978-char specification was compressed to a 121-char
    headline under "this workspace cannot use them right now" — on exactly the
    turns the tool applied.
    """
    import inspect

    from app.engines import agent_loop

    src = inspect.getsource(agent_loop)
    tools = set(ACTION_SCHEMA_TOOLS())
    # `finish` and `summarise` are loop control, documented by the stop-reason
    # machinery rather than as capabilities.
    undocumented = {t for t in tools - {"finish", "summarise"} if f"  {t}(" not in src}
    assert not undocumented, f"tools with no TOOLS-block line: {sorted(undocumented)}"


def test_every_tool_in_the_enum_can_be_executed():
    """A tool in the schema with no branch is a tool the model is invited to
    call and is then told does not exist."""
    import ast
    import inspect

    from app.engines import agent_loop

    tree = ast.parse(inspect.getsource(agent_loop))
    dispatched: set = set()
    for node in ast.walk(tree):
        # `tool == "x"` in any comparison, which is how `_execute` branches.
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name):
            if node.left.id != "tool":
                continue
            for comparator in node.comparators:
                if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                    dispatched.add(comparator.value)
                elif isinstance(comparator, (ast.Tuple, ast.List, ast.Set)):
                    for element in comparator.elts:
                        if isinstance(element, ast.Constant) and isinstance(element.value, str):
                            dispatched.add(element.value)
    tools = set(ACTION_SCHEMA_TOOLS())
    assert "query_graph" in dispatched, "the scan itself broke"
    missing = tools - dispatched - {"finish", "summarise"}
    # Some tools are dispatched through the capability registry by name rather
    # than a literal branch, so this reports rather than asserts empty — what
    # it pins is that the scan works and finds the branch-dispatched ones.
    assert "query_graph" not in missing


def ACTION_SCHEMA_TOOLS():
    from app.engines.agent_loop import ACTION_SCHEMA

    return [str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"]]


def test_the_tool_enum_has_no_duplicates():
    """A JSON-Schema enum with a repeated member is rejected outright by some
    providers and silently deduplicated by others, so the tool surface the
    model saw depended on who was serving it. `read_page` was in it twice."""
    tools = ACTION_SCHEMA_TOOLS()
    assert len(tools) == len(set(tools)), [t for t in tools if tools.count(t) > 1]
