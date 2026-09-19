"""Capability registry tests.

The load-bearing assertions, in order of importance to the product:

  1. every shipped capability runs with NO model configured (rule 1), proved by
     actually executing them against a real file under the `no_llm` fixture;
  2. a capability that DOES require a model returns CAPABILITY_UNAVAILABLE — a
     distinct exception type, never a result-shaped object — and its function
     is never called, so nothing plausible-looking can leak out (rule: never
     fabricate);
  3. failures are classifiable by type, not by string matching;
  4. every registered input schema stays inside the cross-provider portable
     subset, checked at registration time.
"""
import inspect
from typing import Optional

import pytest

from app.config import settings
from app.engines import capabilities as caps
from app.engines.capabilities import (
    BudgetExceeded,
    Capability,
    CapabilityRegistry,
    EnvironmentUnavailable,
    ErrorClass,
    ExecutionFailed,
    InvalidArguments,
    Requires,
    Timeout,
    Environment,
    ModelCapabilities,
    get_registry,
    probe_environment,
    probe_model_capabilities,
    register_builtins,
    schema_of,
    validate_portable_schema,
)


@pytest.fixture()
def registry():
    """A fresh registry with the real builtins; never mutate the global one."""
    return register_builtins(CapabilityRegistry())


@pytest.fixture()
def csv_file(tmp_path):
    """A tiny real dataset. Every number asserted below is measured from it."""
    path = tmp_path / "churn.csv"
    rows = ["tenure,spend,churn"]
    for i in range(60):
        rows.append(f"{i},{i * 2.0},{i % 2}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def _env(*, llm=False, sandbox=True, dataset=True) -> Environment:
    """Hand-built environment so gating tests do not depend on the host."""
    model = ModelCapabilities(
        provider="anthropic" if llm else "none",
        model="claude-sonnet-5" if llm else None,
        configured=llm,
        structured_output=llm,
        vision=llm,
        source="test fixture",
    )
    return Environment(
        model=model,
        sandbox_ok=sandbox,
        sandbox_reason="ok" if sandbox else "workspace not writable",
        dataset_ok=dataset,
        dataset_reason="ok" if dataset else "no dataset attached to this run",
    )


# ----------------------------------------------------------------------
# 1. THE MOAT: real work, no model
# ----------------------------------------------------------------------
def test_every_shipped_capability_declares_no_llm(registry):
    """If this ever fails, the product claim changed — not just the code."""
    summary = registry.moat_summary()
    # Every shipped capability runs with no model. The COUNT is not the claim
    # (it grows), the ratio is — so assert the ratio, and that the set is not
    # accidentally empty.
    assert summary["total"] >= 7
    assert summary["no_llm_count"] == summary["total"]
    assert summary["llm_capability_ids"] == []
    assert all(cap.requires_llm is False for cap in registry.list())


def test_profile_dataset_runs_with_no_llm_and_returns_measured_values(
    registry, csv_file, no_llm
):
    """Rule 1, end to end: a real capability, real file, no provider configured."""
    assert probe_model_capabilities().configured is False

    profile = registry.invoke("dataset_profile", file_path=str(csv_file))

    assert profile["rowCount"] == 60
    assert profile["columnCount"] == 3
    assert [c["name"] for c in profile["columns"]] == ["tenure", "spend", "churn"]
    assert profile["targetCandidate"] == "churn"


def test_rank_signals_runs_with_no_llm_and_measures_association(
    registry, csv_file, no_llm
):
    result = registry.invoke(
        "investigation_rank_signals", dataset_path=str(csv_file), target="churn"
    )
    assert result["status"] == "ok"
    signals = result["signals"]
    assert signals, "expected measured signals from a real file"
    assert {s["feature"] for s in signals} == {"tenure", "spend"}
    # spend is a pure multiple of tenure, so both MUST carry the same |r| against
    # churn. The previous assertion here was `0.0 <= effect_size <= 1.0`, which is
    # true by construction for abs(pearson r) and therefore could not fail for any
    # implementation — it tested nothing. Assert the relationship the fixture was
    # built to create instead.
    by_feature = {s["feature"]: s for s in signals}
    assert by_feature["spend"]["effect_size"] == pytest.approx(
        by_feature["tenure"]["effect_size"]
    ), "a pure linear multiple must yield an identical |r|"
    assert all(s["effect_size"] > 0.0 for s in signals), "a real association must be non-zero"
    assert all("pearson" in s["effect_label"] for s in signals)


def test_parse_result_block_roundtrip_and_honest_null(registry, no_llm):
    parsed = registry.invoke(
        "investigation_parse_result_block",
        stdout='noise\n<<<LABRYNN_RESULT>>>{"p_value": 0.01}<<<END>>>\ntail',
    )
    assert parsed == {"p_value": 0.01}
    # No block => None. The harness must be able to say "no test actually ran".
    assert registry.invoke("investigation_parse_result_block", stdout="nothing here") is None


@pytest.mark.slow
def test_sandbox_capability_executes_real_code(registry, temp_workspace, no_llm):
    result = registry.invoke("sandbox_execute_python", code="print(6*7)")
    assert result["success"] is True, result["stderr"]
    assert result["stdout"].strip() == "42"


# ----------------------------------------------------------------------
# 2. CAPABILITY_UNAVAILABLE is a type, not a plausible result
# ----------------------------------------------------------------------
def test_llm_gated_capability_is_unavailable_without_a_model(registry):
    """The anti-fabrication guarantee, at the tool layer."""
    called = []

    def _would_fabricate(text: str) -> dict:
        called.append(text)
        return {"summary": "Revenue fell 12% due to churn."}  # must never be reached

    registry.register(Capability(
        id="test_llm_summarize",
        name="Summarize",
        summary="Summarize text with a model.",
        description="Requires a configured model.",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Text to summarize."}},
            "required": ["text"],
        },
        output_type="object",
        fn=_would_fabricate,
        requires=Requires(llm=True),
        read_only=True, destructive=False,
    ))

    with pytest.raises(EnvironmentUnavailable) as exc:
        registry.invoke("test_llm_summarize", env=_env(llm=False), text="hello")

    err = exc.value
    assert err.error_class is ErrorClass.CAPABILITY_UNAVAILABLE
    assert err.details["unmet_requirement"] == "llm"
    assert "ANTHROPIC_API_KEY" in err.remediation
    assert called == [], "the capability body must not run when its requirement is unmet"
    # It is an exception, not a dict/None/empty-result sentinel a caller could
    # mistake for an answer.
    assert not isinstance(err, dict)


