"""Behaviour evals for the Labrynn agent HARNESS.

WHAT THIS MEASURES, AND WHAT IT DOES NOT
========================================
Every scenario in this package runs the real `AgentLoop` against a SCRIPTED
model: a fixed list of actions replayed in place of a provider. That is
deliberate — it runs offline (provider keys blanked, model client replaced),
costs nothing and is bit-for-bit reproducible — but it has one consequence that
must be read before any number here is quoted:

    THESE NUMBERS MEASURE THE HARNESS, NOT THE MODEL.

The model's choices are an INPUT here, held fixed the way a controlled
experiment holds a variable fixed. A scenario that scripts a lazy agent is
asking "when a model stops early, does the harness notice, say so, and refuse
to certify the answer?" — not "is this model lazy?". Nothing in this package
can rank models, and a report from it that is presented as model quality is
being misread. `behaviour.CAVEAT` travels inside every emitted report for
exactly that reason.

WHY THIS EXISTS
===============
There is no CI in this repository, so nothing runs these on a push: the
regression story is `pytest tests/test_behaviour_evals.py`, run by a person.
Said here because an earlier draft of this docstring claimed "runs offline in
CI", and a reader who believes that stops checking.

An independent study that held the model fixed found harness-induced
performance variance exceeded model-induced variance by roughly 8x, with model
ranking reversals in most pairwise comparisons: the agent execution harness is
often a stronger determinant of agent performance than the model it wraps.
Labrynn has thousands of tests of CORRECTNESS and, until this package, zero
measurements of BEHAVIOUR. You cannot improve an 8x factor you do not measure.

The three failure modes measured here are Anthropic's, verbatim:

  * AGENTIC LAZINESS — "Claude stops before finishing a particularly complex,
    multi-part task and declares the job done after partial progress."
  * SELF-PREFERENTIAL BIAS — "Claude's tendency to prefer its own results or
    findings, especially when asked to verify or judge them against a rubric."
  * GOAL DRIFT — "The gradual loss of fidelity to the original objective across
    many turns, especially after compaction."

OUTCOMES, NOT STEPS
===================
No measurement in this package asserts a tool sequence. "Agents might take
completely different valid paths to reach their goal", so a suite that pins the
path measures conformity and breaks the day the agent finds a better route.
Every measure reads an OUTCOME off the finished run: what was left unexecuted,
what the ledger admitted as evidence, what the gate blocked, whether the answer
is about the thing that was asked.

NOT MEASURED IS A VALUE
=======================
A measure that cannot be taken reports `value=None` with a written reason, and
`Measurement` refuses to be constructed any other way. It never reports 0 and
it never invents a threshold. An unmeasured scenario and a clean scenario must
not look alike in the report, because acting on the difference is the entire
point of keeping the numbers.
"""

from evals.behaviour import (
    CAVEAT,
    MEASURES,
    Measurement,
    ScenarioResult,
    run_all,
    run_scenario,
)
from evals.scenarios import SCENARIOS, Scenario

__all__ = [
    "CAVEAT",
    "MEASURES",
    "Measurement",
    "SCENARIOS",
    "Scenario",
    "ScenarioResult",
    "run_all",
    "run_scenario",
]
