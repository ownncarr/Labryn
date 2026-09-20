"""DOES THE ROBUSTNESS VERDICT SURVIVE TO THE ANSWER? — question 4, as a test.

THIS FILE IS RED ON ARRIVAL, DELIBERATELY, and it is the whole point of
Milestone 6. `tests/test_engine_discovery.py` states the convention and the
reason: an audit that is green the day it is written has proven only that it
agrees with whatever is in front of it.

WHAT WAS MEASURED, AND WHY A NEW ENGINE WAS NOT THE FIX
-------------------------------------------------------
A conditioning/reversal pass has run unasked inside `test_hypothesis` for a
long time. It works. Across the four BLADE run artifacts on disk at `e3feaa3`:

    REVERSAL verdicts printed into step observations : 6
    final answers that mention one                   : 0

Six computed, zero delivered. The verdict is rendered by
`AgentLoop._multivariate_detail` into the OBSERVATION for one step, which is
model context and nothing else. It is not recorded in `tests_run` (which keeps
only feature/target/p_value/source), it is not read by `adjudicate` (which
uses the presence of the `reversal` KEY to pick a branch and never looks at
the verdict inside it), and it is not one of the three blocks the harness
appends to `result.answer` at the finish seam. So whether a robustness finding
reaches a reader depends entirely on whether the model chose to copy it out of
a step observation -- which is the charter's reject condition, "depends on one
LLM behaving nicely", sitting inside the check that is supposed to be the
defence against exactly that.

`app/engines/sensitivity.py` now computes six more axes and
`multivariate.analyse` attaches the block unasked, so the COMPUTATION is
reachable. The last inch is not, and these two assertions hold the line on it
until it is.

THE PATCH THIS FILE IS ASKING FOR
---------------------------------
`agent_loop.py` belongs to another builder, so the change is specified here
rather than made. Two edits, both additive:

1. In `AgentLoop._finish_test`, carry the block off the result::

       self.tests_run.append({
           "feature": feature, "target": target, "p_value": p_value,
           "source": "test_hypothesis",
           "robustness": result.get("robustness"),      # <-- add
       })

2. At the finish seam in `_run` -- beside the reproduction report, the
   rate-clash note and the adjudication refusal, which are the three blocks
   the harness already appends after the model's words through the
   ``"\\n\\n---\\n"`` seam::

       from app.engines import sensitivity as _sensitivity
       _blocks = [_sensitivity.report(t.get("robustness"))
                  for t in self.tests_run if t.get("robustness")]
       if any(_blocks):
           result.answer = ((result.answer or "") + "\\n\\n---\\n"
                            + "\\n\\n".join(b for b in _blocks if b))
           answer = result.answer

   It is not a gate: it blocks nothing, certifies nothing and changes no stop
   reason, exactly like `_unreported_output`.

3. Optionally, in `_multivariate_detail`, print the block into the observation
   too, so the model sees what the reader will be shown.
"""
from __future__ import annotations

import inspect

import pytest

from app.engines import agent_loop, multivariate, sensitivity


def test_the_producer_attaches_a_robustness_block_unasked():
    """GREEN. The half of the repair that is inside this builder's files."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(0)
    n = 300
    x = rng.normal(0, 1, n)
    df = pd.DataFrame({"inflow_rate": x, "settling_time": 2 * x + rng.normal(0, 1, n),
                       "basin_depth": rng.normal(0, 1, n)})
    res = multivariate.analyse(df, "inflow_rate", "settling_time", ["basin_depth"])
    assert res["robustness"]["status"] == "ok"
    assert sensitivity.report(res["robustness"]).startswith("ROBUSTNESS")


def test_the_run_records_the_robustness_verdict_it_computed():
    """GREEN since the wiring landed. `tests_run` now carries the block.

    Was RED: `tests_run` is the only run-level record of a test and it dropped
    the one field a robustness layer exists to deliver -- the `computed, then
    discarded` shape this codebase keeps producing.
    """
    src = inspect.getsource(agent_loop.AgentLoop._finish_test)
    assert "robustness" in src


def test_the_harness_appends_the_robustness_block_to_the_answer():
    """GREEN since the wiring landed, AT A DIFFERENT SEAM THAN THIS FILE ASKED.

    Was RED: measured at `e3feaa3`, 6 reversal verdicts in step observations
    across the four BLADE artifacts and 0 in the four answers.

    THE SEAM MOVED, AND THE ASSERTION MOVED WITH IT -- upward, not sideways.
    The docstring above asks for the block "beside the reproduction report,
    the rate-clash note and the adjudication refusal". Those three sit on a
    branch; the block went instead to the seam `agent_loop` itself labels
    "THE ONE PLACE EVERY DOOR ROUTES THROUGH", whose own comment records that
    "the three measured instances of this defect came out of three different
    ones -- so a hook on the abstention branch would have covered one of
    them". A robustness verdict should reach a reader whichever door the run
    leaves by, so pinning the narrower seam would have pinned the weaker
    placement. This asserts the wider one.
    """
    src = inspect.getsource(agent_loop)
    seam = src[src.index("THE ONE PLACE EVERY DOOR ROUTES THROUGH"):]
    seam = seam[:seam.index("result.usage = LEDGER.totals")]

    assert "robustness" in seam, "the all-doors seam does not mention robustness"
    assert "result.answer" in seam, "the block is built but never reaches the answer"


def test_the_block_is_the_conclusion_and_not_the_raw_renderer():
    """The renderer this file's own docstring named does NOT survive our gate.

    `BUILD_CONCLUDE.md` measured `sensitivity.report()` through the same gate
    that judges the model: 6 claims, 2 BLOCKING, because it prints a refit
    COUNT no observation carries. `conclude.from_robustness` quotes the same
    verdict word and moves that figure out of the prose.

    Wiring the renderer would have shipped harness-authored text that our own
    verification panel marks unsupported -- which `walkforward.moat_sentence`
    (13 of 13 figures blocking) and `reproduce.report` already do. That is the
    defect, not the precedent, so this holds the line against "fixing" the
    promotion gap by reintroducing it.
    """
    src = inspect.getsource(agent_loop)
    seam = src[src.index("THE ONE PLACE EVERY DOOR ROUTES THROUGH"):]
    seam = seam[:seam.index("result.usage = LEDGER.totals")]

    # CODE ONLY. The first version of this assertion failed on the COMMENT
    # beside the wiring, which names `sensitivity.report()` in the course of
    # explaining why it is not wired. That is the same shape `BUILD_CONCLUDE`
    # reported from the other side -- the harness's own vocabulary tripping
    # its own judge -- and a test that cannot tell a call from a sentence
    # about a call would have forced the explanation out of the file.
    code = "\n".join(line.split("#", 1)[0] for line in seam.splitlines())

    assert "from_robustness" in code
    assert "sensitivity.report(" not in code, (
        "the raw renderer is wired; it blocks 2 of its 6 claims at the gate"
    )
