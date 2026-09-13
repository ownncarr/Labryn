"""The expanded model catalogue must be REACHABLE, not merely built.

This codebase has shipped ten complete-but-unwired mechanisms: engines that were
finished, tested, and called by nothing. A catalogue of anomaly detectors,
clusterings, encoders and torch architectures that no tool can invoke would be
the eleventh, and it would look exactly like success from inside the module that
owns the fits.

So these are WIRING assertions. They do not check that a clustering clusters --
that belongs to the module that fits it. They check that:

  * adding architectures added NO new capability id, so the six name sets this
    product keeps in lockstep (`agent_loop.ACTION_SCHEMA`'s tool enum, its
    `_execute` branch, `_GROUNDING_TOOLS`, `planner.PLANNABLE`,
    `pipeline_engine.REPLAYABLE` + `_TOOL_TO_CAPABILITY`,
    `pipeline_graph.KIND_CAPABILITIES`) did not have to grow, and anything that
    DOES register a second model-persisting id is caught here;
  * the consent gate still stands in front of a model trained mid-conversation,
    and still does NOT stand in front of a saved pipeline replaying one;
  * the selection suits the DATA -- 200 rows of tabular data are not offered a
    transformer, and the refusal says which measured fact ruled it out;
  * every key the new families put on a row was DECIDED, in either direction.

NON-VACUITY is asserted rather than assumed: the catalogue's size is read off
the live registry, so these tests fail if the catalogue quietly collapses back
to the single supervised tournament and they all start passing trivially.
"""
import importlib
import inspect
import re
from types import SimpleNamespace

import pytest

from app.api import models as models_api
from app.engines import capabilities, pipeline_engine
from app.engines.agent_loop import ACTION_SCHEMA, _GROUNDING_TOOLS, AgentLoop
from app.engines.capabilities import CapabilityRegistry, register_builtins
from app.engines.pipeline_engine import REPLAYABLE, _TOOL_TO_CAPABILITY
from app.engines.pipeline_graph import KIND_CAPABILITIES
from app.engines.planner import PLANNABLE
from app.engines.resources import KIND_MODEL
from app.engines.understanding import Intent, Understanding
from app.schemas import model as model_schema
from app.schemas.experiment import ModelExperiment
from tests.conftest import code_text


@pytest.fixture(scope="module")
def registry():
    """The REAL registry, built the way the product builds it.

    Not a copy and not a fixture list: a contract asserted against a
    hand-written set of ids is a contract with itself.
    """
    return register_builtins(CapabilityRegistry())


def _tools_for(capability_id: str) -> list[str]:
    """The loop tool names that reach a capability, via promotion's own table."""
    return [t for t, (cap, _args) in _TOOL_TO_CAPABILITY.items() if cap == capability_id]


# ---------------------------------------------------------------------------
# 1. One id, six name sets
# ---------------------------------------------------------------------------
def test_every_model_persisting_capability_is_in_all_six_name_sets(registry):
    """The tripwire that fires if the catalogue is ever split into ids.

    `tests/test_tool_contract.py` records the bug this shape prevents:
    `train_model` was in `planner.PLANNABLE` and was NOT a loop tool, so every
    plan asking for a model had that step silently marked "skipped" -- no
    error, no log line. A second capability id (`model_train_deep`, say) is six
    more chances at exactly that, which is why the families dispatch behind one
    id. This does not FORBID a second id; it forbids an unwired one.
    """
    persisting = [c for c in registry._caps.values() if c.persists == KIND_MODEL]
    assert persisting, "nothing in the registry persists a model, so this asserts nothing"

    for cap in persisting:
        tools = _tools_for(cap.id)
        assert tools, (
            f"{cap.id} persists a model but no loop tool maps to it in "
            "_TOOL_TO_CAPABILITY, so a run that used it can never be promoted"
        )
        assert cap.id in REPLAYABLE, f"{cap.id} cannot be replayed by a saved pipeline"
        assert any(cap.id in caps for caps in KIND_CAPABILITIES.values()), (
            f"{cap.id} belongs to no pipeline node kind, so no graph node can run it"
        )
        for tool in tools:
            assert tool in set(ACTION_SCHEMA["properties"]["tool"]["enum"]), (
                f"{tool} is promotable but the loop cannot be asked for it"
            )
            assert tool in PLANNABLE, f"{tool} cannot appear in a plan"
            assert tool in _GROUNDING_TOOLS, (
                f"{tool} trains a model and cannot ground a claim about one"
            )
            # The sixth set: the branch in `_execute`'s dispatch that runs it.
            # A name in the enum with no branch returns "Unknown tool".
            assert f'tool == "{tool}"' in code_text(inspect.getsource(AgentLoop._dispatch)), (
                f"{tool} has no branch in agent_loop._dispatch"
            )


