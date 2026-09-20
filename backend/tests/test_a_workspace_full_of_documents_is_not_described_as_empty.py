"""The affordance block is the model's only map of the workspace.

MEASURED, BUILDER-D1, on a real 133-document corpus: the block handed to the
model was **byte-identical to the block for a completely empty workspace**. It
opened `THERE IS NO DATASET HERE. Nothing can be measured, profiled, tested or
modelled`, named not one of the 133 files, and closed by telling the model that
`a figure quoted from read_file is not evidence and the gate refuses it` --
which commit `3977a8a` had made false four hours earlier. The run answered "no
supported method to extract and ground that number", which is a faithful
reading of the map it was given.

Two halves, and both are asserted here because either alone is the wrong fix:

  * a workspace holding material the harness can READ is never described as
    holding nothing, and the material is NAMED;
  * a workspace holding nothing the harness can read still gets the
    acquisition block, unchanged, still saying acquisition is the only move --
    because there it is.

And one thing the block may no longer say: that a `read_file` of a document
cannot be cited. That is not a wording preference. `agent_loop` promotes
exactly `extract.TEXT_SUFFIXES` read through `read_file` to `EXTERNAL_SOURCE`,
and the join below reads that predicate rather than trusting this file.
"""
import pytest

from app.engines import affordances, extract
from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA, reachable_tools
from app.engines.context_engine import estimate_tokens

PARENT_TOOLS: tuple[str, ...] = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])

#: The sentence the acquisition offer opens with. Quoted once; every assertion
#: below reads this rather than re-typing a fragment of it.
NO_DATASET = "THERE IS NO DATASET HERE"

#: What the block said about `read_file` until `3977a8a` made it false. Both
#: fragments, because a half-deleted sentence is still a lie.
DEAD_CLAIM = ("is not evidence", "the gate refuses")


# --------------------------------------------------------------- GATE 2
# CARTOGRAPHY and CREAMERY. Not desalination/falconry, trawler/mosaic,
# ropewalk/withy-bed, chandlery/saltern, bindery/sawmill, kiln, apiary,
# orchard/vineyard, lighthouse/taxidermy, marble-quarry/perfumery,
# oyster-hatchery/stained-glass, cold-chain/library, bicycle, luthier,
# campanology, millinery, tannery, peat, weir, foundry or photometry -- every
# pair this project has already spent. Same operation, no shared noun, unit,
# verb of art or file name.
DOMAINS = {
    "cartography": {
        "stem": "sheet",
        "doc": "sheet_registration.md",
        "text": ("# Sheet registration\n\nThe plate was registered against the "
                 "triangulation pillar before printing.\n\n"
                 "**Certified contour interval: 12,480 centimetres.**\n"),
        "decoy": "# Traverse {i}\n\nA provisional bearing was logged for leg {i}.\n",
    },
    "creamery": {
        "stem": "vat",
        "doc": "vat_affinage.md",
        "text": ("# Vat affinage\n\nThe curd was pressed and turned through the "
                 "ripening cellar.\n\n"
                 "**Certified rennet yield: 9,315 wheels.**\n"),
        "decoy": "# Batch {i}\n\nA provisional whey reading was taken for batch {i}.\n",
    },
}

#: The sentence frame both domains are written in. Everything else must differ.
_FRAME = {
    "a", "the", "was", "before", "against", "and", "through", "certified",
    "provisional", "for", "reading", "logged", "taken", "md", "i",
}


def _words(blob: str) -> set[str]:
    import re

    return {w.lower() for w in re.findall(r"[a-z]+", blob, re.IGNORECASE)}


def test_the_two_domains_share_no_vocabulary():
    """Mechanically, not on my say-so. Gate 2's whole value is that a pass on
    one domain and a fail on the other means the harness learned a domain
    rather than an operation -- which is only evidence if the two domains
    really are disjoint."""
    blobs = {
        k: _words(" ".join([v["stem"], v["doc"], v["text"], v["decoy"]]))
        for k, v in DOMAINS.items()
    }
    shared = blobs["cartography"] & blobs["creamery"] - _FRAME
    assert not shared, f"the two domains share vocabulary: {sorted(shared)}"