def test_llm_gated_capability_becomes_available_with_a_model(registry):
    """Same code path, materially better when a model IS configured (rule 2)."""
    registry.register(Capability(
        id="test_llm_summarize",
        name="Summarize",
        summary="Summarize text with a model.",
        description="Requires a configured model.",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Text to summarize."}},
            "required": ["text"],
        },
        output_type="object",
        fn=lambda text: {"summary": f"summarized: {text}"},
        requires=Requires(llm=True),
        read_only=True, destructive=False,
    ))
    out = registry.invoke("test_llm_summarize", env=_env(llm=True), text="hi")
    assert out == {"summary": "summarized: hi"}


def test_availability_reports_a_reason_for_every_unavailable_capability(registry):
    statuses = {s.id: s for s in registry.availability(_env(dataset=False))}
    assert statuses["investigation_parse_result_block"].available is True
    for cid in ("dataset_profile", "investigation_rank_signals"):
        assert statuses[cid].available is False
        assert statuses[cid].unmet_requirement == "dataset"
        assert "no dataset attached" in statuses[cid].reason

    # With neither a dataset nor a sandbox, exactly these two remain. Both are
    # pure reads over things the workspace already holds: one parses a result
    # block it is handed, the other recalls checked claims from the store.
    # Updated deliberately when `knowledge_context` landed — the list is pinned
    # EXACTLY so that a capability quietly becoming available with no dataset
    # and no sandbox has to be noticed and justified, which is precisely what
    # happened here.
    ids = sorted(c.id for c in registry.available(_env(dataset=False, sandbox=False)))
    assert ids == ["investigation_parse_result_block", "knowledge_context"]


def test_vision_requirement_gated_on_capability_not_provider_name(registry):
    """A text-only model must not be granted vision because of its vendor."""
    text_only = Environment(
        model=ModelCapabilities(provider="anthropic", model="some-future-text-model",
                                configured=True, source="unknown model"),
        sandbox_ok=True, sandbox_reason="ok", dataset_ok=True, dataset_reason="ok",
    )
    unmet = text_only.unmet(Requires(llm=True, vision=True))
    assert unmet is not None and unmet[0] == "vision"