def test_the_catalogue_grew_and_every_family_is_reachable_through_the_one_id(registry):
    """NON-VACUITY, counted off the registry rather than off a number here.

    Every assertion in this file is about a catalogue; if the catalogue is one
    supervised tournament again they all pass for free. The count comes from
    the capability's own published schema -- what a caller may actually ask for
    -- so a family that exists in `_CATALOGUE` and is not offered to callers
    does not count towards it.
    """
    schema = registry.get("model_train").input_schema
    families = schema["properties"]["family"]["enum"]

    assert len(families) > 1, (
        "the catalogue is back to a single family, so the selection, refusal and "
        "allow-list tests in this file are asserting nothing"
    )
    # The published enum IS the dispatch table's key set. Two copies of this
    # list is the defect the whole area exists to prevent.
    assert list(families) == [f.id for f in capabilities._CATALOGUE]
    assert capabilities._SUPERVISED in families, "the supervised tournament left the catalogue"
    # Reached through ONE id: the families are argument values, not tool names.
    assert not [f for f in families if f in registry._caps], (
        "a family id is also a capability id, which means it needs its own entry "
        "in all six name sets"
    )


def _dispatchable(fam) -> bool:
    """Can this family actually be RUN here -- asked of the module that owns it.

    The same two questions `capabilities._train_in_family` asks at call time,
    asked here against the module on disk. The supervised tournament is exempt
    because `_train_model` dispatches it inline through `ModelEngine`, not
    through `_FAMILY_ENTRY`.
    """
    if fam.id == capabilities._SUPERVISED:
        return True
    try:
        module = importlib.import_module(fam.module)
    except Exception:  # noqa: BLE001 -- torch, or the module, may be absent
        return False
    return callable(getattr(module, capabilities._FAMILY_ENTRY, None))


#: A file that satisfies every DATA condition in the catalogue: read, temporal,
#: with a target and far past every row floor. Built by hand rather than from a
#: CSV because the point is to leave the data with no say in the outcome -- what
#: is left declining a family is then the environment and nothing else.
_PERFECT = SimpleNamespace(
    was_read=True, is_temporal=True,
    order_reason="a date column was parsed", target="y",
)


