"""A file the registry watched a step WRITE is never filed as raw input.

THE DEFECT, MEASURED ON THE LIVE CORPUS BEFORE THE FIX. `run_graph._record_step`
made two statements about the same file, nine lines apart, that contradicted
each other:

    node  = _file_node(..., derived=bool(input_nodes))   -> type "raw_data",
                                                           typeBasis "assumed"
    edge  = Edge(source=node, target=step, kind=PRODUCED_BY)

`classify`'s own docstring defines `assumed` as *"a data file with NO RECORDED
PRODUCER ... called raw on the ASSUMPTION that nothing derived it"*. The edge on
the next line IS a recorded producer, so the precondition of the basis was
violated by the same call that wrote it.

    file nodes the graph says a step produced        13
    of those filed `raw_data` / `assumed`             4   (31%)

All four were written by `run_python`, whose args carry CODE and no path, so
`_input_paths` resolved nothing and `derived` came out False. That is the shape
driven below: a step that writes a file and passes no path argument.

WHY IT MATTERS TO SOMEONE WHO NEVER READS A GRAPH. `classify` names the reader
in its own words -- *"the distinction a reviewer actually needs: is this the
thing I gave it or the thing it made"*. Four files the harness wrote were
presented to that reviewer as data somebody handed the run. The `assumed` basis
exists precisely so *"a consumer filtering for provenance-backed raw data must
be able to drop this row"*, and it was labelling rows that had provenance.

GATE 2 -- TWO DOMAINS THAT SHARE NO VOCABULARY. Every test runs twice: over a
NIXIE tube burn-in bench and over a coal STAITHE's loading log. Nothing about
cathodes, chaldrons, benches or tides reaches the harness. Rejected as spent,
having grepped `ledgers/` and `backend/` non-zero first: tallow/chandlery (in
`test_the_moonshot_door_opens`), millwright and lacquerware (FIELD_04), karst
and saddlery (BUILD_RESUME), limekiln, oast, puppetry, taxidermy, numismatics,
apiary, trawler, sericulture, vellum, chandler, topiary, espalier. Both domains
scored 0 in `ledgers/` and in `backend/app` + `backend/tests`.

THE DISTRACTOR, in both domains, and it is the whole reason this is not a
name-matching rule: each workspace holds a file whose NAME reads as a derived
product -- `cathode_totals.csv`, `chaldron_totals.csv` -- that the run only ever
READS. It must stay `raw_data` / `assumed`, because nothing in the graph
produced it. A classifier that learned "files called *_totals are results" would
pass every other test in this file and fail that one.

NO MODEL IS CALLED. The recorder is driven directly with `scope=""`, so no token
ledger is read, no provider is resolved and nothing here depends on a model.
"""
import pytest