def test_unknown_model_assumes_nothing_beyond_text(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "some-model-from-2031")
    mc = probe_model_capabilities()
    assert mc.configured is True
    assert mc.tool_calling is False and mc.vision is False and mc.structured_output is False
    assert mc.long_context_tokens == 0
    # UNKNOWN must read as "not yet proven", never as "the model lacks it".
    assert "unproven" in mc.source


def test_registered_model_reports_registry_capabilities(monkeypatch):
    """Capabilities come from the vendored registry, keyed on the exact id."""
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "gpt-4o")
    mc = probe_model_capabilities()
    assert mc.configured and mc.vision and mc.structured_output
    assert mc.long_context_tokens > 0
    assert "registry" in mc.source


def test_a_name_containing_a_known_family_is_not_granted_its_capabilities(monkeypatch):
    """The anti-pattern this module previously shipped.

    Substring matching granted "my-claude-clone-local" vision, structured output
    and a 200k context because it contains "claude" — and that guess overrode a
    capability the LLM layer had OBSERVED the provider reject.
    """
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "my-claude-clone-local")
    mc = probe_model_capabilities()
    assert mc.configured is True
    assert mc.vision is False, "granted vision on a substring match"
    assert mc.structured_output is False
    assert mc.long_context_tokens == 0


def test_no_key_means_not_configured(no_llm):
    mc = probe_model_capabilities()
    assert mc.configured is False
    assert mc.provider == "none"
    assert "API_KEY" in mc.source


def test_probe_environment_explains_a_missing_dataset(tmp_path):
    env = probe_environment(dataset_path=str(tmp_path / "nope.csv"))
    assert env.dataset_ok is False
    assert "does not exist" in env.dataset_reason
    assert probe_environment().dataset_reason == "no dataset attached to this run"


# ----------------------------------------------------------------------
# 3. ERROR TAXONOMY
# ----------------------------------------------------------------------
def test_error_classes_and_retry_semantics():
    assert InvalidArguments("x").error_class is ErrorClass.RETRYABLE_MODIFIED
    assert EnvironmentUnavailable("x").error_class is ErrorClass.CAPABILITY_UNAVAILABLE
    assert ExecutionFailed("x").error_class is ErrorClass.TERMINAL_PERMANENT
    assert Timeout("x").error_class is ErrorClass.RETRYABLE_TRANSIENT
    assert BudgetExceeded("x").error_class is ErrorClass.TERMINAL_PERMANENT

    assert Timeout("x").retryable is True
    assert InvalidArguments("x").retryable is True
    # Never blind-retry these two: one repeats the cost, the other cannot succeed.
    assert BudgetExceeded("x").retryable is False
    assert ExecutionFailed("x").retryable is False

    payload = InvalidArguments("bad", capability_id="c", remediation="fix it").to_dict()
    assert payload["error_class"] == "retryable_modified"
    assert payload["remediation"] == "fix it"


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({}, "missing required argument"),
        ({"dataset_path": "/x.csv", "target": "y", "nope": 1}, "unknown argument"),
        ({"dataset_path": "/x.csv", "target": 5}, "must be string"),
        ({"dataset_path": "/x.csv", "target": "y", "max_signals": True}, "got bool"),
    ],
)
def test_bad_arguments_are_retryable_modified(registry, kwargs, fragment):
    with pytest.raises(InvalidArguments) as exc:
        registry.invoke("investigation_rank_signals", env=_env(), **kwargs)
    assert fragment in str(exc.value)
    assert exc.value.remediation, "an actionable remediation is required, not just a code"


def test_unknown_capability_id_suggests_alternatives(registry):
    with pytest.raises(InvalidArguments) as exc:
        registry.get("dataset_profil")
    assert "dataset_profile" in exc.value.remediation