def test_a_family_that_cannot_be_dispatched_is_never_OFFERED(registry):
    """The test the one above is NAMED for and did not do.

    `test_the_catalogue_grew_and_every_family_is_reachable_through_the_one_id`
    asserts that the published enum equals the catalogue ids -- which is true of
    a catalogue nothing can run. It shipped exactly that: `deep_tabular` was
    offered on any 6,000-row file, accepted by `_choose_family`, and then raised
    `app.engines.deep does not expose train()`, with a remediation addressed to
    whoever writes that module reaching the user verbatim through
    `agent_loop._execute` and `api/graph.py`.

    A CONTROL THAT WILL REFUSE MUST NOT OFFER ITSELF. So on a file that suits
    every family perfectly, each family is offered if and only if its module can
    be dispatched, and one that cannot is declined by name with the families
    that work named in the remediation. Both directions are asserted: a
    catalogue that declines everything fails here too.
    """
    catalogue = capabilities._catalogue_for(_PERFECT, 1_000_000, target="y")
    offered = {f["family"] for f in catalogue["offered"]}
    declined = {d["family"]: d["reason"] for d in catalogue["declined"]}

    runnable = [f for f in capabilities._CATALOGUE if _dispatchable(f)]
    assert runnable, "no family in the catalogue can be dispatched at all"

    for fam in capabilities._CATALOGUE:
        if _dispatchable(fam):
            assert fam.id in offered, (
                f"{fam.id} can be run and a file that suits every family was not "
                f"offered it: {declined.get(fam.id)}"
            )
            continue
        assert fam.id not in offered, (
            f"{fam.id} is offered on a file that suits it perfectly, and "
            f"{fam.module} has no {capabilities._FAMILY_ENTRY}() to run it -- so "
            "the offer is a promise that fails after it is accepted"
        )
        assert fam.module in declined[fam.id], (
            f"{fam.id} was declined without naming {fam.module}, so the reason "
            "cannot be acted on"
        )
        # ...and asking for it by name is refused with somewhere to go.
        with pytest.raises(capabilities.InvalidArguments) as refusal:
            capabilities._choose_family(fam.id, catalogue)
        assert capabilities._SUPERVISED in (refusal.value.remediation or ""), (
            "the refusal does not name a family that WOULD work on this file"
        )


# ---------------------------------------------------------------------------
# 2. Consent: gated mid-conversation, NOT gated on replay
# ---------------------------------------------------------------------------
def _turn(**kw) -> Understanding:
    """A turn a model actually read. `readable` is `method == "model"`."""
    kw.setdefault("intents", [Intent("analyse", "train me a model on this file")])
    return Understanding(
        restatement="train me a model", user_goal="", reasoning="", **kw
    )


def test_a_model_trained_mid_conversation_is_still_gated(temp_workspace):
    """Nobody asked, so nothing is trained -- for every family, one gate.

    Behavioural, not a source scan: the loop is asked to train and must answer
    with the OFFER instead. An unreadable turn is used because "nothing read
    this turn" must not clear a gate that protects something (three answers,
    and only "they asked" grants).
    """
    loop = AgentLoop("p-consent", understanding=None)
    observation, ok, error_class = loop._execute("train_model", {"path": "anything.csv"})

    assert not ok and error_class == "NotRequested"
    # A refusal must say what to do: the offer names the artefact, not just the no.
    assert "model" in observation.lower()


def test_the_gate_is_what_refuses_and_not_something_else(temp_workspace):
    """The other side of the same gate, so the test above is not vacuous.

    A gate that refuses every call is indistinguishable from a branch that is
    broken. With consent granted the call must get PAST the gate -- it then
    fails on the missing file, which is a different error class and proves the
    refusal above came from consent and not from the path.
    """
    loop = AgentLoop("p-consent", understanding=_turn(asks_to_create="model"))
    observation, ok, error_class = loop._execute("train_model", {"path": "anything.csv"})

    assert error_class != "NotRequested", "consent refused a turn that asked outright"
    # It reached the CAPABILITY, which is the proof that the gate let it
    # through rather than the gate merely crashing on the way: a gate that
    # raises is classified as an execution failure and would satisfy the line
    # above while letting nothing train.
    assert "model_train" in observation
    assert not ok, "there is no such file; this must not report success"


def test_a_saved_pipeline_replaying_a_model_is_deliberately_not_gated():
    """Design once, run repeatedly: the user consented when they saved it.

    Gating the replay would refuse the product. This is a source assertion
    because the property is an ABSENCE -- no consent consult anywhere on the
    replay path -- and an absence cannot be demonstrated by one call.

    IT LOOKS FOR THE CALL, NOT FOR THE WORD. `code_text` strips `#` and `/* */`
    comments but NOT docstrings, so a bare `"consent" not in ...` fires on any
    docstring that merely records why replay is ungated -- exactly the comment
    this codebase asks people to write. A guard firing on its own documentation
    has happened seven times here; this is the eighth kind, displaced from `#`
    to docstrings. `consent.gate` is the only consult there is (agent_loop
    calls nothing else), so that is what is forbidden.
    """
    assert "model_train" in REPLAYABLE, "a saved pipeline cannot train a model at all"
    assert not re.search(r"consent\s*\.\s*gate\b", code_text(inspect.getsource(pipeline_engine))), (
        "the pipeline replay path now consults consent, which refuses "
        "'design once, run repeatedly' for every pipeline the user already saved"
    )