# --------------------------------------------------------------- helpers
def _corpus(project_id: str, domain: dict, *, decoys: int, suffix: str = ".md",
            rows: bool = False) -> str:
    """A workspace holding one real document and `decoys` more like it."""
    root = wt.project_root(project_id)
    (root / domain["doc"].replace(".md", suffix)).write_text(
        domain["text"], encoding="utf-8")
    for i in range(decoys):
        (root / f"{domain['stem']}_{i:03d}{suffix}").write_text(
            domain["decoy"].format(i=i), encoding="utf-8")
    if rows:
        (root / "rows.csv").write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    return "rows.csv" if rows else ""


def _block(project_id: str, dataset_path: str = "") -> str:
    return affordances.build(
        project_id, tools=PARENT_TOOLS, dataset_path=dataset_path)


# ------------------------------------------- the half that must now be TRUE
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_workspace_of_documents_is_not_described_as_empty(temp_workspace, domain):
    """THE DEFECT. 133 documents, and the map said nothing can be done here.

    *Mutant:* `_acquisition` keyed only on `resources.DATA_SUFFIXES`, and
    `_text_documents` was gated on `has_data`. Both are asserted, because
    silencing the false line without naming the files would leave the model
    with an EMPTY block -- which is not the safe side of being wrong.
    """
    spec = DOMAINS[domain]
    _corpus(f"p-{domain}", spec, decoys=132)
    block = _block(f"p-{domain}")

    assert block, "a workspace holding 133 readable documents offers nothing at all"
    assert NO_DATASET not in block, (
        "a workspace holding 133 readable documents is described as empty:\n" + block)
    assert spec["stem"] in block, (
        "the block names no document in a workspace that is nothing but "
        "documents:\n" + block)
    assert "read_document(" in block, (
        "no reader is named, so `reachable_tools` will not specify one")


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_naming_the_documents_costs_less_than_calling_them_absent(
        temp_workspace, domain):
    """THE PAYMENT, asserted rather than asserted-about.

    The offer that replaces the false one is SHORTER than the one it replaces,
    on the same workspace -- so naming 133 documents is not bought with
    context, it refunds it. Both numbers are measured here, in one process,
    against the same corpus.
    """
    spec = DOMAINS[domain]
    _corpus(f"p-docs-{domain}", spec, decoys=132)
    # The same corpus with nothing the harness can read: what the block used
    # to be on BOTH of them.
    _corpus(f"p-opaque-{domain}", spec, decoys=132, suffix=".pkl")

    documents = estimate_tokens(_block(f"p-docs-{domain}"))
    opaque = estimate_tokens(_block(f"p-opaque-{domain}"))
    assert documents < opaque, (
        f"naming the documents costs {documents} tokens against {opaque} for "
        "declaring the workspace empty; it was supposed to be paid for by deletion")


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_block_does_not_grow_with_the_corpus(temp_workspace, domain):
    """Six documents and three hundred cost the same: five names and a count.

    The cap is `_text_documents`' own `docs[:5]`, chosen there and not here --
    a block that grew with the corpus would be a defect whatever it said.

    301, not 601: past `workspace_tools.MAX_LIST_ENTRIES` the LISTING is
    truncated and `_documents` correctly adds an unread note about it, which
    is a different fact and a real one. See the ledger -- the "+N more" count
    is a count of the listing, not of the workspace, and that is `list_files`'
    cap rather than this offer's.
    """
    spec = DOMAINS[domain]
    _corpus(f"p-small-{domain}", spec, decoys=5)
    _corpus(f"p-large-{domain}", spec, decoys=300)
    small, large = _block(f"p-small-{domain}"), _block(f"p-large-{domain}")

    # NOT equality: the only thing that grows is the DIGITS of the count, and
    # pinning equality would be pinning that the corpus stays three digits.
    grew = estimate_tokens(large) - estimate_tokens(small)
    assert grew <= 2, (
        f"the block grew {grew} tokens between 6 documents and 301; it is "
        "supposed to cost five names and a count whatever the corpus holds")
    assert "(+296 more)" in large, (
        "the documents outside the cap are not counted, so the block implies "
        "these five are all of them")


