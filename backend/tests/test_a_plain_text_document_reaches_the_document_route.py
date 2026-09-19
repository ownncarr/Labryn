"""A document that is plain text is still a document, and must reach the reader
whose output can be cited.

THE DEFECT, MEASURED AT `547a92f` OVER THE REAL WORKSPACE ON THIS MACHINE:

    .md documents on disk                                386 in 205 projects
    ...that `read_document` could open                     0
    projects whose affordance block named `read_document`  2   (both had a PDF)

`affordances._text_documents` names the README, the codebook, the data
dictionary and the manual to the agent, and told it to open them with
`read_file`. `read_file` is NOT in `_GROUNDING_TOOLS` — deliberately, because
it is also how the agent reads code, CSVs and its own output, and a tool that
grounded those would certify `write_file("n.md", "r = 0.94"); read_file("n.md")`.
`read_document` IS in `_GROUNDING_TOOLS`, and it REFUSED every one of those
suffixes. So the harness pointed at the one file that says what a column means
and routed it to the one reader whose output is certified as not-evidence.

The comment at `affordances.py` had said exactly that, correctly, since the
offer was written. The code had never agreed with it. Standing order 2.

WHAT IS ASSERTED HERE, in the order that matters:

  1. every suffix an offer NAMES is one the tool that offer names can OPEN —
     the bug class, made mechanical, so a fourth list cannot reappear;
  2. the lists DERIVE from `extract` rather than restate it;
  3. `read_file` still grounds nothing, and nothing here widened
     `_GROUNDING_TOOLS`;
  4. a plain-text read satisfies `read_document`'s whole contract — no
     `method='unread'` on a success;
  5. it still REFUSES code, data, an empty file and a mis-named binary;
  6. GATE 2 — the same thing happens in two domains sharing no vocabulary.
"""
import pytest

from app.engines import affordances, extract
from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA, _GROUNDING_TOOLS

PARENT_TOOLS: tuple[str, ...] = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])


# ======================================================================
# 1. THE BUG CLASS, MADE MECHANICAL
# ======================================================================
@pytest.mark.parametrize("suffix", affordances._TEXT_DOC_SUFFIXES)
def test_every_suffix_the_plain_text_offer_names_is_one_read_document_opens(
    suffix, tmp_path,
):
    """An offer naming a tool that cannot open the file it names is worse than
    no offer: it spends the preamble telling the agent to do something the
    harness will then refuse.

    Parametrised over the list ITSELF, not over a copy of it, so adding a
    suffix to the offer without teaching the reader to open it fails here
    rather than in production a month later.
    """
    doc = tmp_path / f"notes{suffix}"
    doc.write_text("The setting is 1180 for the second soak.\n", encoding="utf-8")

    out = extract.read_document(str(doc))

    assert out["ok"], out["error"]
    assert out["method"] != extract.UNREAD


@pytest.mark.parametrize("suffix", extract.SUPPORTED_SUFFIXES)
def test_no_suffix_read_document_claims_is_left_without_a_route(suffix):
    """`SUPPORTED_SUFFIXES` is what the error message promises the caller. Every
    member has to be dispatched somewhere: a suffix on the list with no branch
    falls through to the workbook reader and comes back "that workbook could
    not be opened", which is a lie about what went wrong."""
    assert (
        suffix in extract.EXTRACTED_SUFFIXES or suffix in extract.TEXT_SUFFIXES
    ), f"{suffix} is advertised as readable and belongs to neither route"


# ======================================================================
# 2. DERIVED, NOT RESTATED
# ======================================================================
def test_the_offer_reads_its_suffixes_from_the_module_that_owns_them():
    """THE STRUCTURAL FIX, asserted as identity rather than as equality.

    Equality would pass on a hand-typed copy that happens to agree today —
    which is precisely the state this was found in, three lists agreeing about
    PDFs and disagreeing about everything else. `is` fails the moment somebody
    types the tuple out again.
    """
    assert affordances._TEXT_DOC_SUFFIXES is extract.TEXT_SUFFIXES


def test_what_read_document_opens_is_the_union_of_the_two_routes_and_nothing_else():
    assert extract.SUPPORTED_SUFFIXES == (
        extract.EXTRACTED_SUFFIXES + extract.TEXT_SUFFIXES
    )
    # DISJOINT, because a file named by both offers is named twice under two
    # headings, one of which (OCR confidence, an extracted table) is not true
    # of it.
    assert not set(extract.EXTRACTED_SUFFIXES) & set(extract.TEXT_SUFFIXES)


def test_the_error_message_is_generated_from_the_list_it_enforces(tmp_path):
    """The refusal quotes `SUPPORTED_SUFFIXES`, so a suffix that becomes
    readable stops being advertised as unreadable in the same edit. This is the
    one place a user is told what the product can read."""
    bad = tmp_path / "chart.svg"
    bad.write_text("<svg/>", encoding="utf-8")
    err = extract.read_document(str(bad))["error"]
    for suffix in extract.SUPPORTED_SUFFIXES:
        assert suffix in err


