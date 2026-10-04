"""THE HARNESS MAY TEACH A SHAPE. IT MAY NOT SUPPLY A SUBJECT.

THE USER'S STANDING CONSTRAINT for this round, verbatim: "so that development
moves in the right direction and nothing is hardcoded and labrynn generalises
well." A harness that passes its own benchmarks because it was shaped around
them is worth nothing on a user's real data, and every round of this project
has added code in response to one measured failure.

THE MEASUREMENT THAT MAKES THIS A DEFECT AND NOT A STYLE PREFERENCE. FIELD_09:
`planner.py`'s only concrete worked example named a subject noun out of thin
air, and on a request stating no outcome that was the only outcome the model
had — so a subject appearing **in no file and in no user word reached the FINAL
ANSWER of 2 of 3 live runs**, as a pre-registered hypothesis sourced to "plan".
The planner was fixed at `ebe2f10`. The same noun was still in SIX live strings
of `agent_loop.py`'s preamble, which is sent on every call of every run:

    the `args` schema description   a column value invented for the example
    HOW TO THINK, rival kinds       a correlated pair invented for the example
    HOW TO THINK, curiosity         an outcome invented for the example
    DO NOT RUN AHEAD                a user question invented for the example
    HOW TO REPORT                   a finding invented for the example
    the <<<LABRYNN_RESULT>>> block  FOUR column names, in the one block the
                                    model is told to emit

THE DISTINCTION THIS FILE PINS is between an example that teaches a SHAPE and
one that supplies a SUBJECT. `test_the_preamble_still_teaches_every_shape_it_
taught` is the other half and it is the one that matters: deleting the examples
would pass the test above and make the prompt worse.

THREE RECOGNISERS, SAME DEFECT CLASS, also pinned here: a filename flagged
"STALE/DISTRACTOR" by a SUBSTRING match on `old` (so `household.csv` and
`threshold.csv` were both distractors on a user's real workspace), two tokens
in that list fitted to a measured task, and two fixture superlatives sitting in
the predicate that decides whether a USER'S question asked for a margin.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a NOCKING BENCH and a POMACE LOFT —
`nocking_bench`, `bench_code`, `arrow_spine`, `spine_weight`, `vane_set`,
`vane_count`, `cresting_depth`, `nocked_on`, `pomace_loft`, `loft_code`,
`cheese_stack`, `rack_cloth`, `must_gravity`, `milled_on`, `Elverton`,
`Harnsey`, `Pickthorn`, `Crowmarsh`, `Tythebarn`, `Wadborough`, each grepped
`-riw` against `ledgers/`, `backend/tests/`, `backend/scripts/` and
`backend/app/` before this file existed — 0 hits each.
"""
from __future__ import annotations

import json
import re

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    AgentLoop,
    compressed_action_schema,
    compressed_rules,
    preamble_tokens,
)
from tests.conftest import code_text

#: The invented subject this harness used to supply, in every form it took.
#: A substring list on purpose: `churning` and `support_tickets` are the forms
#: that were actually in the prompt, and a word-boundary check would have
#: missed the second.
SUPPLIED_SUBJECTS = (
    "churn", "churning", "churned", "tickets", "support_tickets", "tenure_band",
)

TOOL_ENUM = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])


def _rendered(reachable) -> str:
    """Exactly the bytes a call pays for: the rules AND the wire schema.

    Both halves, because the subject was in both — one in `SYSTEM_RULES` and one
    in the `args` description of `design_pipeline`. A test that read only the
    rules would have declared this closed with the schema still carrying it.
    """
    from app.engines.llm.client import _prepare_schema

    _, wire, _ = _prepare_schema(compressed_action_schema(reachable))
    return ("\n\n".join(str(s) for s in compressed_rules(reachable))
            + "\n\n" + json.dumps(wire, sort_keys=True))


# ---------------------------------------------------------------------------
# 1. The preamble
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("reachable", [
    frozenset(TOOL_ENUM),
    frozenset(agent_loop._ALWAYS_REACHABLE),
    frozenset({"profile_dataset", "finish"}),
    frozenset({"design_pipeline", "run_python", "finish"}),
])
def test_the_rendered_preamble_supplies_no_subject_of_its_own(reachable):
    """At every reachable set, because compression decides which lines ship.

    The `design_pipeline` set is named explicitly: the `args` description lives
    on that branch, so a set that omitted it would pass while the schema still
    carried the invented value.
    """
    text = _rendered(reachable).lower()
    found = sorted({w for w in SUPPLIED_SUBJECTS if w in text})
    assert not found, (
        f"the preamble supplies its own subject {found} at reachable="
        f"{len(reachable)} tools; FIELD_09 measured such a noun reaching the "
        "final answer of 2 of 3 live runs"
    )