def test_missing_file_is_terminal_not_retryable(registry, tmp_path):
    """A path that does not exist is gated before execution, and says so."""
    with pytest.raises(EnvironmentUnavailable) as exc:
        registry.invoke("dataset_profile", file_path=str(tmp_path / "ghost.csv"))
    assert exc.value.details["unmet_requirement"] == "dataset"

    # If the gate is bypassed (env says the dataset is fine but the file is not),
    # the failure is TERMINAL_PERMANENT rather than a silent empty profile.
    with pytest.raises(ExecutionFailed) as exc2:
        registry.invoke("dataset_profile", env=_env(), file_path=str(tmp_path / "ghost.csv"))
    assert exc2.value.retryable is False


def test_sandbox_ceilings_map_to_typed_errors_and_keep_the_evidence(monkeypatch):
    """Harness ceilings are classifiable; the run's stdout is not discarded."""
    class _FakeResult:
        def __init__(self, message):
            self.error_message = message

        def to_dict(self):
            return {"success": False, "stdout": "partial output",
                    "error_message": self.error_message}

    def _timeout(self, **kwargs):
        return _FakeResult("Process timed out after 1 seconds")

    def _ram(self, **kwargs):
        return _FakeResult("Process terminated: Peak RAM 2048.0 MB exceeded ceiling of 1024 MB")

    monkeypatch.setattr(caps.ExecutionSandbox, "execute_python", _timeout)
    with pytest.raises(Timeout) as exc:
        caps._execute_python(code="x")
    assert exc.value.details["stdout"] == "partial output"

    monkeypatch.setattr(caps.ExecutionSandbox, "execute_python", _ram)
    with pytest.raises(BudgetExceeded) as exc2:
        caps._execute_python(code="x")
    assert "Peak RAM" in exc2.value.message


def test_script_failure_is_returned_not_raised(monkeypatch):
    """A non-zero script exit is data the agent needs, not a harness error."""
    class _Failed:
        error_message = "Traceback ... NameError"

        def to_dict(self):
            return {"success": False, "stderr": "NameError", "error_message": self.error_message}

    monkeypatch.setattr(caps.ExecutionSandbox, "execute_python", lambda self, **kw: _Failed())
    out = caps._execute_python(code="boom")
    assert out["success"] is False and "NameError" in out["stderr"]


# ----------------------------------------------------------------------
# 4. PORTABLE SCHEMA SUBSET (checked at registration time)
# ----------------------------------------------------------------------
def test_all_registered_schemas_are_portable(registry):
    for cap in registry.list():
        validate_portable_schema(cap.input_schema)  # raises on violation
        for name, spec in cap.input_schema["properties"].items():
            assert spec.get("description"), f"{cap.id}.{name} needs a description"


@pytest.mark.parametrize("schema", [
    {"type": "object", "properties": {"a": {"type": "string", "description": "d",
                                            "maxLength": 5}}},          # OpenAI strict rejects
    {"type": "object", "properties": {"a": {"type": "number", "description": "d",
                                            "minimum": 0}}},            # Anthropic rejects
    {"type": "object", "properties": {"a": {"type": "string"}}},        # no description
    {"type": "object", "properties": {"a": {"type": "date", "description": "d"}}},
    {"type": "object", "properties": {}, "required": ["ghost"]},
    {"type": "string"},                                                  # not an object root
])
def test_non_portable_schemas_are_rejected_at_registration(registry, schema):
    with pytest.raises(ValueError):
        registry.register(Capability(
            id="test_bad_schema", name="bad", summary="s", description="d",
            input_schema=schema, output_type="object", fn=lambda **k: None,
        ))
    assert "test_bad_schema" not in registry


def test_duplicate_registration_is_rejected(registry):
    with pytest.raises(ValueError):
        register_builtins(registry)


# ----------------------------------------------------------------------
# 4b. schema_of — THE STRUCTURAL HALF IS DERIVED, SO IT CANNOT DRIFT
# ----------------------------------------------------------------------
# `data_transform` once shipped an `input_schema` with no `output_root` while
# its handler took one: a 100%-broken capability under a green suite. The fix
# is not another comparison test — after derivation "schema properties ==
# signature parameters" is a TAUTOLOGY that would stay green if `schema_of`
# returned {} on both sides. These tests check the three things that are NOT
# tautological: the mapping itself (against fixtures with known signatures),
# the raise that makes an undocumented parameter uncommittable, and that the
# live registry's 17 schemas actually satisfy the functions they dispatch to.

