"""The gate polices claims that CAN be checked, not turns with the right label.

Two failures, opposite directions.

The gate used to run on every reply, so "list me 10 ideas" came back as "Here
are [UNSUPPORTED: 10] concrete projects" and a question about building something
Bloomberg-like was withheld as an unsupported claim. Neither sentence was about
the user's dataset. A gate that defaces ordinary conversation trains the user to
ignore it, and then it protects nothing on the one reply where it matters.

The fix for that was `GATED_RESPONSE_KINDS = {"inspect", "analyse"}` — and it
made the gate structurally unreachable. `analyse` always set a plan or an offer,
both of which disabled the gate, and `inspect` needed an attached dataset. Across
thirty live turns it evaluated zero replies, including one that asserted a
checkable fact about the workspace.

Turn labels were never the right question. The question is whether this project
holds evidence the sentence could be checked against.
"""
import inspect

from app.api import projects
from app.api.projects import _has_measured_evidence


def test_the_kind_taxonomy_is_gone():
    """A frozenset of two labels is what made the gate unreachable."""
    assert not hasattr(projects, "GATED_RESPONSE_KINDS")
    src = inspect.getsource(projects.chat)
    assert "GATED_RESPONSE_KINDS" not in src


def test_a_profiled_dataset_makes_a_reply_checkable(monkeypatch):
    assert _has_measured_evidence("proj-x", {"fileName": "churn.csv"}) is True


def test_a_measured_step_makes_a_reply_checkable(monkeypatch):
    """No dataset, but a step recorded real output with real provenance."""
    monkeypatch.setattr(
        projects.store, "project_steps",
        lambda pid: [{"stdout": "pearson r = 0.24", "groundingKind": "sandbox_stdout"}],
    )
    assert _has_measured_evidence("proj-x", {}) is True


def test_an_empty_project_is_not_gated(monkeypatch):
    """With nothing measured, every number reads as ungrounded and the gate
    can only deface conversation. That is how it got switched off."""
    monkeypatch.setattr(projects.store, "project_steps", lambda pid: [])
    assert _has_measured_evidence("proj-x", {}) is False


def test_a_step_without_provenance_does_not_count(monkeypatch):
    """Deny by default: output whose evidence kind nobody recorded grounds nothing."""
    monkeypatch.setattr(
        projects.store, "project_steps",
        lambda pid: [{"stdout": "r = 0.9412", "groundingKind": None}],
    )
    assert _has_measured_evidence("proj-x", {}) is False


def test_the_gate_is_not_disabled_by_a_plan_or_an_offer():
    """`the_plan is None and offered is None` is what made `analyse` unreachable."""
    src = inspect.getsource(projects.chat)
    assert "the_plan is None" not in src
    assert "offered is None" not in src