# ---------------------------------------------------------------------------
# 3. The selection has to suit the data
# ---------------------------------------------------------------------------
def _csv(path, rows, *, with_clock):
    """A tabular file with a target, and a time axis only if asked for."""
    header = "day,x,y" if with_clock else "x,y"
    lines = [header]
    for i in range(rows):
        # `y` is a function of `x` so a target candidate exists to be detected.
        row = f"{i % 28 + 1:02d}/01/2024,{i % 97},{(i % 97) * 2}" if with_clock \
            else f"{i % 97},{(i % 97) * 2}"
        lines.append(row)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


@pytest.fixture()
def tiny_tabular(tmp_path):
    """200 rows, no clock. The file the user actually uploads."""
    from app.engines import dataset_nature

    return dataset_nature.describe(_csv(tmp_path / "tiny.csv", 200, with_clock=False))


def test_two_hundred_rows_of_tabular_data_are_not_offered_a_transformer(tiny_tabular):
    """The judgement this area owns, stated as the case that motivated it."""
    catalogue = capabilities._catalogue_for(tiny_tabular, 200, target="y")

    offered = {f["family"] for f in catalogue["offered"]}
    declined = {d["family"]: d for d in catalogue["declined"]}

    assert "deep_sequence" in declined, "a transformer was offered on 200 tabular rows"
    assert "deep_tabular" in declined
    assert "deep_sequence" not in offered

    # AND THE REFUSAL SAYS WHY, in measured facts rather than a shrug.
    reason = declined["deep_sequence"]["reason"]
    assert "200 rows" in reason and str(capabilities._DEEP_MIN_ROWS) in reason.replace(",", "")
    assert "time axis" in reason, "the missing clock is half the reason and is unstated"

    # The supervised tournament is still what "train a model" means here.
    assert catalogue["offered"][0]["family"] == capabilities._SUPERVISED
    assert capabilities._choose_family(None, catalogue) == capabilities._SUPERVISED


def test_asking_for_a_declined_family_is_refused_with_the_alternative(tiny_tabular):
    """A control that will refuse must not offer itself, and must say what to do."""
    catalogue = capabilities._catalogue_for(tiny_tabular, 200, target="y")

    with pytest.raises(capabilities.InvalidArguments) as e:
        capabilities._choose_family("deep_sequence", catalogue)
    assert "200 rows" in str(e.value)
    # The remediation names families that WOULD work on this file.
    assert capabilities._SUPERVISED in (e.value.remediation or "")

    with pytest.raises(capabilities.InvalidArguments) as unknown:
        capabilities._choose_family("wavelet_oracle", catalogue)
    assert "no model family" in str(unknown.value)


def test_the_row_floor_actually_discriminates(tmp_path):
    """Non-vacuity for the refusal above: a file that qualifies is OFFERED.

    Without this, `min_rows = 10**9` would pass every assertion in the test
    above while making the whole deep catalogue unreachable -- the unwired
    mechanism this file exists to prevent, arrived at from the other side.
    """
    from app.engines import dataset_nature

    big = dataset_nature.describe(
        _csv(tmp_path / "big.csv", capabilities._DEEP_MIN_ROWS + 10, with_clock=True)
    )
    catalogue = capabilities._catalogue_for(
        big, capabilities._DEEP_MIN_ROWS + 10, target="y"
    )
    offered = {f["family"] for f in catalogue["offered"]}
    reason = {d["family"]: d["reason"] for d in catalogue["declined"]}
    deep_tabular = next(f for f in capabilities._CATALOGUE if f.id == "deep_tabular")

    if _dispatchable(deep_tabular):
        assert "deep_tabular" in offered, "no file can ever reach the deep families"
    else:
        # The module that fits it is not available here, so the family is
        # declined for THAT -- but the floor must have stopped being the reason,
        # which is the property this test is about. Asserting "it is offered"
        # instead would make the row floor untestable wherever torch is absent,
        # and asserting nothing would let `min_rows = 10**9` back in.
        assert "needs at least" not in reason.get("deep_tabular", ""), (
            f"{capabilities._DEEP_MIN_ROWS + 10:,} rows still did not clear the floor, "
            "so no file can ever clear it"
        )
    if big.is_temporal:
        assert "needs at least" not in reason.get("deep_sequence", ""), (
            "the floor still declines deep_sequence on a file past it"
        )
    else:
        # The clock was not detected in this fixture, which is a fact about the
        # detector and not about the floor -- so say so rather than asserting a
        # property the file does not have.
        assert "time axis" in reason.get("deep_sequence", "")