# ======================================================================
# 3. THE THING THAT MUST NOT BREAK
# ======================================================================
def test_read_file_is_still_not_a_grounding_tool():
    """The fix routes the DOCUMENT to the document reader. It does not, and must
    not, make the general file reader into evidence — `read_file` is how the
    agent reads code, CSVs and its own output, and grounding it is the
    fabrication mode the gate exists to prevent."""
    assert "read_file" not in _GROUNDING_TOOLS
    assert "write_file" not in _GROUNDING_TOOLS
    assert "read_document" in _GROUNDING_TOOLS


def test_the_plain_text_offer_does_not_gate_itself_on_the_reader():
    """`Offer.tools` is the GATE: an offer whose tools the receiver lacks is
    dropped whole. The documentation fact — "what the data means may be written
    here" — must survive a receiver that cannot read documents, so the reader is
    named in `extra`, which is dropped on its own."""
    src = (affordances._text_documents.__doc__ or "")
    assert "extra" in src.lower()  # the decision is recorded where it is made

    offer = affordances.Offer(
        text="  • the fact", tools=(), extra=" the route naming read_document",
        extra_tools=("read_document",),
    )
    assert offer.render(set()) == "  • the fact"
    assert "read_document" in offer.render({"read_document"})


# ======================================================================
# 4. THE CONTRACT IS NOT OPTIONAL
# ======================================================================
_CONTRACT = ("ok", "path", "kind", "method", "methodBreakdown", "confidence",
             "pageCount", "pagesRead", "textPath", "textChars", "datasetPath",
             "tableCount", "summary", "error", "truncated", "pageOffsets")


def test_a_plain_text_read_answers_every_field_its_callers_read(tmp_path):
    doc = tmp_path / "firing_log.md"
    body = "# Kiln log\n\nThe bisque soak held 1180 C for 40 minutes.\n"
    doc.write_text(body, encoding="utf-8")

    out = extract.read_document(str(doc))

    assert set(_CONTRACT) <= set(out)
    assert out["ok"] and out["error"] == ""
    # `unread` is this module's word for "its content is unknown". A successful
    # read reporting it would be the silent-blank lie in the field that names it.
    assert out["method"] == extract.TEXT_LAYER
    assert out["confidence"] == extract.TEXT_LAYER_CONFIDENCE
    assert out["pageCount"] == 1 and out["pagesRead"] == 1
    # The character count is the DOCUMENT's, not the file's: `write_text` on
    # Windows put "\r\n" on disk and the reader normalises, because every other
    # reader in the module produces "\n" and a preview must not slice
    # differently depending on which machine wrote the file.
    assert out["textChars"] == len(body.strip())
    # Identity: the text is not a description of the text.
    assert "1180" in out["summary"]


def test_reading_a_text_document_does_not_write_a_second_one(tmp_path):
    """`to_text_file` writes `<stem>-text.txt` beside an extracted document. For
    a document that IS text that copy is not merely wasteful — `.txt` is now
    itself a document this reader opens, so the copy would be listed as a
    second document beside the original and reading IT would write a third."""
    doc = tmp_path / "hive_notes.md"
    doc.write_text("Super three yielded 11.4 kg.\n", encoding="utf-8")

    out = extract.read_document(str(doc))

    assert out["textPath"] == str(doc)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["hive_notes.md"]
    # The single page begins at character 0. Exact, not conventional: there is
    # no page marker in front of it.
    assert out["pageOffsets"] == {1: 0}


# ======================================================================
# 5. WHAT IT STILL REFUSES
# ======================================================================
@pytest.mark.parametrize("name,body,because", [
    ("run.py", b"threshold = 1180\n", "a source file is not a document"),
    ("rows.csv", b"kiln,temp\n2,1180\n", "data is measured, not read"),
    ("config.yaml", b"temp: 1180\n", "config is not a document"),
    ("page.html", b"<p>1180</p>", "a rendered page is not a document"),
    ("book.ipynb", b"{}", "a notebook is code"),
])
def test_being_plain_text_is_not_the_criterion(name, body, because, tmp_path):
    """Plain text is not what makes something a document — being something
    somebody WROTE ABOUT THE WORK is. Admitting `.py` would let a run certify a
    figure it read back out of its own script, which is the write->read hole
    with a new key."""
    f = tmp_path / name
    f.write_bytes(body)
    out = extract.read_document(str(f))
    assert not out["ok"], because
    assert "I can't read" in out["error"]


def test_an_empty_document_is_still_refused(tmp_path):
    f = tmp_path / "blank.md"
    f.write_bytes(b"")
    assert not extract.read_document(str(f))["ok"]


def test_a_document_with_no_text_in_it_is_blank_and_not_text_layer(tmp_path):
    """"We read it and there is nothing there" and "we could not read it" are
    different facts, and so is "there is whitespace here"."""
    f = tmp_path / "whitespace.md"
    f.write_text("\n\n   \n", encoding="utf-8")
    out = extract.read_document(str(f))
    assert out["ok"]
    assert out["method"] == extract.BLANK
    assert out["textPath"] == ""