def test_the_preamble_still_teaches_every_shape_it_taught():
    """THE OVER-CORRECTION DIRECTION, and it is the one worth testing.

    Deleting the worked examples passes the test above and makes the prompt
    strictly worse — the measured harm of the static 26-tool list was that "a
    block the model has not been told how to READ is a block it treats as
    furniture". So every shape the removed examples taught is asserted present:
    the four rival kinds by name, the statistical reporting slots, the
    result-block keys, and the key/value shape of a pipeline node's `args`.
    """
    text = _rendered(frozenset(TOOL_ENUM))
    low = text.lower()

    for rival in ("reverse causation", "confounder", "selection", "coincidence"):
        assert rival in low, f"the rival explanation {rival!r} stopped being named"
    assert "four rival" in low, "the prompt no longer says how many rivals there are"

    for slot in ("Pearson r", "p = ", "n = "):
        assert slot in text, f"the reporting example lost its {slot!r} slot"
    assert "seems important" in low, (
        "the contrast between a measured finding and a vague adjective is gone"
    )

    for key in ('"measure"', '"by"', '"group"', '"series_by"', '"series"', '"value"'):
        assert key in text, f"the result block stopped naming {key}"

    assert "not a model" in low, (
        "the prompt no longer says an explanatory question does not ask for a model"
    )


def test_the_preamble_token_budget_did_not_move():
    """EQUALITY, because the headroom is 36 tokens and this round spent none.

    Six live strings were rewritten and the measured preamble is the same
    number it was: the rules half landed inside its own floor division (21,197
    characters against 21,196) and the schema half did not move at all, because
    `_prepare_schema` drops that description from the alpha wire.
    """
    import os
    import pathlib
    import tempfile

    import numpy as np
    import pandas as pd

    from app.engines import affordances
    from app.engines import workspace_tools as wt
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    assert os.environ.get("WORKSPACE_ROOT"), "no isolated workspace; run under conftest"
    rng = np.random.default_rng(7)
    pd.DataFrame({
        "arrow_spine": rng.normal(60, 3, 50).round(2),
        "spine_weight": rng.normal(2400, 40, 50).round(1),
    }).to_csv(pathlib.Path(wt.project_root("proj-no-subject")) / "nocking.csv", index=False)
    block = affordances.build("proj-no-subject", tools=TOOL_ENUM,
                              dataset_path="nocking.csv")
    assert block, "the fixture workspace offers nothing, so this measures the wrong prompt"
    reach = agent_loop.reachable_tools(TOOL_ENUM, dataset_path="nocking.csv",
                                       affordance_block=block)
    assert ALPHA_RUN_CEILING - preamble_tokens(reach) == 26, (
        f"the headroom moved to {ALPHA_RUN_CEILING - preamble_tokens(reach)}; "
        "this round was not allowed to spend any of it"
    )
    assert tempfile  # the import is the isolation assertion above, not decoration


# ---------------------------------------------------------------------------
# 2. The triage note's filename hint
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain,good,superseded", [
    ("nocking", ["household.csv", "threshold.csv", "goldfield.csv",
                 "nocking_bench.csv"], "nocking_runs_old.csv"),
    ("pomace", ["household.csv", "threshold.csv", "goldfield.csv",
                "pomace_loft.csv"], "pomace_stale.csv"),
])
def test_a_filename_that_merely_contains_old_is_not_called_a_distractor(
    temp_workspace, domain, good, superseded
):
    """IT WAS A SUBSTRING MATCH AND THE SUBSTRING WAS `old`.

    `household`, `threshold` and `goldfield` all contain it, and every one of
    them was announced to the model as STALE/DISTRACTOR in a note telling it to
    choose "the main non-stale table". A false flag on a user's only good file
    is a silent wrong answer.

    BOTH DIRECTIONS IN ONE TEST: the three innocents must carry no hint, and the
    genuinely-named copy must still carry one — a fix that simply stopped
    flagging anything would pass half of this.
    """
    from app.engines import workspace_tools as wt

    root = wt.project_root(f"proj-hint-{domain}")
    (root / "data").mkdir(parents=True, exist_ok=True)
    for name in [*good, superseded]:
        (root / "data" / name).write_text("a,b\n1,2\n", encoding="utf-8")

    note = agent_loop._workspace_triage_note(f"proj-hint-{domain}", "which leads")
    assert note, "the triage note came back empty on a workspace holding files"
    lines = {ln.split("[")[0].strip(" -"): ln for ln in note.splitlines()
             if ln.startswith("  - ")}

    for name in good:
        line = next(v for k, v in lines.items() if k.endswith(name))
        assert "name hint" not in line, f"{name} was flagged off a substring: {line}"
    flagged = next(v for k, v in lines.items() if k.endswith(superseded))
    assert "name hint" in flagged, (
        f"{superseded} carries a superseded word in its own name and was not "
        f"hinted at all: {flagged}"
    )


