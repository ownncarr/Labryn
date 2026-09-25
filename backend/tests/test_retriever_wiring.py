"""The retriever's two optional model layers must run through LabrynnLLM.

These tests are about REACHABILITY, not about whether reranking is any good:
they assert that the real ``search(rerank=True)`` / ``enrich_keywords()`` paths
actually arrive at ``LabrynnLLM.complete()`` with a schema and a budget, and
that both still finish correctly when that call returns the unavailable result
it returns today (no key configured).
"""
import importlib

import pytest

from app import store
from app.engines.llm import Budget, CompletionResult, PromptPlan
from app.engines.retriever import ResearchMemoryRetriever

R = importlib.import_module("app.engines.retriever")


def _finding(fid, title, description):
    return {
        "id": fid,
        "title": title,
        "description": description,
        "metricImpact": "r=-0.61",
        "confidence": 0.99,
        "columnRef": "tenure_months",
        "factCheck": {
            "status": "VERIFIED_EMPIRICAL_FACT",
            "isTruthCertified": True,
            "evidenceSummary": "parsed from the sandbox result block",
            "evidenceChain": [
                {"source": "stdout", "fact_statement": "x", "raw_snippet": "y", "is_verified": True}
            ],
        },
    }


@pytest.fixture()
def mem(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    return ResearchMemoryRetriever()


@pytest.fixture()
def two_findings(mem):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-2", "Tenure again", "pearson_r on tenure_months too"), "proj-a")
    return mem


def _spy(monkeypatch, data):
    """Replace the layer with a double that records how it was called."""
    calls = []

    class _Spy:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def complete(self, prompt, *, schema=None, budget=None, provider_extra=None):
            calls.append({"init": self.kwargs, "prompt": prompt, "schema": schema, "budget": budget})
            payload = data(len(calls)) if callable(data) else data
            if isinstance(payload, CompletionResult):
                return payload
            return CompletionResult(ok=True, source="model", strategy="native_schema", data=payload)

    monkeypatch.setattr(R, "LabrynnLLM", _Spy)
    return calls


# ---------------------------------------------------------------------------
# The wiring is reached
# ---------------------------------------------------------------------------
def test_search_rerank_reaches_the_llm_layer(two_findings, monkeypatch):
    # ONE-BASED, because that is what the model is SHOWN. The listing is
    # built with `enumerate(hits, start=1)` and the prompt says "Return the
    # entry numbers you were given"; the parser subtracts one to match. This
    # fixture was written against a 0-based listing and was left behind when
    # both halves of the product moved together in `a05066b` -- so it asked
    # for entry 1 meaning the second, and read the first.
    calls = _spy(monkeypatch, {"order": [2, 1]})

    result = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)

    assert len(calls) == 1, "search(rerank=True) never reached LabrynnLLM.complete()"
    call = calls[0]
    assert call["schema"] == R._RERANK_SCHEMA
    assert isinstance(call["prompt"], PromptPlan)
    assert call["prompt"].stable, "instructions must sit in the cacheable prefix"
    assert "tenure_months" in call["prompt"].volatile_text()
    assert isinstance(call["budget"], Budget) and call["budget"].max_calls
    assert "proj-a" in call["init"]["scope"]
    assert call["init"]["temperature"] == 0.0
    # And the answer it gave was actually applied.
    assert result["reranked"] is True
    assert [h["refId"] for h in result["results"]] == ["find-2", "find-1"]


def test_enrich_keywords_reaches_the_llm_layer(mem, monkeypatch):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    calls = _spy(monkeypatch, {"keywords": ["attrition", "customer retention"]})

    out = mem.enrich_keywords("proj-a")

    assert len(calls) == 1, "enrich_keywords() never reached LabrynnLLM.complete()"
    assert calls[0]["schema"] == R._KEYWORDS_SCHEMA
    assert isinstance(calls[0]["prompt"], PromptPlan)
    assert out == {"enriched": 1, "reason": "ok"}

    with store.connect() as conn:
        row = conn.execute("SELECT title, body, keywords FROM mem WHERE ref_id='find-1'").fetchone()
    assert row["title"] == "Tenure predicts churn"   # a model may not edit the record
    assert "pearson_r" in row["body"]
    assert "attrition" in row["keywords"]
    assert [h["refId"] for h in mem.search("attrition", "proj-a")["results"]] == ["find-1"]