def test_an_unread_file_is_not_reported_as_having_no_clock(tmp_path):
    """ABSENCE IS A REAL VALUE: unmeasured and measured-absent are not one fact."""
    from app.engines import dataset_nature

    missing = dataset_nature.describe(tmp_path / "nothing-here.csv")
    assert not missing.was_read, "the fixture is supposed to be an unreadable file"

    catalogue = capabilities._catalogue_for(missing, 10_000, target="y")
    reason = {d["family"]: d["reason"] for d in catalogue["declined"]}["deep_sequence"]

    assert "UNMEASURED" in reason, (
        "a file nothing could open was reported as carrying no time axis, which is "
        "a verdict about rows nobody read"
    )


def test_a_declined_family_names_what_was_not_considered(tiny_tabular):
    """`architectures` is UNREAD (None) or a list from the module that fits them.

    Never a copy kept here: a second list of architecture names goes on naming
    one for weeks after it is deleted. `None` is asserted to be distinguishable
    from `[]` because "we could not ask" and "it fits nothing" are different
    answers to the user.
    """
    catalogue = capabilities._catalogue_for(tiny_tabular, 200, target="y")
    entries = {e["family"]: e for e in catalogue["offered"] + catalogue["declined"]}
    for entry in entries.values():
        arch = entry["architectures"]
        assert arch is None or isinstance(arch, list)
        assert arch != [], (
            f"{entry['family']} reports an EMPTY architecture list; if the module "
            "could not be asked, that is None"
        )

    # NON-VACUITY, and the half that was missing: forbidding only `[]` left
    # `None` -- the value the broken state produces -- allowed everywhere, so
    # stubbing `_architectures` to always answer None passed every test in this
    # file. A family whose module DOES publish the mapping must come back with
    # it, verbatim, or the mechanism is not running at all.
    answered = 0
    for fam in capabilities._CATALOGUE:
        try:
            module = importlib.import_module(fam.module)
        except Exception:  # noqa: BLE001 -- UNREAD is a legitimate answer
            continue
        published = getattr(module, capabilities._FAMILY_ARCHITECTURES, None)
        if not isinstance(published, dict) or fam.id not in published:
            continue
        answered += 1
        assert entries[fam.id]["architectures"] == [str(n) for n in published[fam.id]], (
            f"{fam.module} publishes what {fam.id} fits and the catalogue entry does "
            "not carry it, so 'not considered' is indistinguishable from 'unreadable'"
        )
        assert entries[fam.id]["architectures"], (
            f"{fam.module} publishes an empty list for {fam.id}"
        )
    assert answered, (
        "no family module published an ARCHITECTURES mapping, so every entry above "
        "is None for free and this test asserts nothing"
    )


# ---------------------------------------------------------------------------
# 4. The read-side allow-list
# ---------------------------------------------------------------------------
def test_the_new_family_keys_were_each_decided():
    """Every key the new families add is either sent or named as never-sent."""
    decided = set(models_api._MODEL_FIELDS) | set(models_api.NOT_SENT)
    for key in ("silhouette", "contamination", "explainedVariance",
                "stoppedEpoch", "torchVersion", "lossCurve", "family"):
        assert key in decided, f"{key} is on the new rows and nobody decided about it"

    # And the two sides are disjoint, or "decided" means nothing.
    assert not set(models_api._MODEL_FIELDS) & set(models_api.NOT_SENT)


