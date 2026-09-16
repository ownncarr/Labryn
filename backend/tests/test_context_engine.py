"""Context engine tests.

The engine's whole job is to decide what to cut and then say so. So the tests
are mostly about the things that must remain true when it cuts:

* the budget is actually enforced (estimated tokens <= available),
* every cut is reported, and a truncated observation carries an inline marker,
* the objective and the instruction survive any budget,
* findings are reproduced verbatim and the digest invents no number,
* all of it works with no LLM configured at all.
"""
import json
import re

import pytest

from app.engines.context_engine import (
    AssembledContext,
    ContextBudget,
    ContextEngine,
    DEFAULT_WINDOW_TOKENS,
    DIGEST_HEADER,
    compact_history,
    detect_token_counter,
    detect_window,
    estimate_tokens,
    render_run_digest,
)
from app.engines.llm_factory import MockLabrynnChatModel

NUMBER = re.compile(r"\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


# ----------------------------------------------------------------------
# fixtures / builders
# ----------------------------------------------------------------------
def make_findings(n: int) -> list[dict]:
    return [
        {
            "id": f"find-{i}",
            "title": f"Supported: 'col{i}' vs 'target' (r = 0.5{i})",
            "description": f"Test: pearson. r = 0.5{i}, p = 1.2e-0{i % 9}, n = 400. Measured in the sandbox.",
            "metricImpact": f"positive correlation, r = 0.5{i}",
            "confidence": 0.9,
            "columnRef": f"col{i}",
        }
        for i in range(n)
    ]


def make_hypotheses(n: int) -> list[dict]:
    return [
        {
            "id": f"hypo-{i}",
            "statement": f"col{i} is associated with target",
            "rationale": "ranked by measured association",
            "status": "supported" if i % 2 else "refuted",
            "evidence": {"summary": f"pearson: r=0.5{i}"},
        }
        for i in range(n)
    ]


DATASET = {
    "fileName": "sales.csv",
    "filePath": "/workspace/p1/sales.csv",
    "rowCount": 120_000,
    "columnCount": 40,
    "targetCandidate": "revenue",
    "columns": [{"name": f"col{i}", "type": "float64"} for i in range(40)],
    # A payload that must never reach the prompt.
    "previewRows": [{"col0": "SENTINEL_PREVIEW_VALUE"}],
}


class FakeLLM:
    """Stands in for a configured provider. Not a mock model: it has no
    '_llm_type' containing 'mock', so the engine is allowed to use it."""

    model_name = "fake-provider/test-model"

    def __init__(self, reply="Session intent: quantify revenue drivers. Next: stratify by region."):
        self.reply = reply
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        return type("Resp", (), {"content": self.reply})()


class BrokenLLM(FakeLLM):
    def invoke(self, prompt):
        raise RuntimeError("provider down")


# ----------------------------------------------------------------------
# no-LLM path
# ----------------------------------------------------------------------
def test_assembles_useful_context_with_no_llm_configured():
    out = ContextEngine.assemble_prompt_context(
        objective="Explain revenue variance",
        constraints={"maxRamMb": 512, "maxTimeMin": 5},
        dataset_profile=DATASET,
        active_hypothesis={"id": "hypo-3", "statement": "col3 drives revenue", "rationale": "top ranked"},
        findings=make_findings(3),
        hypotheses=make_hypotheses(4),
        recent_observation="Exit Code: SUCCESS\nOutput:\nshape: (120000, 40)",
        instruction="Choose the next hypothesis to test.",
    )
    assert isinstance(out, AssembledContext)
    assert out.estimated_tokens > 0
    assert "Explain revenue variance" in out.text
    assert "find-2" in out.text
    assert "col3 drives revenue" in out.text
    # No model was involved anywhere, so nothing may claim one was.
    assert "MODEL-GENERATED" not in out.text
    assert "MOCK" not in out.text
    assert str(out) == out.text  # usable directly as a prompt string
    names = [s.name for s in out.sections]
    assert names[0] == "objective" and names[-1] == "instruction"


def test_budget_defaults_are_conservative_without_a_model():
    window, source = detect_window(None)
    assert window == DEFAULT_WINDOW_TOKENS
    assert "unknown" in source
    assert detect_token_counter(None) is None


# ----------------------------------------------------------------------
# budget enforcement — the §3.8 check
# ----------------------------------------------------------------------
def test_five_mb_observation_and_200_findings_stay_inside_budget():
    stdout = "\n".join(f"row {i}: " + "x" * 60 for i in range(80_000))  # ~5 MB
    stdout += '\n<<<LABRYNN_RESULT>>>{"status": "ok", "test": "pearson", "r": 0.512, "p_value": 1e-09, "n": 400}<<<END>>>'
    assert len(stdout) > 5_000_000

    budget = ContextBudget(window=8_000)
    out = ContextEngine.assemble_prompt_context(
        objective="Explain revenue variance",
        constraints={},
        dataset_profile=DATASET,
        active_hypothesis={"id": "hypo-3", "statement": "col3 drives revenue", "rationale": "x"},
        findings=make_findings(200),
        hypotheses=make_hypotheses(60),
        recent_observation=stdout,
        instruction="Pick the next action.",
        observation_path="/workspace/p1/runs/r1/stdout.txt",
        budget=budget,
    )
    assert out.estimated_tokens <= budget.available
    assert out.over_budget is False
    # Truncation is stated inline, not implied by absence.
    assert "[truncated:" in out.text
    assert "/workspace/p1/runs/r1/stdout.txt" in out.text
    # And reported structurally.
    assert out.dropped
    reasons = {d.reason for d in out.dropped}
    assert "capped" in reasons  # 194 findings + 79,980 stdout lines left out
    assert any("older findings omitted" in d.detail for d in out.dropped)
    assert any("truncated" in d.detail for d in out.dropped)
    payload = out.to_dict()
    assert payload["dropped"] and payload["budget"]["available"] == budget.available


def test_every_cut_is_reported_with_a_pointer():
    out = ContextEngine.assemble_prompt_context(
        objective="o",
        constraints={},
        dataset_profile=DATASET,
        active_hypothesis=None,
        findings=make_findings(50),
        hypotheses=make_hypotheses(30),
        recent_observation="line\n" * 5_000,
        budget=ContextBudget(window=1_500),
    )
    assert out.dropped
    for item in out.dropped:
        assert item.reason in {"capped", "trimmed", "dropped", "over_budget"}
        assert item.tokens_removed >= 0
        assert item.detail  # a caller must be told where the cut content lives


def test_objective_and_instruction_are_never_dropped():
    """A budget too small for the mandatory sections reports the overrun rather
    than quietly shipping a context that lost the goal."""
    out = ContextEngine.assemble_prompt_context(
        objective="KEEP_THE_GOAL " * 300,
        constraints={},
        dataset_profile=DATASET,
        active_hypothesis=None,
        findings=make_findings(20),
        hypotheses=make_hypotheses(10),
        recent_observation="noise\n" * 500,
        instruction="KEEP_THE_INSTRUCTION",
        budget=ContextBudget(window=400, output_reserve=0),
    )
    assert "KEEP_THE_GOAL" in out.text
    assert "KEEP_THE_INSTRUCTION" in out.text
    assert out.over_budget is True
    assert any(d.reason == "over_budget" for d in out.dropped)


def test_ordering_is_critical_first_and_last():
    out = ContextEngine.assemble_prompt_context(
        objective="o",
        constraints={},
        dataset_profile=DATASET,
        active_hypothesis={"id": "h1", "statement": "s", "rationale": "r"},
        findings=make_findings(2),
        hypotheses=make_hypotheses(2),
        recent_observation="obs line",
        instruction="do the thing",
    )
    t = out.text
    assert t.index("=== OBJECTIVE") < t.index("=== VERIFIED FINDINGS")
    assert t.index("=== VERIFIED FINDINGS") < t.index("=== CURRENT HYPOTHESIS")
    assert t.index("=== CURRENT HYPOTHESIS") < t.index("=== LATEST OBSERVATION")
    assert t.index("=== LATEST OBSERVATION") < t.index("=== INSTRUCTION")


def test_identifiers_not_payloads():
    findings = make_findings(2)
    out = ContextEngine.assemble_prompt_context(
        objective="o",
        constraints={},
        dataset_profile=DATASET,
        active_hypothesis=None,
        findings=findings,
        hypotheses=[],
    )
    assert "SENTINEL_PREVIEW_VALUE" not in out.text  # dataset rows never inlined
    assert "find-1" in out.text  # referenced by id
    assert findings[1]["description"] not in out.text  # full text stays in the store


# ----------------------------------------------------------------------
# observation handling
# ----------------------------------------------------------------------
def test_result_block_survives_truncation():
    """The parsed result block is the compact form of the whole run. Losing it
    to a head/tail slice is what turns real findings into 'inconclusive'."""
    noise = "\n".join(f"noise {i}" for i in range(2_000))
    stdout = (
        noise
        + '\n<<<LABRYNN_RESULT>>>{"status": "ok", "test": "pearson", "r": 0.777}<<<END>>>\n'
        + noise
    )
    rendered = ContextEngine.render_observation(stdout, "/tmp/out.txt", head_lines=3, tail_lines=2)
    assert "0.777" in rendered
    assert "[truncated:" in rendered and "/tmp/out.txt" in rendered
    assert len(rendered) < len(stdout) / 100


def test_single_giant_line_is_clipped_by_characters():
    rendered = ContextEngine.render_observation("A" * 500_000)
    assert len(rendered) < 2_000
    assert "chars]" in rendered


def test_missing_artifact_path_is_stated_not_faked():
    rendered = ContextEngine.render_observation("l\n" * 100, artifact_path=None, head_lines=2, tail_lines=1)
    assert "NOT persisted" in rendered


# ----------------------------------------------------------------------
# compaction
# ----------------------------------------------------------------------
def test_compaction_preserves_findings_verbatim():
    findings = make_findings(2)
    history = [{"role": "user" if i % 2 else "assistant", "content": f"turn {i}. more text here."} for i in range(20)]
    history += [{**f, "role": "finding"} for f in findings]

    text = compact_history(history, keep_recent=3)
    assert "compacted" in text
    for f in findings:
        assert f["description"] in text  # verbatim, not paraphrased
        assert f["metricImpact"] in text
    assert "turn 19" in text  # recent turns kept verbatim
    assert len(text) < sum(len(h.get("content", "")) for h in history) + 4_000


def test_compaction_needs_no_llm_and_says_so():
    history = [{"role": "user", "content": f"turn {i}"} for i in range(10)]
    text = compact_history(history, keep_recent=2, llm=None)
    assert "no model summarization" in text
    assert "MODEL-GENERATED" not in text


def test_mock_llm_is_never_presented_as_a_narrative():
    """The mock emits self-identifying placeholders; labelling those as model
    output would be exactly the fabrication this harness forbids."""
    history = [{"role": "user", "content": f"turn {i}"} for i in range(10)]
    with_mock = compact_history(history, keep_recent=2, llm=MockLabrynnChatModel())
    assert with_mock == compact_history(history, keep_recent=2, llm=None)
    assert "MODEL-GENERATED" not in with_mock


def test_real_llm_appends_a_labelled_narrative_without_replacing_rows():
    llm = FakeLLM()
    findings = make_findings(2)
    deterministic = render_run_digest(findings, make_hypotheses(2))
    improved = render_run_digest(findings, make_hypotheses(2), llm=llm)

    assert llm.calls == 1
    assert deterministic in improved  # additive, never a replacement
    assert "MODEL-GENERATED NARRATIVE (fake-provider/test-model)" in improved
    assert "interpretation only" in improved


def test_llm_failure_falls_back_to_the_deterministic_digest():
    findings = make_findings(2)
    hypos = make_hypotheses(2)
    assert render_run_digest(findings, hypos, llm=BrokenLLM()) == render_run_digest(findings, hypos)


# ----------------------------------------------------------------------
# anti-fabrication
# ----------------------------------------------------------------------
def test_digest_contains_no_number_absent_from_the_store_rows():
    findings = make_findings(4)
    hypotheses = make_hypotheses(3)
    steps = [{"id": "step-1", "type": "OBSERVATION", "title": "Sandbox execution"}]
    digest = render_run_digest(findings, hypotheses, steps)

    assert digest.startswith(DIGEST_HEADER)
    source = json.dumps(findings) + json.dumps(hypotheses) + json.dumps(steps)
    allowed = set(NUMBER.findall(source))
    # Collection sizes are stated in the headers and are derived, not measured.
    allowed |= {str(len(findings)), str(len(hypotheses)), str(len(steps))}
    unexplained = [n for n in NUMBER.findall(digest) if n not in allowed]
    assert unexplained == [], f"digest invented numbers: {unexplained}"


def test_confidence_is_not_reformatted():
    """'{:.2f}' on 0.9 prints 0.90 — a number the store never held."""
    finding = {"id": "find-x", "title": "t", "description": "d", "metricImpact": "i", "confidence": 0.9}
    digest = render_run_digest([finding], [])
    assert "0.9" in digest and "0.90" not in digest


# ----------------------------------------------------------------------
# capability detection
# ----------------------------------------------------------------------
def test_window_comes_from_the_model_object_not_its_name():
    class BigModel:
        max_input_tokens = 200_000
        model_name = "claude-something-1m"

    class NamedOnly:
        model_name = "claude-something-1m"  # a name promising a big window

    assert ContextBudget.detect(llm=BigModel()).window == 200_000
    assert ContextBudget.detect(llm=NamedOnly()).window == DEFAULT_WINDOW_TOKENS


def test_provider_token_counter_is_used_when_it_works():
    class Counting:
        def get_num_tokens(self, text):
            return len(text.split())

    counter = detect_token_counter(Counting())
    assert counter is not None
    assert estimate_tokens("a b c d e", counter) == 5


def test_broken_provider_counter_falls_back_instead_of_raising():
    class Broken:
        def get_num_tokens(self, text):
            raise RuntimeError("tokenizer missing")

    assert detect_token_counter(Broken()) is None
    assert estimate_tokens("hello world", lambda s: 1 / 0) == estimate_tokens("hello world")


def test_budget_arithmetic():
    b = ContextBudget(window=10_000, output_reserve=2_000, tool_schema_reserve=1_000, utilization=0.5)
    assert b.available == 3_500
    assert ContextBudget(window=100, output_reserve=500).available == 0


@pytest.mark.parametrize("text", ["", None])
def test_empty_inputs_render_nothing(text):
    assert ContextEngine.render_observation(text) == ""
    assert compact_history(None) == ""


# ---------------------------------------------------------------------------
# Ordering the rows in time: parsed, never matched on a name
# ---------------------------------------------------------------------------
def _prof(*cols, rows=400):
    return {"fileName": "f.csv", "rowCount": rows, "columnCount": len(cols),
            "columns": list(cols)}


def _c(name, dtype="object", values=(), distinct=None):
    return {"name": name, "type": dtype, "sampleValues": list(values),
            "distinctCount": distinct}


def test_a_time_column_is_found_by_parsing_not_by_its_name():
    """The gate was a 19-word English name list. `when_it_happened`, holding
    twelve ordered months, was refused — and the refusal then asserted that
    every column was "a single static snapshot per row", which nothing checked.
    """
    from app.engines.context_engine import order_columns

    found = order_columns(_prof(
        _c("when_it_happened", values=["Jan 2024", "Feb 2024", "Dec 2024"], distinct=12),
        _c("churned", "int64", values=["0", "1"], distinct=2),
    ))
    assert [o.name for o in found] == ["when_it_happened"]
    assert found[0].basis == "parsed from the values"


def test_a_cross_sectional_file_has_no_order_column():
    from app.engines.context_engine import order_columns

    assert order_columns(_prof(
        _c("cust", values=["C1", "C2"], distinct=400),
        _c("spend", "float64", values=["12.5", "9.0"]),
        _c("tier", values=["starter", "pro"], distinct=3),
    )) == []


def test_an_id_that_happens_to_parse_as_a_year_is_not_a_clock():
    """`1001`, `1002` parse as dates. A year repeats across rows; an id does not."""
    from app.engines.context_engine import order_columns

    assert order_columns(_prof(_c("order_id", "int64", ["1001", "1002"], 400))) == []
    assert [o.name for o in order_columns(
        _prof(_c("fy", "int64", ["2019", "2020"], 6)))] == ["fy"]


def test_the_dataset_block_states_what_was_checked_either_way():
    """`render_dataset` passed names and dtypes only, so the composer had no way
    to notice a claim about the contents was wrong."""
    from app.engines.context_engine import render_dataset

    with_time = render_dataset(_prof(_c("obs_date", values=["2024-03-15"], distinct=90)))
    assert "Time/order columns: obs_date" in with_time
    without = render_dataset(_prof(_c("tier", values=["starter"], distinct=3)))
    assert "Time/order columns: none" in without
    assert "what was checked" in without


def test_the_unanswerable_brief_reports_a_check_not_a_claim_about_the_rows():
    from app.engines.context_engine import no_time_dimension_brief

    brief = no_time_dimension_brief(_prof(_c("tier", values=["starter"], distinct=3)))
    assert "single" not in brief and "snapshot" not in brief
    assert "checked" in brief


# ---------------------------------------------------------------------------
# Two order detectors, one prompt. `order_columns` parses sampled values;
# `data_engine.order_column` (through `dataset_nature`) runs the OWNERSHIP test
# on the frame. They answer different questions and may differ; what the block
# must never do is name a column as this dataset's axis as though the second
# question had been asked and answered.
# ---------------------------------------------------------------------------
def _dyad_frame(players=120, referees=8, seed=4):
    """The BLADE `soccer` shape at 1/150 scale: one row per (player, referee),
    and the only date is the player's birthday -- constant within a player,
    fewer distinct dates than players, and the rows are not in its order."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(seed)
    born = pd.to_datetime("1980-01-01") + pd.to_timedelta(
        rng.integers(0, 6000, players), unit="D")
    rows = [(p, r) for p in range(players) for r in range(referees)]
    return pd.DataFrame({
        "playerShort": [f"p{p:04d}" for p, _ in rows],
        "birthday": [str(born[p].date()) for p, _ in rows],
        "refNum": [f"r{r:03d}" for _, r in rows],
        "avgSkin": [round(float(rng.random()), 2) for _ in rows],
        "redCards": [int(rng.poisson(0.1)) for _ in rows],
    })


def test_a_parsed_order_column_never_claims_to_be_the_clock(tmp_path):
    """MEASURED, BLADE `soccer`. The profiler types `birthday` as a datetime, so
    `order_columns` names it; `data_engine.order_column` refuses it as an
    ATTRIBUTE of `playerShort` and `dataset_nature` reports CROSS_SECTIONAL.

    `render_dataset` reconciles the two in a NOTE -- but only when a caller
    hands it a nature, and NEITHER production caller does (`api/projects.py`
    chat and `build_context` both call `render_dataset(profile)`). So the block
    named `birthday` as this dataset's time axis, unqualified, in the same
    prompt the agent loop had already been told CROSS_SECTIONAL by `load_data`.

    The line must state what it measured. Not a second ownership test here --
    that is the drift this whole pair of detectors exists to avoid.
    """
    from app.engines import dataset_nature as dn
    from app.engines.context_engine import order_columns, render_dataset
    from app.engines.data_engine import DataEngine, order_column

    path = tmp_path / "dyads.csv"
    frame = _dyad_frame()
    frame.to_csv(path, index=False)
    profile = DataEngine.profile_file(path).model_dump()

    # The disagreement is real, and it is the two detectors being asked two
    # different questions -- not one of them being wrong.
    assert [o.name for o in order_columns(profile)] == ["birthday"]
    assert order_column(frame) is None
    assert dn.describe(path).ordering == dn.CROSS_SECTIONAL

    block = render_dataset(profile)  # exactly how both production callers call it
    assert "birthday" in block
    assert "PARSED from sampled values" in block
    assert "data_engine.order_column" in block


def _daily_file(tmp_path, n=400):
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(1)
    path = tmp_path / "prices.csv"
    pd.DataFrame({
        "date": pd.date_range("2021-01-03", periods=n, freq="D").astype(str),
        "close": 100 + np.cumsum(rng.normal(size=n)),
        "volume": rng.integers(1_000, 9_000, n),
    }).to_csv(path, index=False)
    return path


def test_a_genuine_time_series_still_reports_its_axis_through_both_detectors(tmp_path):
    """PAIRED CONTROL. A checker that stops correct work gets switched off: the
    qualifier above must not cost a real series its axis in either detector, and
    when they agree the block must carry no disagreement note."""
    from app.engines import dataset_nature as dn
    from app.engines.context_engine import order_columns, render_dataset
    from app.engines.data_engine import DataEngine

    path = _daily_file(tmp_path)
    profile = DataEngine.profile_file(path).model_dump()
    nature = dn.describe(path)

    assert [o.name for o in order_columns(profile)] == ["date"]
    assert nature.ordering == dn.TEMPORAL and nature.order_column == "date"

    block = render_dataset(profile, nature=nature)
    assert "Time/order columns: date" in block
    assert "these two disagree" not in block