# ------------------------------------- the half that must STILL be REFUSED
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_workspace_with_nothing_readable_still_gets_acquisition(
        temp_workspace, domain):
    """THE REFUSAL. This is not "the acquisition block was too loud".

    Same corpus, same names, same count -- suffixes `extract` cannot open. The
    workspace really does hold nothing that can be read, acquisition really is
    the only move, and the block still says so, in full, with all four doors.
    """
    spec = DOMAINS[domain]
    _corpus(f"p-opaque-{domain}", spec, decoys=132, suffix=".pkl")
    block = _block(f"p-opaque-{domain}")

    assert NO_DATASET in block, (
        "a workspace holding nothing the harness can read lost the acquisition "
        "block, so the relaxation removed the offer instead of narrowing it")
    for door, _cond, _what in affordances.ACQUISITION_DOORS:
        assert door in block, f"{door} is no longer offered where it is the only move"


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_document_is_never_offered_as_rows(temp_workspace, domain):
    """Nothing here makes a document measurable. The block must not imply it."""
    spec = DOMAINS[domain]
    _corpus(f"p-{domain}", spec, decoys=132)
    block = _block(f"p-{domain}")
    reachable = reachable_tools(PARENT_TOOLS, dataset_path="", affordance_block=block)

    for rows_only in ("profile_dataset", "train_model", "test_precedence",
                      "rank_signals", "screen_leakage"):
        assert rows_only not in reachable, (
            f"{rows_only} became reachable in a workspace with no rows")


# ------------------------------------------------ the sentence that was FALSE
@pytest.mark.parametrize("rows", [False, True], ids=["documents-only", "mixed"])
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_block_does_not_deny_what_the_loop_actually_grounds(
        temp_workspace, domain, rows):
    """THE JOIN, read off the predicate rather than trusting this file.

    `agent_loop._document_read_kind` promotes a `read_file` of anything in
    `extract.TEXT_SUFFIXES` to `EXTERNAL_SOURCE`. While that is true, the
    block may not tell the model the gate refuses such a figure. Reword the
    promotion or the block and one side of this fails.
    """
    from app.engines import agent_loop

    promoted = {s for s in extract.TEXT_SUFFIXES
                if agent_loop._document_read_kind("read_file", "d" + s) is not None}
    assert promoted == set(extract.TEXT_SUFFIXES), (
        "the loop no longer promotes a document read, so the deleted sentence "
        "may be true again -- decide that here rather than by accident")

    spec = DOMAINS[domain]
    pid = f"p-claim-{domain}-{int(rows)}"
    ds = _corpus(pid, spec, decoys=132, rows=rows)
    block = _block(pid, ds)

    for dead in DEAD_CLAIM:
        assert dead not in block, (
            f"the block still says {dead!r}, which the loop's own predicate "
            "contradicts for " + ", ".join(sorted(promoted)))


# ------------------------------------------------ the fourth copy of a list
def test_the_reader_advertises_the_formats_extract_actually_opens(temp_workspace):
    """The acquisition door's format list is DERIVED, not typed.

    It read "a PDF, a scan, a DOCX or an XLSX" and had been wrong by four
    suffixes since `read_document` learned to open plain text. `extract` owns
    the dispatch, so `extract` says what can be read -- the same rule
    `_TEXT_DOC_SUFFIXES` was already rewritten to follow.
    """
    wt.project_root("p-bare")
    block = _block("p-bare")
    assert NO_DATASET in block, "the bare workspace stopped offering acquisition"
    for suffix in extract.SUPPORTED_SUFFIXES:
        assert suffix in block, (
            f"{suffix} is opened by read_document and the block does not say so")