# ---------------------------------------------------------------------------
# A reranker may permute. That is all it may do.
# ---------------------------------------------------------------------------
def test_reranker_cannot_inject_an_id_lexical_search_never_returned(two_findings, monkeypatch):
    """Hostile order: out-of-range indices, a ref id, a float, a bool, a dupe."""
    _spy(monkeypatch, {"order": [99, -1, "find-3", 1.0, True, 2, 2, 0]})

    result = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)

    ids = [h["refId"] for h in result["results"]]
    assert ids == ["find-2", "find-1"], ids   # permuted, nothing else
    assert len(ids) == len(set(ids)) == 2     # nothing invented, nothing duplicated
    assert set(ids) <= {"find-1", "find-2"}


def test_reranker_cannot_silently_drop_a_result(two_findings, monkeypatch):
    _spy(monkeypatch, {"order": [2]})  # omits entry 1 entirely

    result = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)

    # Omitted entries are appended in lexical order, never lost.
    assert [h["refId"] for h in result["results"]] == ["find-2", "find-1"]


def test_rerank_keeps_lexical_order_when_the_layer_returns_nothing(two_findings, monkeypatch):
    _spy(monkeypatch, CompletionResult(ok=False, source="unavailable", degraded=True, reason="budget refused: x"))

    plain = two_findings.search("tenure_months", "proj-a", k=5)
    asked = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)

    assert asked["reranked"] is False
    assert "budget refused" in asked["rerankNote"]      # the layer's reason is surfaced
    assert [h["refId"] for h in asked["results"]] == [h["refId"] for h in plain["results"]]


# ---------------------------------------------------------------------------
# No LLM configured — the normal state today — still completes
# ---------------------------------------------------------------------------
def test_no_llm_path_completes_through_the_real_layer(two_findings, no_llm):
    """No spy: the genuine LabrynnLLM runs and honestly reports it has nothing."""
    plain = two_findings.search("tenure_months", "proj-a", k=5)
    asked = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)

    assert asked["status"] == "OK" == plain["status"]
    assert asked["reranked"] is False
    assert "no real model result" in asked["rerankNote"]
    assert [h["refId"] for h in asked["results"]] == [h["refId"] for h in plain["results"]]

    out = two_findings.enrich_keywords("proj-a")
    assert out["enriched"] == 0
    assert "deterministic keywords retained" in out["reason"]
    # Lexical retrieval is untouched by any of it.
    assert two_findings.search("tenure_months", "proj-a")["status"] == "OK"


# ---------------------------------------------------------------------------
# The number the model is SHOWN is the number the parser reads
# ---------------------------------------------------------------------------
def test_the_listing_and_the_parser_agree_on_where_counting_starts(
    two_findings, monkeypatch
):
    """THE INDEX BASE IS WRITTEN IN TWO PLACES and they drifted apart.

    The listing is rendered with `enumerate(hits, start=1)` and the prompt says
    "Return the entry numbers you were given"; the parser then subtracts one.
    Both moved together in `a05066b` and the three fixtures above did not, so
    they asked for entry 1 meaning the second and read the first -- four
    standing reds from one off-by-one in a TEST.

    A test that hardcodes either base can only ever restate one of the two
    copies. This one reads the number out of the prompt the model actually
    receives and feeds THAT number back, so it holds at any base and fails the
    moment the two halves disagree again.
    """
    import re

    calls = _spy(monkeypatch, {"order": []})
    two_findings.search("tenure_months", "proj-a", k=5, rerank=True)
    listing = calls[0]["prompt"].volatile_text()

    numbers = [int(m) for m in re.findall(r"^(\d+):", listing, re.M)]
    assert len(numbers) == 2, f"the listing did not render two entries: {listing!r}"

    # Whatever the first entry is CALLED, asking for it must return it first.
    first_entry_number = numbers[0]
    calls2 = _spy(monkeypatch, {"order": [first_entry_number]})
    result = two_findings.search("tenure_months", "proj-a", k=5, rerank=True)
    listing2 = calls2[0]["prompt"].volatile_text()
    first_title = listing2.splitlines()[
        next(i for i, line in enumerate(listing2.splitlines())
             if line.startswith(f"{first_entry_number}:"))
    ]

    top = result["results"][0]
    assert top["title"] in first_title, (
        f"the model was shown the first entry as {first_entry_number!r} and "
        f"asking for it returned {top['title']!r} instead. The listing and the "
        "parser disagree about where counting starts."
    )
