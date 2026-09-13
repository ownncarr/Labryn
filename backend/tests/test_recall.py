"""Recall fetches what THIS turn needs, and nothing else.

The defect these guard: the store holds 2,081 messages, 240 steps and 32
findings that no run has ever read back, and the first fix anyone reaches for —
"put the project's memory in the prompt" — is worse than the disease. A block of
prior results that has nothing to do with the question spends the context AND
teaches the model that the block is furniture.

So the assertions here are mostly NEGATIVE. Every one of them is built so that a
blanket implementation (search on the raw restatement, keep everything that came
back) passes the positive half and fails the negative half.
"""
import importlib
import json as _json

import pytest

from app import store
from app.engines import recall as R
from app.engines.retriever import ResearchMemoryRetriever

RETRIEVER = importlib.import_module("app.engines.retriever")


# ---------------------------------------------------------------------------
# Fixtures: a real index, real rows, no model anywhere.
# ---------------------------------------------------------------------------
@pytest.fixture()
def mem(temp_workspace, monkeypatch):
    """Isolated database per test (store caches schema creation process-wide)."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    return ResearchMemoryRetriever()


def _finding(fid, title, description, *, column="", verified=True, status="VERIFIED_EMPIRICAL_FACT"):
    return {
        "id": fid,
        "title": title,
        "description": description,
        "metricImpact": "r=-0.61",
        "confidence": 0.91,
        "columnRef": column,
        "factCheck": {
            "status": status,
            "isTruthCertified": verified,
            "evidenceSummary": "parsed from the sandbox result block",
            "evidenceChain": (
                [{"source": "stdout", "fact_statement": "x", "raw_snippet": "y", "is_verified": True}]
                if verified else []
            ),
        },
    }


class _Intent:
    def __init__(self, kind, ask):
        self.kind, self.ask = kind, ask


class _Turn:
    """The fields `recall` reads off a real `understanding.Understanding`.

    A stand-in rather than the real object only so a test needs no model call;
    `test_the_turn_fields_read_are_the_ones_understanding_has` is the join that
    fails if the real dataclass stops carrying any of them.
    """

    def __init__(self, *, topics=(), restatement="", intents=(), durable_facts=(), readable=True):
        self.topics = list(topics)
        self.restatement = restatement
        self.intents = list(intents)
        self.durable_facts = list(durable_facts)
        self.readable = readable


@pytest.fixture()
def churn_project(mem):
    """Two findings that share ordinary words and share no subject.

    THE FIXTURE IS THE TEST. Both findings say "customers" and "month", which is
    what the user's own sentence says, so an OR query over the restatement
    returns BOTH — a blanket recall passes "the churn finding is present" and
    fails "and not the other one". Only `churn`, the turn's topic, separates
    them, and it appears nowhere in the second finding.
    """
    store.upsert_project("proj", name="P")
    mem.index_finding(
        _finding(
            "f-churn",
            "Churn concentrates in the third month",
            "Customers who leave do so in month 3; churn is 4x the base rate there.",
            column="churn",
        ),
        "proj",
    )
    mem.index_finding(
        _finding(
            "f-revenue",
            "Revenue per customer rises each month",
            "Monthly revenue for these customers grows steadily across the observed months.",
            column="monthly_revenue",
        ),
        "proj",
    )
    return mem


# ---------------------------------------------------------------------------
# 1. The sharpest one: relevant, not blanket.
# ---------------------------------------------------------------------------
def test_a_turn_about_churn_recalls_the_churn_finding_and_not_the_other(churn_project):
    turn = _Turn(
        topics=["churn"],
        restatement="Why do customers leave in month 3?",
        intents=[_Intent("analyse", "explain what drives customers to leave each month")],
    )
    got = R.recall("proj", understanding=turn, k=5)

    assert got.status == R.STATUS_OK
    titles = [i.title for i in got.items]
    assert titles == ["Churn concentrates in the third month"]
    # And the other one was actually RETRIEVED and then refused — otherwise this
    # test proves nothing about the bar, only about the index.
    assert got.candidates >= 2
    assert any("Revenue per customer" in d["title"] for d in got.dropped)
    block = got.render()
    assert "Churn concentrates" in block
    assert "Revenue per customer" not in block


def test_a_hit_matched_only_by_a_widening_term_is_dropped(churn_project):
    """The bar is not vacuous: the query really does carry non-subject terms.

    If SUBJECT and WIDENING were the same terms, every hit FTS could return
    would contain a subject term and this assertion would be satisfied by
    construction. `revenue` here is in the query (it is in the intent's ask) and
    is NOT in the subject, so the finding it pulls back must be refused.
    """
    turn = _Turn(
        topics=["churn"],
        intents=[_Intent("analyse", "compare churn against monthly revenue per customer")],
    )
    got = R.recall("proj", understanding=turn, k=5)

    assert "revenue" in got.query.text  # the widening term really was searched for
    assert "revenue" not in " ".join(got.query.subject).lower()
    assert [i.title for i in got.items] == ["Churn concentrates in the third month"]
    assert [d["title"] for d in got.dropped] == ["Revenue per customer rises each month"]
    assert "widening term" in got.dropped[0]["reason"]


def test_a_substring_only_match_does_not_clear_the_bar(mem):
    """Level 5 is coinciding characters, not a shared subject."""
    def fake_search(query, project_id, **kw):
        return {
            "status": "OK",
            "ladderLevel": 5,
            "ladderName": "substring",
            "results": [
                {"kind": "finding", "title": "scar tissue in the carbon series",
                 "snippet": "car", "source": "measured", "status": "VERIFIED_EMPIRICAL_FACT",
                 "confidence": 0.9, "refId": "f-1", "score": 0.4}
            ],
        }

    got = R.recall("proj", understanding=_Turn(topics=["car"]), search=fake_search)
    assert got.status == R.STATUS_NOT_FOUND
    assert got.items == []
    assert "level 5" in got.note
    assert got.dropped and "substring" in got.dropped[0]["reason"]


# ---------------------------------------------------------------------------
# 2. A blocked finding must never read as an established one.
# ---------------------------------------------------------------------------
def test_a_finding_the_gate_blocked_is_marked_and_never_reads_as_established(mem):
    store.upsert_project("proj", name="P")
    mem.index_finding(
        _finding(
            "f-bad",
            "Tenure causes churn",
            "tenure_months drives churn directly",
            verified=False,
            status="POTENTIAL_FALSE_POSITIVE",
        ),
        "proj",
    )
    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)

    assert [i.title for i in got.items] == ["Tenure causes churn"]
    item = got.items[0]
    assert item.established is False
    assert item.verdict == "POTENTIAL_FALSE_POSITIVE"

    block = got.render()
    assert "NOT ESTABLISHED" in block
    assert "BLOCKED" in block
    assert "POTENTIAL_FALSE_POSITIVE" in block
    assert "do not repeat it as a result" in block
    # The title must never appear on a line that does not carry the verdict.
    title_lines = [ln for ln in block.splitlines() if "Tenure causes churn" in ln]
    assert title_lines and all("NOT ESTABLISHED" in ln for ln in title_lines)


def test_a_certified_finding_is_not_labelled_blocked(churn_project):
    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert got.items[0].established is True
    assert "NOT ESTABLISHED" not in got.render()


def test_a_user_message_is_not_given_a_gate_verdict(mem):
    """A message was never gated; inventing "not established" for it would be a
    fabricated verdict — the inverse of the bug the labelling exists to stop."""
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_message("proj", "user", "the churn column is the one that matters")
    mem.sync_project("proj")

    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert [i.kind for i in got.items] == ["message"]
    assert got.items[0].established is False  # source is 'user', not 'measured'
    assert "NOT ESTABLISHED" not in got.render()


def test_an_untested_hypothesis_is_not_given_a_gate_verdict(mem):
    """No gate ran, so no gate BLOCKED it.

    `test_a_user_message_is_not_given_a_gate_verdict` pins the same bug for
    'message' by keeping it out of `_GATED_KINDS`. 'hypothesis' IS gated — a
    refuted one really does carry a verdict — so the split has to be made on the
    row, and `retriever._hypothesis_doc` already makes it: source='measured'
    only for supported/refuted, status=UNTESTED_STATUS otherwise.
    """
    store.upsert_project("proj", name="P")
    mem.index_hypothesis(
        {"id": "h-1", "statement": "Tenure predicts churn",
         "rationale": "tenure correlates with churn", "columnRef": "churn"},
        "proj",
    )
    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)

    assert [i.kind for i in got.items] == ["hypothesis"]
    item = got.items[0]
    assert item.established is False          # nothing measured it...
    assert item.gate_ran is False             # ...and nothing gated it either
    # The HEADER explains what a BLOCKED line would mean, so the assertion is on
    # the rendered ITEM. (A whole-block `"BLOCKED" not in` would fail on the
    # header and pass for the wrong reason.)
    line = item.render()
    assert "BLOCKED" not in line
    assert "NOT ESTABLISHED" not in line
    # And it must not be told to stop pursuing the untested thing.
    assert "do not repeat it as a result" not in line
    assert "NOT YET TESTED" in line
    assert "this turn's work" in line


def test_a_tested_hypothesis_is_not_labelled_untested(mem):
    """The other half, or the branch above would be unconditional for the kind.

    A refuted hypothesis HAS been through the sandbox — `_hypothesis_doc` gives
    supported/refuted `source='measured'` — so it carries its verdict plainly
    and must not be offered back as open work.
    """
    store.upsert_project("proj", name="P")
    mem.index_hypothesis(
        {"id": "h-2", "statement": "Tenure predicts churn", "status": "refuted",
         "rationale": "tested against churn and did not hold", "columnRef": "churn"},
        "proj",
    )
    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    item = got.items[0]
    assert item.gate_ran is True
    assert item.established is True
    line = item.render()
    assert "NOT YET TESTED" not in line
    assert "verdict: refuted" in line


def test_a_gated_item_the_gate_refused_still_reads_as_blocked(mem):
    """And the BLOCKED branch itself stays reachable for a gated kind: a verdict
    exists, it is not the untested sentinel, and nothing measured it."""
    item = _item("hypothesis", established=False, verdict="POTENTIAL_FALSE_POSITIVE")
    assert item.gate_ran is True
    line = item.render()
    assert "BLOCKED" in line and "do not repeat it as a result" in line


def test_the_untested_sentinel_is_the_retrievers_own():
    """Mechanical join, through the DOC rather than through the constant.

    `assert doc["status"] == R.UNTESTED_STATUS` would be vacuous: both sides are
    the same imported name, so renaming it satisfies the assertion and still
    breaks the product. So this builds the document the retriever really writes
    for an untested hypothesis and asks the renderer what it makes of it — which
    fails the moment `_hypothesis_doc` stops using the shared sentinel.
    """
    doc = RETRIEVER._hypothesis_doc({"id": "h", "statement": "s"})
    assert doc["source"] == "llm"  # nothing measured it
    item = _item("hypothesis", established=False, verdict=doc["status"])
    assert item.gate_ran is False, doc["status"]
    assert "BLOCKED" not in item.render()


def test_every_indexed_kind_has_a_label():
    """Mechanical join: a kind the index can produce and the renderer cannot name
    would render as a bare, unattributed sentence."""
    indexed = set(RETRIEVER._DOC_BUILDERS) | {"message"}
    assert indexed <= set(R._KIND_LABEL), indexed - set(R._KIND_LABEL)


def _item(kind, *, established, verdict="", title="T", snippet="s"):
    return R.RecalledItem(
        kind=kind, title=title, snippet=snippet, verdict=verdict,
        established=established, confidence=None, ref_id="r-1", score=0.5,
    )


def test_no_label_claims_measurement_for_an_unmeasured_row():
    """The label must agree with the `source` column, not with the kind.

    `test_every_indexed_kind_has_a_label` above checks only that a key EXISTS,
    so it stayed green while 'step' was labelled "measured output" for the 16 of
    21 live step rows whose `source` is 'llm'. This is the assertion about the
    label TEXT: no kind may assert a measurement on a row that says nothing
    measured it.
    """
    claims_measurement = [k for k, v in R._KIND_LABEL.items() if "measur" in v.lower()]
    assert claims_measurement, "no label claims measurement; this test would be vacuous"
    for kind in claims_measurement:
        item = _item(kind, established=False)
        assert "measur" not in item.label.lower(), (kind, item.label)
        assert "measur" not in item.render().lower(), (kind, item.render())
        # And the measured half still says so, or the fix would just be deletion.
        assert "measur" in _item(kind, established=True).label.lower()


def test_a_step_with_no_output_is_not_recalled_as_a_measurement(mem):
    """End-to-end join to the retriever's own definition of a measured step.

    `_step_doc`: "Real subprocess output is measured; a step with no stdout is
    narration." A plan step handed forward labelled "measured output" is this
    workspace's narration presented as its data.
    """
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_step("run-1", "proj", 0, {
        "id": "s-plan", "type": "plan",
        "title": "Consider testing churn against tenure",
        "description": "we should look at churn next",
    })
    mem.sync_project("proj")

    with store.connect() as conn:
        row = conn.execute(
            "SELECT source FROM mem WHERE project_id='proj' AND kind='step'"
        ).fetchone()
    assert row["source"] == "llm"  # the retriever already said so

    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert [i.kind for i in got.items] == ["step"]
    assert got.items[0].established is False
    block = got.render()
    assert "measured output" not in block
    assert "planned step" in block


def test_a_step_with_real_output_is_still_recalled_as_a_measurement(mem):
    """The other half, or the test above passes by labelling nothing measured."""
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_step("run-1", "proj", 0, {
        "id": "s-run", "type": "run_python", "title": "Test the churn association",
        "description": "measured it", "stdout": "pearson r = -0.2376 for churn",
    })
    mem.sync_project("proj")

    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert got.items[0].established is True
    assert "[measured output]" in got.render()


# ---------------------------------------------------------------------------
# 3. Four outcomes, four different answers.
# ---------------------------------------------------------------------------
def test_not_found_did_not_look_and_unreadable_are_three_different_answers(mem):
    store.upsert_project("proj", name="P")

    searched = R.recall("proj", understanding=_Turn(topics=["churn"]))
    did_not_look = R.recall("proj", understanding=_Turn(topics=[], readable=False))

    def boom(*a, **kw):
        raise RuntimeError("database is locked")

    unreadable = R.recall("proj", understanding=_Turn(topics=["churn"]), search=boom)

    assert searched.status == R.STATUS_NOT_FOUND
    assert did_not_look.status == R.STATUS_NOT_ATTEMPTED
    assert unreadable.status == R.STATUS_UNREADABLE
    assert len({searched.status, did_not_look.status, unreadable.status}) == 3

    texts = [searched.render(), did_not_look.render(), unreadable.render()]
    assert len(set(texts)) == 3
    assert "it was searched" in texts[0]
    # NOT_ATTEMPTED is the one outcome with nothing to tell a prompt: the
    # harness did not look, so there is no claim to make about the workspace and
    # no instruction that follows. It costs zero tokens and the distinction
    # survives where it is actually consumed — `status` and `to_dict()`.
    assert texts[1] == ""
    assert did_not_look.to_dict()["status"] == R.STATUS_NOT_ATTEMPTED
    assert "UNKNOWN, not empty" in texts[2]
    # The unreadable case must not be readable as "nothing was found".
    assert "nothing this workspace has established" not in texts[2]


def test_a_run_without_a_turn_says_the_query_came_from_the_objective(churn_project):
    got = R.recall("proj", objective="find what drives churn", k=5)
    assert got.query.derived_from == "objective"
    assert got.status == R.STATUS_OK
    assert "this run's objective" in got.render()

    turn = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert turn.query.derived_from == "turn"
    assert "the turn's own subject" in turn.render()


# ---------------------------------------------------------------------------
# 4. Budget, and non-vacuity.
# ---------------------------------------------------------------------------
def test_the_block_fits_its_budget_and_names_what_it_dropped(mem):
    store.upsert_project("proj", name="P")
    for i in range(6):
        mem.index_finding(
            _finding(f"f-{i}", f"Churn result {i}", "churn " + ("x" * 400), column="churn"),
            "proj",
        )
    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=6, budget_tokens=260)

    from app.engines.context_engine import estimate_tokens

    block = got.render()
    assert estimate_tokens(block) <= 260
    assert block.count("- [finding]") < len(got.items)  # some really were cut
    assert len(got.items) > 1  # there really was more than one to drop
    assert "omitted for context budget" in block
    assert "budget fact, not a fact about this workspace" in block


def test_an_empty_workspace_recalls_nothing_in_one_short_line(mem):
    """NON-VACUITY. A header over zero items asserts the workspace was searched
    and is empty, which is one of three ways to have no items — and a block that
    pads itself out to look substantial is what makes recall furniture."""
    store.upsert_project("empty", name="E")
    got = R.recall("empty", understanding=_Turn(topics=["churn"]))

    block = got.render()
    assert got.status == R.STATUS_NOT_FOUND
    assert block.count("\n") == 0
    assert R.HEADER not in block
    from app.engines.context_engine import estimate_tokens

    assert estimate_tokens(block) < 60
    assert "churn" in block  # it says what it looked for


def test_the_budget_is_the_shared_derivation_not_a_second_one():
    """Mechanical join to `context.default_budget_tokens()`.

    `default_budget` cannot call it directly (it takes no model object and would
    budget a 200k window as 32k), so the expression is written out once more
    here. This is the test that fails if the two ever stop agreeing.
    """
    from app.engines.context import default_budget_tokens

    assert R.default_budget(None) == max(150, default_budget_tokens() // 20)


# ---------------------------------------------------------------------------
# 5. What goes into the query, and what must never come out of it.
# ---------------------------------------------------------------------------
def test_columns_in_play_are_added_and_unrelated_columns_are_not():
    class _Nature:
        target = "churn"
        order_column = "signup_date"
        grouping = ({"column": "region"},)
        protected = ()
        quarantined_columns = ()

    named = R.named_columns(_Nature())
    assert set(named) == {"churn", "signup_date", "region"}

    # The turn names the region column, so it is in play. It does not name
    # signup_date, which must NOT be injected — that is how a question about
    # pricing comes back carrying last Tuesday's time-series result.
    q = R.build_query(
        _Turn(topics=["churn"], restatement="does churn differ by region?"),
        nature=_Nature(),
    )
    assert "region" in q.subject
    assert "signup_date" not in q.subject

    # A step about to run puts its own columns in play whatever the words were.
    q2 = R.build_query(_Turn(topics=[]), focus=["signup_date"], nature=_Nature())
    assert "signup_date" in q2.subject


def test_the_turn_fields_read_are_the_ones_understanding_actually_has():
    """The stand-in turn above must not drift from the real dataclass."""
    from app.engines.understanding import Understanding

    real = Understanding(restatement="r", user_goal="g", reasoning="w")
    for attribute in ("topics", "restatement", "intents", "durable_facts", "readable"):
        assert hasattr(real, attribute), attribute


def test_recall_never_renders_generated_code(mem):
    """House rule 1, at a new door. `search()` snippets the indexed body, so a
    step indexed WITH its `codeSnippet` makes the memory table an exfiltration
    path for generated source — the router version of this is
    tests/test_no_code_leaves.py."""
    code = (
        "import pandas as pd\n"
        "df = pd.read_csv(DATASET_PATH)\n"
        "corr, p = stats.pointbiserialr(df['churn'], df['tenure_months'])\n"
    )
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_step("run-1", "proj", 0, {
        "id": "s-1",
        "type": "run_python",
        "title": "Test the churn association",
        "description": "measured the association",
        "stdout": "pearson r = -0.2376 for churn",
        "codeSnippet": code,
        "agentAction": {"tool": "run_python", "args": {"code": code}},
    })
    mem.sync_project("proj")

    # The index itself, not just the render: `search()` snippets `body`, so the
    # guarantee has to hold at the row or every future reader re-opens the hole.
    with store.connect() as conn:
        body = conn.execute(
            "SELECT body FROM mem WHERE project_id='proj' AND kind='step'"
        ).fetchone()["body"]
    for fragment in ("import pandas", "pd.read_csv", "pointbiserialr"):
        assert fragment not in body, fragment
    assert "pearson r = -0.2376" in body  # the MEASUREMENT is still indexed

    got = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5)
    assert got.items, "the step should be recallable by its measured output"
    block = got.render()
    for fragment in ("import pandas", "pd.read_csv", "pointbiserialr"):
        assert fragment not in block, fragment


def test_a_subjectless_turn_does_not_search_at_all(mem):
    """An empty query would return the corpus ranked by recency — the dump this
    module replaces. It must be NOT_ATTEMPTED, not an empty result."""
    calls = []

    def spy(*a, **kw):
        calls.append(a)
        return {"status": "NOT_FOUND", "results": [], "ladderLevel": 6, "ladderName": "none"}

    got = R.recall("proj", understanding=_Turn(topics=[], restatement=""), search=spy)
    assert got.status == R.STATUS_NOT_ATTEMPTED
    assert calls == []


# ---------------------------------------------------------------------------
# 6. The fix has to reach databases that already exist.
# ---------------------------------------------------------------------------
def test_a_step_indexed_by_an_older_builder_is_re_indexed(mem):
    """THE HOLE test_recall_never_renders_generated_code could not see.

    That test appends a step into a fresh database and syncs it, so it only ever
    exercises the CURRENT `_step_doc`. `_sync`'s anti-join was "is there a mem
    row for this id" and `_insert` was DO NOTHING, so a row written by the
    builder that DID index `codeSnippet` was never read again — and `rebuild()`
    only re-shadows `mem` into FTS, which re-indexes the same stale body.
    Measured on the live store before this fix: 4 of 17 kind='step' rows had
    generated Python in `mem.body`, and recall rendered it.

    So this fabricates exactly that row — the old document, at the old
    `doc_version` — and asserts the next sync repairs it.
    """
    code = "import pandas as pd\ndf = pd.read_csv(DATASET_PATH)\ny = pd.to_numeric(df[TARGET])\n"
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    payload = {
        "id": "s-old", "type": "run_python", "title": "Test the churn association",
        "description": "measured the association", "stdout": "pearson r = -0.2376 for churn",
        "codeSnippet": code,
    }
    store.append_step("run-1", "proj", 0, payload)
    mem.sync_project("proj")

    # Rewrite the row as the OLD builder wrote it: code in the body, v0.
    with store.connect() as conn:
        conn.execute(
            "UPDATE mem SET body = ?, payload = ?, doc_version = 0 "
            "WHERE project_id='proj' AND kind='step' AND ref_id='s-old'",
            (f"measured the association {code} pearson r = -0.2376 for churn",
             _json.dumps(payload)),
        )
    with store.connect() as conn:
        assert "pd.read_csv" in conn.execute(
            "SELECT body FROM mem WHERE ref_id='s-old'").fetchone()["body"]

    assert mem.sync_project("proj") == 1, "the stale row was not revisited"

    with store.connect() as conn:
        row = conn.execute(
            "SELECT body, payload, doc_version FROM mem WHERE ref_id='s-old'"
        ).fetchone()
    assert row["doc_version"] == RETRIEVER.DOC_VERSION
    for fragment in ("import pandas", "pd.read_csv", "pd.to_numeric"):
        assert fragment not in row["body"], fragment
        # The envelope too: `search()` hands the stored payload to every caller.
        assert fragment not in row["payload"], fragment
    assert "pearson r = -0.2376" in row["body"]  # the measurement survived

    block = R.recall("proj", understanding=_Turn(topics=["churn"]), k=5).render()
    for fragment in ("import pandas", "pd.read_csv", "pd.to_numeric"):
        assert fragment not in block, fragment


def test_a_current_row_is_not_re_indexed_on_every_search(mem):
    """Non-vacuity for the test above: the version check must be a RE-index
    trigger, not a "re-read everything, always" that would make the anti-join
    pointless and the assertion above pass by accident."""
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_step("run-1", "proj", 0, {"id": "s-1", "type": "plan", "title": "t"})
    assert mem.sync_project("proj") == 1
    assert mem.sync_project("proj") == 0


def test_the_stored_payload_carries_no_generated_code(mem):
    """`search()` puts the whole stored payload in every hit, so keeping code out
    of the indexed body only closed half the door."""
    code = "import pandas as pd\ndf = pd.read_csv(DATASET_PATH)\n"
    store.upsert_project("proj", name="P")
    store.create_run("run-1", "proj", "objective")
    store.append_step("run-1", "proj", 0, {
        "id": "s-1", "type": "run_python", "title": "Test churn",
        "stdout": "pearson r = -0.2376 for churn", "codeSnippet": code,
        "agentAction": {"tool": "run_python", "args": {"code": code}},
    })
    mem.sync_project("proj")

    hits = RETRIEVER.retriever.search("churn", "proj", k=5)["results"]
    assert hits, "the step must still be retrievable"
    blob = _json.dumps([h.get("payload") for h in hits])
    for fragment in ("import pandas", "pd.read_csv"):
        assert fragment not in blob, fragment