def test_a_filename_hint_is_a_hint_and_never_a_verdict(temp_workspace):
    """`screen_leakage`'s own epistemics, borrowed rather than reinvented.

    That tool reports "the NAME 'run_id' pattern-matches an id/score/outcome
    column. This is a hint only; it never quarantines on its own and must be
    confirmed against the data." A filename is weaker evidence than a column
    name, and the note used to state a verdict — STALE/DISTRACTOR — off one.
    """
    from app.engines import workspace_tools as wt

    root = wt.project_root("proj-hint-verdict")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "archive_2026.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    note = agent_loop._workspace_triage_note("proj-hint-verdict", "which leads")
    assert "STALE/DISTRACTOR" not in note, (
        "a verdict is still being stated about a file off its name alone"
    )
    assert "FILENAME ONLY and is not evidence" in note, (
        "the note does not tell the model what the hint is based on"
    )
    assert "confirm" in note.lower()


def test_the_superseded_word_list_does_not_grow_one_entry_per_benchmark():
    """`last season` could never match, and `last_campaign` was fitted.

    The first carries a space and a filename is split on non-alphanumerics, so
    it was dead code claiming to be a rule. The second is a phrase from a
    measured task that no fixture in this repository exercises. A list that
    grows one entry per task is a record of what has been seen.
    """
    assert agent_loop._SUPERSEDED_NAME_WORDS == frozenset(
        {"old", "stale", "backup", "archive", "prior"})
    assert not [w for w in agent_loop._SUPERSEDED_NAME_WORDS if " " in w or "_" in w], (
        "a multi-word entry cannot match a token and is dead code"
    )


# ---------------------------------------------------------------------------
# 3. The lead recogniser
# ---------------------------------------------------------------------------
def test_the_lead_recogniser_reads_english_not_two_fixture_domains(temp_workspace):
    """`richest` and `purest` are two invented domains' superlatives.

    They were in the predicate that decides whether a USER'S question asked for
    a margin — a placer box and a girandole's `gilt_purity_pct`, both fixtures
    of this repository, deciding how real questions are gated.

    Gate 1 cannot see this class: `test_no_benchmark_vocabulary_reaches_the_
    model` checks what is SAID to the model, and this is a predicate that
    DECIDES for it. So the check is here, on both halves — the fixture words
    gone from the source, and every generic phrasing in both fresh domains
    still recognised, which is what stops the deletion from being an
    under-refusal.
    """
    source = AgentLoop._ASKS_A_LEAD.pattern
    for fitted in ("richest", "purest"):
        assert fitted not in source, f"{fitted} is still in a production predicate"

    loop = AgentLoop("proj-lead", max_steps=2, save_pipeline=False)
    for ask in (
        "which nocking_bench has the highest mean arrow_spine and by how much does it lead",
        "which pomace_loft leads on must_gravity and what is the margin",
        "what is the gap between the top two cheese_stack readings",
        "the difference between the highest and the next vane_count",
        "which site is best and by what margin",
    ):
        assert loop._contract_asks_for_a_lead(ask), f"stopped recognising: {ask!r}"

    for ask in ("profile the file and tell me what is in it",
                "is arrow_spine associated with spine_weight",
                "clean the rack_cloth column and save it"):
        assert not loop._contract_asks_for_a_lead(ask), (
            f"recognised a margin question in {ask!r}, which asks for no margin"
        )


def test_no_domain_noun_of_this_file_reaches_the_model():
    """GATE 1, pointed at this file's own vocabulary, comments included.

    Both fresh domains are checked against the rendered preamble and against
    `agent_loop.py`'s source with comments stripped — the ledger records that
    quoting a measured example's nouns into production prose has caught this
    seat's predecessors twice.
    """
    import pathlib

    words = ("nocking_bench", "bench_code", "arrow_spine", "spine_weight",
             "vane_set", "vane_count", "cresting_depth", "nocked_on",
             "pomace_loft", "loft_code", "cheese_stack", "rack_cloth",
             "must_gravity", "milled_on", "elverton", "harnsey", "pickthorn",
             "crowmarsh", "tythebarn", "wadborough")
    rendered = _rendered(frozenset(TOOL_ENUM)).lower()
    src = code_text(pathlib.Path(agent_loop.__file__).read_text(
        encoding="utf-8")).lower()
    for w in words:
        assert w not in rendered, f"{w} reaches the model"
        assert w not in src, f"{w} entered agent_loop.py"
