"""Tests for the SQLite-backed research memory retriever.

Every test here runs with NO LLM configured — that is the point. The retriever
must be fully useful offline, so the entire suite exercises the default path and
only two tests touch the optional model-assisted layers (to prove they no-op
honestly rather than fabricating).
"""
import importlib
import time

import pytest

from app import store
from app.engines.retriever import ResearchMemoryRetriever

# app.engines.__init__ rebinds the name `retriever` to the singleton instance,
# so the submodule has to be fetched by name to reach the module-level helpers.
R = importlib.import_module("app.engines.retriever")


def _finding(fid, title, description, column="tenure_months", confidence=0.99, verified=True):
    return {
        "id": fid,
        "title": title,
        "description": description,
        "metricImpact": "r=-0.61",
        "confidence": confidence,
        "columnRef": column,
        "factCheck": {
            "status": "VERIFIED_EMPIRICAL_FACT",
            "isTruthCertified": verified,
            "evidenceSummary": "parsed from the sandbox result block",
            # is_verified mirrors the real EvidenceTrace schema. A chain that
            # records only FAILED traces is evidence against a finding, so the
            # retriever requires at least one verified trace to award 'measured'.
            "evidenceChain": (
                [{"source": "stdout", "fact_statement": "x", "raw_snippet": "y", "is_verified": True}]
                if verified else []
            ),
        },
    }


def _hypothesis(hid, statement, status="untested", confidence=0.4):
    return {
        "id": hid,
        "statement": statement,
        "rationale": "ranked by measured association strength",
        "status": status,
        "confidence": confidence,
        "columnRef": "monthly_charges",
    }