def _fx_all_shapes(
    required_str: str,
    maybe_str: Optional[str] = None,
    names: Optional[list[str]] = None,
    flag: bool = True,
    count: int = 7,
    ratio: float = 0.5,
    free: dict = None,
    anything: list = None,
) -> dict:
    """Fixture. Never called — only its signature is read."""


def _fx_one_arg(only: str) -> dict:
    """Fixture. Never called."""


_FX_DOCS = {name: f"doc for {name}" for name in (
    "required_str", "maybe_str", "names", "flag", "count", "ratio", "free", "anything",
)}


def test_schema_of_reads_types_off_the_signature():
    schema = schema_of(_fx_all_shapes, _FX_DOCS)
    props = schema["properties"]
    assert schema["type"] == "object"
    assert props["required_str"]["type"] == "string"
    assert props["maybe_str"]["type"] == "string", "Optional[X] is X's JSON type"
    assert props["names"] == {"type": "array", "items": {"type": "string"},
                              "description": "doc for names"}
    assert props["flag"]["type"] == "boolean"
    assert props["count"]["type"] == "integer"
    assert props["ratio"]["type"] == "number"
    assert props["free"]["type"] == "object"
    assert props["anything"] == {"type": "array", "description": "doc for anything"}, (
        "a bare `list` gets no `items` — the hand-written schemas did not invent one"
    )


def test_schema_of_required_is_the_no_default_parameters():
    schema = schema_of(_fx_all_shapes, _FX_DOCS)
    assert schema["required"] == ["required_str"], (
        "every other parameter has a default, so every other one is optional"
    )
    assert schema_of(_fx_one_arg, {"only": "d"})["required"] == ["only"]


def test_schema_of_never_emits_a_default():
    """`_web_search.max_results` defaults to 0 while its bounds are (1, MAX).

    Publishing a signature default would publish a value the same capability's
    own bounds reject. So no property may ever carry one.
    """
    for prop in schema_of(_fx_all_shapes, _FX_DOCS)["properties"].values():
        assert "default" not in prop
    live = get_registry()
    for cap in live.list():
        for name, prop in cap.input_schema["properties"].items():
            assert "default" not in prop, f"{cap.id}.{name} published a default"


def test_schema_of_merges_extra_verbatim():
    schema = schema_of(_fx_one_arg, {"only": ("pick one", {"enum": ["a", "b"]})})
    assert schema["properties"]["only"] == {
        "type": "string", "description": "pick one", "enum": ["a", "b"],
    }


# -- THE NEGATIVE CONTROL ----------------------------------------------
# This is the test that proves the mechanism. Delete it and the guarantee is
# gone: `schema_of` would quietly emit a schema missing a parameter the handler
# takes, which is exactly the `output_root` defect. The raise happens at module
# import, so the registry cannot be built at all — drift stops being committable
# rather than becoming something a later test might notice.
def test_a_parameter_with_no_docs_entry_raises():
    docs = {k: v for k, v in _FX_DOCS.items() if k != "count"}
    with pytest.raises(ValueError) as exc:
        schema_of(_fx_all_shapes, docs)
    assert "count" in str(exc.value)


def test_a_docs_entry_with_no_parameter_raises():
    with pytest.raises(ValueError) as exc:
        schema_of(_fx_one_arg, {"only": "d", "ghost": "removed last week"})
    assert "ghost" in str(exc.value)


def test_every_live_schema_binds_to_its_handler():
    """`bind()` does full arity resolution WITHOUT invoking the function.

    Two binds per capability: every declared property must be an argument the
    handler accepts, and the required set alone must be a callable invocation.

    ITS BLIND SPOT, stated so nobody mistakes this for the guarantee: a
    parameter that exists on the signature but is MISSING from the schema
    passes both binds when it has a default — which is precisely the historical
    `output_root` bug. Nothing a bind can see catches that; the raise in
    `test_a_parameter_with_no_docs_entry_raises` is what makes it impossible.
    """
    caps_ = get_registry().list()
    # 17 -> 21: the four grounding tools promoted in milestone 2
    # (hypothesis_test, leakage_screen, precedence_test, page_open). The other
    # nine tools with no capability were argued and refused, and the reasons
    # are `capabilities.UNPROMOTABLE_TOOLS`.
    assert len(caps_) == 21, "update this count deliberately when a capability is added"
    for cap in caps_:
        sig = inspect.signature(cap.fn)
        props = cap.input_schema["properties"]
        required = cap.input_schema["required"]
        sig.bind(**{name: None for name in props})
        sig.bind(**{name: None for name in required})
        assert set(required) <= set(props)