from app import store
from app.engines import run_graph as rg
from tests.test_prompt_compression import (  # noqa: F401 - alpha_reachable is a fixture
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# Two domains, same semantics, no shared noun, verb or unit.
DOMAINS = [
    pytest.param(
        {
            "project": "wrote-nixie",
            "question": "which bench burns a cathode down fastest",
            # Handed to the run. Raw, structurally, because it is the dataset.
            "source": "data/burn_in_log.csv",
            "source_rows": "tube_no,cathode,bench,burn_hours\n"
                           "N1,K0,b-east,410\nN2,K1,b-west,388\n",
            # THE DISTRACTOR: reads like a result, produced by nobody.
            "decoy": "cathode_totals.csv",
            "decoy_rows": "cathode,burn_hours\nK0,410\nK1,388\n",
            # Written by a step that passes no path argument at all.
            "written": "strike_volts_by_bench.csv",
            "written_rows": "bench,strike_volts\nb-east,171\nb-west,168\n",
            "answer": "Bench b-east burns a cathode down fastest, at 410 hours.",
        },
        id="nixie",
    ),
    pytest.param(
        {
            "project": "wrote-staithe",
            "question": "which keel waited longest for the tide",
            "source": "data/loading_log.csv",
            "source_rows": "keel_no,chaldron,tide_ft,wait_min\n"
                           "K7,21,14.2,95\nK9,18,13.1,42\n",
            "decoy": "chaldron_totals.csv",
            "decoy_rows": "keel_no,chaldron\nK7,21\nK9,18\n",
            "written": "wait_by_tide.csv",
            "written_rows": "tide_ft,wait_min\n14.2,95\n13.1,42\n",
            "answer": "Keel K7 waited longest, 95 minutes, on a 14.2 ft tide.",
        },
        id="staithe",
    ),
]


class _Step:
    """The per-step contract's fields and nothing else.

    Deliberately not `agent_loop.Step`: the recorder is duck-typed so the
    pipeline path can feed it too, and importing the class would hide a
    coupling the design is trying not to have.
    """

    def __init__(self, index, tool, args, produced=(), grounding_kind=None):
        self.index, self.tool, self.args = index, tool, dict(args)
        self.ok, self.produced = True, list(produced)
        self.error_class, self.grounding_kind = None, grounding_kind
        self.duration_sec = 0.2

    def to_dict(self):
        return {"index": self.index, "tool": self.tool, "args": self.args}


def _write(root, project, rel, text):
    path = root / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _drive(root, case, run_id="run-w"):
    """One run of the shape that produced the four bad rows.

    Step 0 reads the dataset and the decoy. Step 1 is the `run_python` shape:
    it WRITES a file and its args carry no path at all, so `_input_paths`
    resolves nothing and the old rule called the result raw input.
    """
    _write(root, case["project"], case["source"], case["source_rows"])
    _write(root, case["project"], case["decoy"], case["decoy_rows"])
    rg.record_request(run_id, case["project"], case["question"],
                      dataset_path=case["source"])

    read = _Step(0, "profile_dataset", {"file_path": case["decoy"]},
                 grounding_kind="dataset_profile")
    rg.record_agent_step(run_id, case["project"], read, scope="")

    _write(root, case["project"], case["written"], case["written_rows"])
    made = _Step(1, "run_python", {"code": "# the registry cannot see inside this"},
                 produced=[case["written"]])
    rg.record_agent_step(run_id, case["project"], made, scope="")
    return run_id


def _node(case, rel):
    rows = store.run_graph_nodes(case["project"], rg.FILE, label=rel)
    assert rows, f"no file node was recorded at {rel!r}"
    assert len(rows) == 1, f"expected one version of {rel!r}, got {len(rows)}"
    return rows[0]


def _has_producer(case, node_id):
    graph = store.load_run_graph(case["project"])
    return any(e.source == node_id and e.kind == rg.PRODUCED_BY
               for e in graph.edges)


# ---------------------------------------------------------------------------
# The invariant
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("case", DOMAINS)
def test_a_file_this_step_wrote_is_not_filed_as_raw_input(temp_workspace, case):
    """The measured defect, as an assertion.

    FAILS BEFORE THE FIX with `type == 'raw_data'` and
    `typeBasis == 'assumed'`, on both domains.
    """
    _drive(temp_workspace, case)

    node = _node(case, case["written"])
    assert _has_producer(case, node["id"]), (
        "the graph must record who produced this file, or the test is not "
        "measuring the contradiction it exists for")
    assert node["attrs"]["type"] == rg.CLEANED_DATA
    assert node["attrs"]["typeBasis"] == "structural"


@pytest.mark.parametrize("case", DOMAINS)
def test_a_result_shaped_name_the_run_only_read_stays_raw(temp_workspace, case):
    """THE DISTRACTOR. `*_totals.csv` is read and never written.

    Nothing in the graph produced it, so it is raw on an `assumed` basis --
    which is the honest reading and the one the fix must not sweep up. A rule
    that keyed on the NAME would call this a result.
    """
    _drive(temp_workspace, case)

    node = _node(case, case["decoy"])
    assert not _has_producer(case, node["id"])
    assert node["attrs"]["type"] == rg.RAW_DATA
    assert node["attrs"]["typeBasis"] == "assumed"


@pytest.mark.parametrize("case", DOMAINS)
def test_the_dataset_the_run_was_handed_is_raw_on_a_stated_basis(
        temp_workspace, case):
    """The other half of the split, unchanged by this round.

    The file the run was HANDED is raw on a `structural` basis -- a fact, not
    an assumption -- because `record_request` passes `given=True`. If the fix
    had widened `derived`, this row would have moved, and it must not: the
    whole point of the split is that the reviewer can tell the input from the
    result.
    """
    _drive(temp_workspace, case)

    rows = store.run_graph_nodes(case["project"], rg.DATASET, label=case["source"])
    assert rows, "the dataset the run was handed must be recorded"
    assert rows[0]["attrs"]["type"] == rg.RAW_DATA
    assert rows[0]["attrs"]["typeBasis"] == "structural"


@pytest.mark.parametrize("case", DOMAINS)
def test_no_node_claims_nobody_derived_it_while_naming_its_producer(
        temp_workspace, case):
    """The general statement, asked of the whole graph rather than one node.

    `assumed` means "nothing we watched produced this". A `produced_by` edge
    out of the node is exactly the thing we watched. The two cannot both be on
    the record, and this is the assertion that stays true when someone adds a
    third writer.
    """
    _drive(temp_workspace, case)

    graph = store.load_run_graph(case["project"])
    producers = {e.source for e in graph.edges if e.kind == rg.PRODUCED_BY}
    offenders = [
        n.id for n in graph.nodes
        if n.id in producers and (n.attrs or {}).get("typeBasis") == "assumed"
    ]
    assert offenders == [], (
        "these nodes name a producer and also claim nobody derived them: "
        f"{offenders}")


@pytest.mark.parametrize("case", DOMAINS)
def test_writing_a_file_still_does_not_make_the_step_a_transform(
        temp_workspace, case):
    """WHAT THIS STILL REFUSES, and it is the reason `derived` and `TRANSFORM`
    stayed two rules rather than one.

    "This step wrote a file" and "this step turned one file into another" are
    different observations. The second needs recorded inputs, and this step has
    none -- so the file is `cleaned_data` while the step stays an ordinary
    `tool_call` and draws no `derived_from` edge. That pair is the honest
    record: we watched it be written, we did not watch what went in.
    """
    _drive(temp_workspace, case)

    assert store.run_graph_nodes(case["project"], rg.TRANSFORM) == []
    steps = store.run_graph_nodes(case["project"], rg.TOOL_CALL)
    assert {n["attrs"]["tool"] for n in steps} == {"profile_dataset", "run_python"}

    graph = store.load_run_graph(case["project"])
    assert [e for e in graph.edges if e.kind == rg.DERIVED_FROM] == []


@pytest.mark.parametrize("case", DOMAINS)
def test_nothing_about_the_domain_reaches_the_classifier(temp_workspace, case):
    """The type is decided by the GRAPH and the EXTENSION, never by a word.

    Both domains produce byte-identical `(type, typeBasis)` pairs for the three
    files, under three different sets of nouns. A classifier that had learned
    either domain would disagree on one of them.
    """
    _drive(temp_workspace, case)

    got = {
        "written": (_node(case, case["written"])["attrs"]["type"],
                    _node(case, case["written"])["attrs"]["typeBasis"]),
        "decoy": (_node(case, case["decoy"])["attrs"]["type"],
                  _node(case, case["decoy"])["attrs"]["typeBasis"]),
    }
    assert got == {
        "written": (rg.CLEANED_DATA, "structural"),
        "decoy": (rg.RAW_DATA, "assumed"),
    }


def test_the_bases_are_the_declared_four_and_nothing_was_added():
    """The fix changed a VALUE, not the vocabulary. No fifth basis, no new
    artifact type -- the honest record was already expressible and was simply
    not being written."""
    assert rg.TYPE_BASES == {"structural", "extension", "assumed", "none"}
    assert len(rg.ARTIFACT_TYPES) == 9
    assert len(rg.NODE_KINDS) == 12 and len(rg.EDGE_KINDS) == 7


def test_the_preamble_is_untouched_to_the_token(alpha_reachable):
    """STORAGE COSTS ZERO PROMPT TOKENS, asserted as EQUALITY.

    Nothing in this round writes to `SYSTEM`, to `ACTION_SCHEMA` or to any
    stable block; the change is one keyword argument on a recorder the model
    never sees. Asserted through the REAL fixture rather than a hand-built
    substitute -- that substitution is what produced a bogus 9,044 once.

    Headroom under the ceiling is 36 tokens and stays 36.
    """
    from app.engines import agent_loop

    assert agent_loop.preamble_tokens(alpha_reachable) == 9244
    # The ceiling is IMPORTED and never typed. A literal here was a second
    # definition of it, which is what `test_the_preamble_ceiling_has_one_
    # definition` exists to forbid -- and it caught this one. The headroom
    # assertion below pins the same fact without a copy that can drift.
    assert ALPHA_RUN_CEILING - agent_loop.preamble_tokens(alpha_reachable) == 36