@pytest.fixture()
def mem(temp_workspace, monkeypatch):
    """Isolated database per test.

    store caches schema creation in a process-wide flag; with WORKSPACE_ROOT
    repointed at a temp dir that flag would skip creating the schema on the new
    file, so it is reset here.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    return ResearchMemoryRetriever()


# ---------------------------------------------------------------------------
# The core guarantee: real retrieval with no model configured
# ---------------------------------------------------------------------------
def test_no_llm_path_indexes_and_retrieves(mem, no_llm):
    """With zero providers configured the retriever still does real work."""
    mem.index_finding(
        _finding("find-1", "Tenure predicts churn", "pearson_r = -0.61 between tenure_months and churn_flag"),
        "proj-a",
    )
    result = mem.search("tenure_months", "proj-a")

    assert result["status"] == "OK"
    assert [h["refId"] for h in result["results"]] == ["find-1"]
    assert result["engine"] in ("fts5", "bm25py")
    assert result["reranked"] is False  # nothing model-assisted ran
    # The snippet is a real span of the stored text, not a paraphrase.
    assert "tenure_months" in result["results"][0]["snippet"].replace("[", "").replace("]", "")


def test_survives_a_restart(mem):
    """The old retriever lost everything on restart; this one reads SQLite."""
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r = -0.61 on tenure_months"), "proj-a")

    reborn = ResearchMemoryRetriever()  # fresh object == fresh process, no state
    result = reborn.search("tenure_months", "proj-a")

    assert [h["refId"] for h in result["results"]] == ["find-1"]
    assert store.db_path().exists()


def test_project_scoping_has_no_leakage(mem):
    mem.index_finding(_finding("find-a", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-b", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-b")

    a = mem.search("tenure_months", "proj-a")
    b = mem.search("tenure_months", "proj-b")

    assert [h["refId"] for h in a["results"]] == ["find-a"]
    assert [h["refId"] for h in b["results"]] == ["find-b"]
    # An unscoped query must not fall back to "search everything".
    assert mem.search("tenure_months", "")["status"] == "NOT_FOUND"
    assert mem.search_similar_findings("tenure_months") == []


def test_not_found_is_explicit_not_a_nearest_neighbour(mem):
    """The anti-fabrication guarantee: no match means no rows, not a bad guess."""
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")

    result = mem.search("quantum_chromodynamics_zzz", "proj-a")

    assert result["status"] == "NOT_FOUND"
    assert result["results"] == []
    assert result["ladderLevel"] == 6  # the ladder is exhausted, and says so
    assert [t["hits"] for t in result["ladderTrace"]] == [0] * len(result["ladderTrace"])


# ---------------------------------------------------------------------------
# Query ladder
# ---------------------------------------------------------------------------
def test_ladder_reports_which_level_fired(mem):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r = -0.61 on tenure_months"), "proj-a")

    exact = mem.search("tenure_months", "proj-a")
    assert exact["ladderLevel"] == 1  # identifier-shaped -> phrase match
    assert exact["ladderName"] == "phrase"

    # "enure" is inside no token boundary, so only the trigram channel can find it.
    substring = mem.search("enure", "proj-a")
    assert substring["status"] == "OK"
    assert substring["ladderLevel"] == 5
    assert substring["channelsUsed"] == ["trigram"]


def test_identifier_tokens_are_not_shredded(mem):
    """Default unicode61 would split these into useless common tokens."""
    mem.index_finding(
        _finding("find-1", "Sandbox failure", "raised ERR_SSL_VERSION_MISMATCH inside torch.nn.functional"),
        "proj-a",
        )
    mem.index_finding(_finding("find-2", "Unrelated", "nothing about errors here", column="region"), "proj-a")

    result = mem.search("torch.nn.functional", "proj-a")
    assert [h["refId"] for h in result["results"]] == ["find-1"]
    assert mem.search("ERR_SSL_VERSION_MISMATCH", "proj-a")["results"][0]["refId"] == "find-1"


def test_a_narrow_level_never_loses_to_a_wider_one(mem):
    """Escalation may only add results; a 1-hit substring pass must not replace
    a 2-hit OR pass."""
    mem.index_finding(_finding("find-1", "Tenure and churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_hypothesis(_hypothesis("hypo-1", "monthly_charges drives churn"), "proj-a")

    result = mem.search("tenure_months churn", "proj-a")
    assert {h["refId"] for h in result["results"]} == {"find-1", "hypo-1"}
    assert result["ladderName"] == "or"


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------
def test_score_is_the_documented_product_of_its_signals(mem):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    hit = mem.search("tenure_months", "proj-a")["results"][0]
    s = hit["signals"]
    assert hit["score"] == pytest.approx(s["lexical"] * s["trust"] * s["recency"], abs=1e-5)
    assert s["lexical"] == pytest.approx(1.0)  # best hit is max-normalised to 1


def test_measured_outranks_model_authored_at_equal_relevance(mem):
    """A model-written hypothesis must never outrank a measured finding on
    freshness alone — so make the hypothesis the *newer* row."""
    text = "pearson_r on tenure_months and churn_flag"
    mem.index_finding(_finding("find-1", "Tenure predicts churn", text), "proj-a")
    with store.connect() as conn:
        conn.execute("UPDATE mem SET created_at = ? WHERE ref_id = 'find-1'", (time.time() - 30 * 24 * 3600,))
    mem.index_hypothesis(_hypothesis("hypo-1", f"Tenure predicts churn {text}"), "proj-a")

    result = mem.search("tenure_months churn_flag pearson_r", "proj-a")
    by_id = {h["refId"]: h for h in result["results"]}
    assert by_id["find-1"]["source"] == "measured"
    assert by_id["hypo-1"]["source"] == "llm"
    assert by_id["find-1"]["signals"]["recency"] < by_id["hypo-1"]["signals"]["recency"]  # older
    # Compare the rescoring multiplier, not the raw score: the two rows do not
    # have identical text, so their BM25 differs for reasons unrelated to trust.
    def rescale(h):
        return h["score"] / h["signals"]["lexical"]

    assert rescale(by_id["find-1"]) > rescale(by_id["hypo-1"])


def test_multipliers_are_clamped_so_they_reorder_but_cannot_promote():
    assert R._trust_multiplier("measured", 1.0) == pytest.approx(1.0)
    assert R._trust_multiplier("llm", 0.0) >= R.TRUST_FLOOR
    assert R._trust_multiplier("user", None) > R._trust_multiplier("llm", None)

    now = time.time()
    assert R._recency_multiplier(now, now) == pytest.approx(1.0)
    ancient = R._recency_multiplier(now - 3600 * 24 * 3650, now)
    assert ancient == pytest.approx(R.RECENCY_FLOOR, abs=1e-6)
    # Worst case rescoring: a decade-old llm row keeps >40% of its lexical score,
    # so a strong lexical match can never be buried by a weak fresh one.
    assert R.TRUST_FLOOR * R.RECENCY_FLOOR >= 0.3


def test_decay_can_never_push_measured_below_model_authored():
    """The documented invariant, proved arithmetically at both extremes."""
    now = time.time()
    worst_measured = R._trust_multiplier("measured", 0.0) * R._recency_multiplier(0.0, now)
    best_llm = R._trust_multiplier("llm", 1.0) * R._recency_multiplier(now, now)
    assert worst_measured > best_llm


def test_tested_hypothesis_is_promoted_to_measured(mem):
    mem.index_hypothesis(_hypothesis("hypo-1", "monthly_charges drives churn", status="supported"), "proj-a")
    mem.index_hypothesis(_hypothesis("hypo-2", "monthly_charges drives churn", status="untested"), "proj-a")
    by_id = {h["refId"]: h for h in mem.search("monthly_charges", "proj-a")["results"]}
    assert by_id["hypo-1"]["source"] == "measured"
    assert by_id["hypo-2"]["source"] == "llm"


def test_mmr_prefers_a_novel_result_over_a_near_duplicate():
    hits = [
        {"score": 1.00, "_tokens": {"tenure", "churn", "pearson"}},
        {"score": 0.98, "_tokens": {"tenure", "churn", "pearson"}},  # near-duplicate
        {"score": 0.80, "_tokens": {"region", "revenue", "spread"}},  # novel
    ]
    picked = R._mmr(hits, 2)
    assert picked[0] is hits[0]
    assert picked[1] is hits[2]


# ---------------------------------------------------------------------------
# Backing store integration
# ---------------------------------------------------------------------------
def test_rows_written_straight_to_the_store_are_retrievable(mem):
    """The API layer persists findings/steps/messages without going through
    index_*; retrieval must still see them."""
    store.upsert_project("proj-a", name="P")
    store.create_run("run-1", "proj-a", "objective")
    store.save_finding("run-1", "proj-a", _finding("find-api", "API finding", "pearson_r on tenure_months"))
    store.append_step(
        "run-1",
        "proj-a",
        0,
        {"id": "step-1", "type": "EXECUTION", "title": "Ran the script", "description": "d", "stdout": "shape: (100, 7)"},
    )
    store.append_message("proj-a", "user", "please check the tenure_months column")

    assert mem.sync_project("proj-a") == 3
    assert mem.sync_project("proj-a") == 0  # idempotent

    kinds = {h["kind"] for h in mem.search("tenure_months", "proj-a", k=10)["results"]}
    assert {"finding", "message"} <= kinds
    stdout_hit = mem.search("shape", "proj-a", k=10)["results"]
    assert [h["kind"] for h in stdout_hit] == ["step"]
    assert stdout_hit[0]["source"] == "measured"  # real subprocess output


def test_memory_dies_with_its_project(mem):
    store.upsert_project("proj-a", name="P")
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    assert mem.search("tenure_months", "proj-a")["status"] == "OK"

    store.delete_project("proj-a")

    assert mem.search("tenure_months", "proj-a")["status"] == "NOT_FOUND"
    with store.connect() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM mem WHERE project_id='proj-a'").fetchone()["c"] == 0


def test_reindexing_the_same_id_updates_rather_than_duplicates(mem):
    mem.index_finding(_finding("find-1", "First title", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-1", "Corrected title", "pearson_r on tenure_months"), "proj-a")

    results = mem.search("tenure_months", "proj-a", k=10)["results"]
    assert len(results) == 1
    assert results[0]["title"] == "Corrected title"


def test_rebuild_repairs_the_index(mem):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    R.rebuild()
    assert mem.search("tenure_months", "proj-a")["status"] == "OK"


def test_python_bm25_fallback_when_fts5_is_missing(mem, monkeypatch):
    """Builds without ENABLE_FTS5 must still rank, not crash."""
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-2", "Regional revenue spread", "nothing relevant", column="region"), "proj-a")

    monkeypatch.setattr(R, "_ensure", lambda conn: False)
    result = mem.search("tenure_months", "proj-a")

    assert result["engine"] == "bm25py"
    assert result["channelsUsed"] == ["bm25py"]
    assert [h["refId"] for h in result["results"]] == ["find-1"]
    assert mem.search("quantum_chromodynamics_zzz", "proj-a")["status"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# Backwards compatibility (orchestrator calls these)
# ---------------------------------------------------------------------------
def test_orchestrator_facing_api_still_works(mem):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_hypothesis(_hypothesis("hypo-1", "monthly_charges drives churn"), "proj-a")

    payloads = mem.search_similar_findings("tenure_months", top_k=3, project_id="proj-a")
    assert [p["id"] for p in payloads] == ["find-1"]
    assert payloads[0]["description"].startswith("pearson_r")  # full stored payload
    # findings only: the hypothesis must not come back from a findings search
    assert all(p["id"].startswith("find") for p in payloads)


def test_project_history_reads_the_store(mem):
    store.upsert_project("proj-a", name="P")
    store.create_run("run-1", "proj-a", "objective")
    store.save_finding("run-1", "proj-a", _finding("find-1", "T", "d"))
    store.save_hypotheses("run-1", "proj-a", [_hypothesis("hypo-1", "s")])

    history = mem.get_project_history("proj-a")
    assert [f["id"] for f in history["findings"]] == ["find-1"]
    assert [h["id"] for h in history["hypotheses"]] == ["hypo-1"]
    assert history["experiments"] == []


# ---------------------------------------------------------------------------
# Optional model-assisted layers must no-op honestly
# ---------------------------------------------------------------------------
def test_rerank_is_skipped_and_says_so_without_a_real_model(mem, no_llm):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-2", "Tenure again", "pearson_r on tenure_months too"), "proj-a")

    plain = mem.search("tenure_months", "proj-a", k=5)
    asked = mem.search("tenure_months", "proj-a", k=5, rerank=True)

    assert asked["reranked"] is False
    assert "no real model" in asked["rerankNote"]
    # Skipping the model changes nothing about the results themselves.
    assert [h["refId"] for h in asked["results"]] == [h["refId"] for h in plain["results"]]


def test_rerank_can_only_permute_never_invent(mem, monkeypatch):
    """Even a hostile model response cannot add or drop a memory."""
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    mem.index_finding(_finding("find-2", "Tenure again", "pearson_r on tenure_months too"), "proj-a")

    class _Rogue:
        def invoke(self, prompt):
            # ONE-BASED: the listing the model is shown starts at 1.
            return type("M", (), {"content": '[2, 99, "find-3", 0]'})()

    monkeypatch.setattr(ResearchMemoryRetriever, "_real_model", staticmethod(lambda: _Rogue()))
    result = mem.search("tenure_months", "proj-a", k=5, rerank=True)

    assert result["reranked"] is True
    assert [h["refId"] for h in result["results"]] == ["find-2", "find-1"]  # permuted only
    assert len(result["results"]) == 2  # 99 and "find-3" discarded, nothing invented


def test_enrichment_is_a_recorded_no_op_without_a_model(mem, no_llm):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")
    out = mem.enrich_keywords("proj-a")
    assert out["enriched"] == 0
    assert "no real model" in out["reason"]
    # Retrieval is unaffected by the absence of enrichment.
    assert mem.search("tenure_months", "proj-a")["status"] == "OK"


def test_enrichment_only_ever_touches_keywords(mem, monkeypatch):
    mem.index_finding(_finding("find-1", "Tenure predicts churn", "pearson_r on tenure_months"), "proj-a")

    class _Model:
        def invoke(self, prompt):
            return type("M", (), {"content": '["customer retention", "attrition"]'})()

    monkeypatch.setattr(ResearchMemoryRetriever, "_real_model", staticmethod(lambda: _Model()))
    assert mem.enrich_keywords("proj-a")["enriched"] == 1

    with store.connect() as conn:
        row = conn.execute("SELECT title, body, keywords FROM mem WHERE ref_id='find-1'").fetchone()
    assert row["title"] == "Tenure predicts churn"          # untouched
    assert "pearson_r" in row["body"]                       # untouched
    assert "attrition" in row["keywords"]                   # alias added

    # Same SQL, same ranking code — a query that could not match before now does.
    found = mem.search("attrition", "proj-a")
    assert [h["refId"] for h in found["results"]] == ["find-1"]
    assert found["enriched"] is True