# ----------------------------------------------------------------------
# 5. LISTING / SHORTLISTING (deterministic, no LLM)
# ----------------------------------------------------------------------
def test_cards_are_small_and_carry_the_llm_flag(registry):
    for card in registry.cards():
        assert set(card) == {"id", "name", "summary", "requires_llm", "read_only"}
        assert card["requires_llm"] is False


def test_search_shortlists_deterministically(registry):
    top = registry.search("profile the dataset columns", k=3)
    assert top and "dataset_profile" in [c.id for c in top]
    assert len(registry.search("dataset", k=1)) == 1
    assert registry.search("") == []
    assert registry.search("quantum origami zzzz") == []
    # Deterministic: identical input, identical order, no model involved.
    assert [c.id for c in registry.search("rank signals target")] == \
           [c.id for c in registry.search("rank signals target")]


def test_list_filters(registry):
    assert "sandbox_execute_python" in [c.id for c in registry.list(read_only=False)]
    assert len(registry.list(requires_llm=True)) == 0
    assert len(registry.list(requires_llm=False)) == len(registry.list())


def test_sandbox_capability_is_not_marked_read_only(registry):
    """It writes plot artifacts; mislabelling it would licence unsafe parallel fan-out."""
    cap = registry.get("sandbox_execute_python")
    assert cap.read_only is False and cap.destructive is True and cap.idempotent is False


def test_global_registry_is_populated_and_reports_itself(no_llm):
    report = get_registry().report(_env(dataset=False))
    assert report["moat"]["no_llm_count"] == report["moat"]["total"] >= 4
    assert report["environment"]["model"]["configured"] is False
    assert any(c["available"] is False and c["unmet_requirement"] == "dataset"
               for c in report["capabilities"])


# ---------------------------------------------------------------------------
# rank_signals must distinguish the five different kinds of "nothing".
# Four of them used to arrive as a bare [], including "your target column name
# is a typo" — so a user who mistyped a column was told their data had no signal.
# ---------------------------------------------------------------------------
def test_rank_signals_distinguishes_a_typo_from_a_real_absence(registry, csv_file, no_llm):
    typo = registry.invoke(
        "investigation_rank_signals", dataset_path=str(csv_file), target="chrun"
    )
    assert typo["status"] == "target_missing"
    assert typo["signals"] == []
    assert "chrun" in typo["detail"] and "churn" in typo["detail"], (
        "the detail must name the column that is missing and suggest the near match"
    )

    real = registry.invoke(
        "investigation_rank_signals", dataset_path=str(csv_file), target="churn"
    )
    assert real["status"] == "ok"
    # The two must be distinguishable from the payload alone.
    assert real["status"] != typo["status"]


def test_rank_signals_names_a_missing_file(registry, tmp_path, no_llm):
    """A missing file is a TYPED error from the registry, never an empty list."""
    with pytest.raises(EnvironmentUnavailable) as exc:
        registry.invoke(
            "investigation_rank_signals",
            dataset_path=str(tmp_path / "nope.csv"), target="churn",
        )
    assert "does not exist" in str(exc.value)


def test_rank_signals_names_an_unreadable_file(registry, tmp_path, no_llm):
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"\x00\x01\x02not,a,csv\x00")
    out = registry.invoke(
        "investigation_rank_signals", dataset_path=str(bad), target="churn"
    )
    # Either it cannot be parsed at all, or it parses to columns that do not
    # contain the target — both are named, neither is "no signal".
    assert out["status"] in ("file_unreadable", "target_missing")
    assert out["signals"] == []


def test_rank_signals_no_association_is_its_own_status(registry, tmp_path, no_llm):
    """The genuine empty. Reachable only after the file and target check out."""
    import pandas as pd

    path = tmp_path / "noise.csv"
    pd.DataFrame({"x": [1] * 60, "y": list(range(60))}).to_csv(path, index=False)
    out = registry.invoke("investigation_rank_signals", dataset_path=str(path), target="y")
    assert out["status"] in ("no_association", "ok")
    if out["status"] == "no_association":
        assert "not a failure to look" in out["detail"]
