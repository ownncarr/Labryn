"""Per-pipeline run configuration: stateless replay vs a standing pipeline.

The rule under test is not "the value round-trips". It is that a setting either
CHANGES BEHAVIOUR or is REPORTED as not doing so — because a settings page that
offers a switch it drops is a lie with a checkbox next to it, and this codebase
has shipped that twice already (a chip reporting a policy nobody read, and a
modal announcing "Saved to this workspace" on a route returning 405).
"""

import pytest

from app.engines.pipeline_config import (
    ENFORCED,
    MODE_STANDING,
    MODE_STATELESS,
    NOT_YET_REASONS,
    ConfigError,
    PipelineConfig,
    effective,
)


# ---------------------------------------------------------------------------
# The safe default
# ---------------------------------------------------------------------------
def test_the_default_is_stateless():
    """The safe default is the one that changes nothing."""
    cfg = PipelineConfig()
    assert cfg.mode == MODE_STATELESS
    assert cfg.register_models is False
    assert cfg.write_findings is False


def test_an_unconfigured_pipeline_keeps_the_behaviour_it_already_had():
    """Absence means "behave as before", NOT "adopt the new safe default".

    Every pipeline already saved has no config row, and those pipelines already
    registered the champions they trained. Defaulting them to stateless would
    not avoid a retroactive change — it would BE one, in the restrictive
    direction, making a model the product produced unreachable through the
    product. That is the defect `test_a_replay_registers_the_model_it_trains`
    exists to prevent, and it caught this.
    """
    cfg = effective(None)
    assert cfg.register_models is True
    assert cfg.mode == MODE_STANDING, (
        "reported as standing because that is what these pipelines have in fact "
        "been doing; calling it stateless while it registers models would be the "
        "mislabelling this module was written to stop"
    )
    assert "not configured" in cfg.note, "the readback must say the mode was not chosen"
    assert effective({}).register_models is True


def test_a_NEW_pipeline_still_defaults_to_stateless():
    """The safe default was right for a new pipeline and wrong for an old one."""
    assert PipelineConfig().mode == MODE_STATELESS
    assert PipelineConfig().register_models is False


# ---------------------------------------------------------------------------
# The contradiction
# ---------------------------------------------------------------------------
def test_stateless_plus_register_models_is_refused_not_resolved():
    with pytest.raises(ConfigError) as e:
        PipelineConfig(mode=MODE_STATELESS, register_models=True).validate()
    msg = str(e.value)
    assert "contradiction" in msg
    assert MODE_STANDING in msg, "say what to do instead"


def test_stateless_plus_write_findings_is_refused():
    with pytest.raises(ConfigError):
        PipelineConfig(mode=MODE_STATELESS, write_findings=True).validate()


def test_a_stored_row_that_contradicts_itself_resolves_to_the_SAFE_side():
    """A hand-edited or foreign-build row must not grant what the rules refuse.

    Resolved rather than raised: refusing to run a pipeline the user already
    approved because its settings row disagrees with itself is the worse
    failure. Resolving toward the safe side is the direction that cannot
    surprise anyone.
    """
    cfg = effective({"mode": MODE_STATELESS, "register_models": True,
                     "write_findings": True})
    assert cfg.mode == MODE_STATELESS
    assert cfg.register_models is False
    assert cfg.write_findings is False


def test_standing_may_register_models():
    cfg = PipelineConfig(mode=MODE_STANDING, register_models=True)
    cfg.validate()
    assert effective(cfg.as_dict()).register_models is True


@pytest.mark.parametrize("bad", [
    {"mode": "whatever"},
    {"on_failure": "explode"},
    {"on_schema_drift": "shrug"},
    {"keep_run_history": 0},
])
def test_invalid_values_are_refused(bad):
    with pytest.raises(ConfigError):
        PipelineConfig(**bad).validate()


def test_an_unknown_key_from_a_later_build_does_not_crash_an_earlier_one():
    cfg = PipelineConfig.from_dict({"mode": MODE_STANDING, "some_future_switch": 7})
    assert cfg.mode == MODE_STANDING


# ---------------------------------------------------------------------------
# Honesty about what is wired
# ---------------------------------------------------------------------------
def test_a_setting_the_runtime_ignores_is_reported_as_ignored():
    cfg = PipelineConfig(mode=MODE_STANDING, schedule="0 6 * * *",
                         verdict_feedback=True)
    pending = {p["setting"] for p in cfg.unenforced()}
    assert pending == {"schedule", "verdict_feedback"}
    for item in cfg.unenforced():
        assert item["reason"], "an ignored setting must say WHY it is ignored"


def test_a_default_nobody_chose_is_not_reported_as_a_broken_promise():
    assert PipelineConfig().unenforced() == []


def test_the_readback_states_what_is_not_honoured():
    text = PipelineConfig(mode=MODE_STANDING, schedule="0 6 * * *").describe()
    assert "NOT yet honoured" in text
    assert "schedule" in text
    assert "nothing fires from it yet" in text


def test_every_unenforced_field_has_a_stated_reason():
    """Otherwise a UI can only say "unsupported", which helps nobody."""
    from dataclasses import fields

    unexplained = [
        f.name for f in fields(PipelineConfig)
        if f.name not in ENFORCED and f.name != "note" and f.name not in NOT_YET_REASONS
    ]
    assert not unexplained, (
        f"these settings are neither enforced nor explained: {unexplained}. Add a "
        f"NOT_YET_REASONS entry, or wire them and add them to ENFORCED."
    )


def test_no_field_is_both_enforced_and_excused():
    overlap = sorted(ENFORCED & set(NOT_YET_REASONS))
    assert not overlap, (
        f"{overlap} claim to be enforced AND to have no effect. One of the two is "
        f"wrong, and a UI reading either would mislead."
    )


def test_every_enforced_setting_is_actually_read_by_the_runtime():
    """ENFORCED is a claim about the code, so check the code.

    Greps for a reader rather than trusting the set: the whole point of this
    module is that a setting nobody reads must not be presented as working, and
    the set itself is exactly the kind of hand-maintained list that drifts —
    the node palette drifted the same way one commit ago.
    """
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    sources = "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in root.rglob("*.py")
        if "pipeline_config" not in p.name
    )
    unread = [name for name in sorted(ENFORCED) if f"cfg.{name}" not in sources
              and f'"{name}"' not in sources]
    assert not unread, (
        f"{unread} are listed as ENFORCED but nothing outside pipeline_config reads "
        f"them. Either wire them or move them to NOT_YET_REASONS."
    )