def test_the_allow_list_is_composed_from_its_owners_not_retyped():
    """A rename in either schema must not silently stop a field crossing.

    `_MODEL_FIELDS` used to repeat, by hand, all of `ModelExperiment`'s fields
    and all of `schemas.model.CONTRACT_FIELDS`. Three files holding one list is
    the duplicate-fact defect; this fails if a copy is reintroduced.
    """
    sent = set(models_api._MODEL_FIELDS)
    assert set(ModelExperiment.model_fields) - set(models_api.NOT_SENT) <= sent
    assert set(model_schema.CONTRACT_FIELDS) - set(models_api.NOT_SENT) <= sent


def test_every_key_a_family_module_actually_writes_was_decided(tmp_path, temp_workspace):
    """The allow-list against REAL ROWS, not against a row this test wrote.

    It used to hand-build a dict carrying `silhouette`, `torchVersion` and a
    `.joblib` path and then assert `_client_model` passed the first two through
    and dropped the last -- i.e. it tested the allow-list against itself, and
    every key it "proved" crosses is a key no engine writes. A real clustering
    persists none of the six family fields (its silhouette is folded into
    `metricName`/`metricScore`) and DOES persist `artifactPath`, so the
    subtraction is the part with something to do.

    So: train what can actually be trained here and assert about what comes
    back. A key on a real row that is named neither in `_MODEL_FIELDS` nor in
    `NOT_SENT` is a key nobody decided about -- which is how `code`,
    `trainingScript` and `artifactPath` reached clients before the allow-list.
    """
    csv = tmp_path / "real.csv"
    csv.write_text(
        "\n".join(["x,y,z"] + [f"{i % 97},{(i % 89) * 2},{(i * 7) % 53}" for i in range(5200)]),  # 5,000 is deep_tabular's floor; at 600 the deep keys were never exercised
        encoding="utf-8",
    )

    rows: list[dict] = []
    trained: list[str] = []
    for fam in capabilities._CATALOGUE:
        if fam.id == capabilities._SUPERVISED or not _dispatchable(fam):
            continue
        try:
            result = capabilities._train_model(str(csv), family=fam.id, max_time_min=1)
        except (capabilities.EnvironmentUnavailable, capabilities.InvalidArguments):
            # This file does not suit that family (an encoder needs two columns
            # to survive preprocessing). It wrote no rows, so it makes no claim
            # about the allow-list either way.
            continue
        trained.append(fam.id)
        rows.extend(result["models"])

    assert rows, f"no family could be trained here ({trained}), so this asserts nothing"
    # NON-VACUITY, and the reason the fixture is 5,200 rows: if the deep family
    # silently declines, `stoppedEpoch` / `torchVersion` / `lossCurve` are never
    # put in front of the allow-list and this test quietly stops covering the
    # keys most likely to reach a client undeclared.
    assert "deep_tabular" in trained, (
        f"the deep family declined, so its keys were never checked: trained={trained}"
    )

    decided = set(models_api._MODEL_FIELDS) | set(models_api.NOT_SENT)
    for row in rows:
        undecided = sorted(set(row) - decided)
        assert not undecided, (
            f"{undecided} is on a row a family module really wrote and is neither sent "
            "nor named in NOT_SENT, so nobody decided about it"
        )
        sent = models_api._client_model(row)
        assert "artifactPath" not in sent and "lossCurve" not in sent
        # Values, not just keys: a host path under a friendlier name is still a leak.
        assert not [k for k, v in sent.items() if isinstance(v, str) and ".joblib" in v]
        assert sent.get("id") == row["id"], "the allow-list dropped the row's own id"

    assert any("artifactPath" in r for r in rows), (
        "no real row carried a host path, so the subtraction above dropped nothing "
        "and the leak half of this test is vacuous"
    )