def test_a_misnamed_binary_is_refused_rather_than_transcribed(tmp_path):
    """`errors="replace"` never raises, so a JPEG called `.md` comes back as
    thousands of replacement characters — and reporting that at 0.99 text-layer
    confidence would be a lie in the one field this module exists to keep
    honest."""
    f = tmp_path / "scan.md"
    f.write_bytes(bytes(range(256)) * 40)
    out = extract.read_document(str(f))
    assert not out["ok"]
    assert "does not decode as text" in out["error"]


def test_a_document_of_ordinary_prose_with_an_accent_is_not_refused(tmp_path):
    """The guard above must not fire on a real document. A refusal that also
    refuses correct input is a guard that gets deleted by the next person it
    annoys."""
    f = tmp_path / "notes.md"
    f.write_bytes("Le miel de sarrasin — 11,4 kg.\n".encode("utf-8"))
    assert extract.read_document(str(f))["ok"]


# ======================================================================
# 6. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY
# ======================================================================
#: Same operation, no shared noun, unit, verb of art or file name. A pass on
#: one and a fail on the other would mean the harness learned a domain rather
#: than an operation.
KILN = {
    "project": "glaze-shop",
    "document": "firing_schedule.md",
    "text": (
        "# Firing schedule\n\n"
        "Cone 6 oxidation. Hold the bisque soak at 1180 C for 40 minutes.\n\n"
        "Table 1: measured shrinkage\n\n"
        "| body | shrinkage_pct |\n| --- | --- |\n| stoneware | 12.4 |\n"
    ),
    "data": "body,shrinkage_pct\nstoneware,12.4\nporcelain,13.9\n",
    "figure": "12.4",
}
APIARY = {
    "project": "orchard-hives",
    "document": "yield_note.md",
    "text": (
        "# Yield note\n\n"
        "Second super, buckwheat flow. Uncapped at 18 percent moisture.\n\n"
        "Table 1: measured harvest\n\n"
        "| colony | harvest_kg |\n| --- | --- |\n| hive-three | 11.4 |\n"
    ),
    "data": "colony,harvest_kg\nhive-three,11.4\nhive-nine,9.2\n",
    "figure": "11.4",
}


def _lay_out(domain, monkeypatch):
    """A real workspace on disk: the offer's own document scan opens the file."""
    root = wt.project_root(domain["project"])
    root.mkdir(parents=True, exist_ok=True)
    (root / domain["document"]).write_text(domain["text"], encoding="utf-8")
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "rows.csv").write_text(domain["data"], encoding="utf-8")
    listing = {"files": [
        {"path": domain["document"], "size_bytes": len(domain["text"])},
        {"path": "data/rows.csv", "size_bytes": len(domain["data"])},
    ]}
    monkeypatch.setattr(wt, "list_files", lambda pid: listing)
    return root


@pytest.mark.parametrize("domain", [KILN, APIARY], ids=["kiln", "apiary"])
def test_the_document_reaches_the_grounding_reader_in_either_domain(
    domain, temp_workspace, monkeypatch,
):
    root = _lay_out(domain, monkeypatch)

    block = affordances.build(domain["project"], tools=PARENT_TOOLS)

    # NAMED, and named to the reader whose output can be cited.
    assert domain["document"] in block
    assert "read_document(" in block
    # ...and the reader actually opens it. The two halves are the whole bug:
    # either alone was true before and the pair was not.
    out = extract.read_document(str(root / domain["document"]),
                                project_id=domain["project"])
    assert out["ok"] and out["method"] == extract.TEXT_LAYER
    assert domain["figure"] in out["summary"]


@pytest.mark.parametrize("domain", [KILN, APIARY], ids=["kiln", "apiary"])
def test_the_documentation_fact_survives_a_receiver_that_cannot_read_documents(
    domain, temp_workspace, monkeypatch,
):
    """The older job of this offer — "what the data means may be written here" —
    must not be deleted for a receiver whose allow-list refuses the reader. That
    is what `extra` buys, and it is the bug the module docstring records
    happening to the credential line."""
    _lay_out(domain, monkeypatch)
    narrow = tuple(t for t in PARENT_TOOLS if t != "read_document")

    block = affordances.build(domain["project"], tools=narrow)

    assert domain["document"] in block
    assert "read_document" not in block


def test_the_two_domains_share_no_vocabulary():
    """The gate checks itself. If the two fixtures leaked a shared noun, a pass
    on both would prove nothing about generality."""
    def words(d):
        import re
        return {w for w in re.findall(r"[a-z]{4,}", (d["text"] + d["data"]).lower())}

    shared = words(KILN) & words(APIARY)
    # "measured", "table" and "harvest"/"shrinkage" headers are the sentence
    # frame, not the subject. Nothing domain-bearing may be in here.
    assert shared <= {"measured", "table", "second", "note"}, shared
