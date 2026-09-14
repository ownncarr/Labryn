"""A paper URL has to be reachable. It was not reachable by any route at all.

"Here is a link to a paper, reproduce it" was impossible, and nothing said so:

  * `fetch_source` refuses whatever does not parse into rows, and a paper has
    no rows;
  * `fetch_api` -- whose own description is "stores the bytes with their
    provenance; it does not parse them" -- refused any content type outside
    `_TYPE_SUFFIX`, which lists only data formats. It refused bytes for not
    parsing, in the one capability that promises not to parse;
  * `open_page` / `read_page` read HTML;
  * `read_document` reads a file already on disk, and nothing could put one
    there.

So a `200 application/pdf` got "that link doesn't say what kind of file it is"
from both acquisition doors. Fixed at the root -- `_safe_name`, which both doors
call -- so one change opened both, and the naming is DERIVED from
`extract.SUPPORTED_SUFFIXES` rather than a second hand-written list.
"""
import pytest

from app.engines import acquire
from app.engines.extract import SUPPORTED_SUFFIXES


# ---------------------------------------------------------------------------
# Naming
# ---------------------------------------------------------------------------
def test_every_readable_document_kind_can_be_named():
    """DERIVED, not enumerated: a reader added to `extract` is fetchable here.

    The two lists drifting is the defect this shape avoids -- a new reader in
    `extract` that acquisition still refuses is a document Labrynn can read and
    cannot obtain.
    """
    named = set(acquire._document_suffixes())
    expected = {x for x in SUPPORTED_SUFFIXES if x not in acquire.ALLOWED_SUFFIXES}
    assert named == expected


@pytest.mark.parametrize("url,ctype,ends", [
    # A served type, and no extension anywhere in the URL. This is the common
    # shape for a journal's own PDF link and the path check alone misses it.
    ("https://journals.plos.org/plosone/article/file?id=10.1371/x&type=printable",
     "application/pdf", ".pdf"),
    # An extension and no useful type.
    ("https://cdn.aaai.org/KDD/1996/KDD96-033.pdf", "", ".pdf"),
    # The served type WINS over the path, for the reason `_safe_name` records.
    ("https://example.org/report.pdf", "text/csv", ".csv"),
    ("https://example.org/paper.docx", "", ".docx"),
    ("https://example.org/scan.png", "", ".png"),
])
def test_a_document_url_gets_a_document_name(url, ctype, ends):
    assert acquire._safe_name(url, ctype).endswith(ends)


def test_a_genuinely_unknown_type_is_still_refused():
    """NON-VACUITY. Guessing a parser is the thing this refusal exists to stop.

    Without this the change would read as "accept anything", and an
    `application/octet-stream` with no extension would land as a file no reader
    can open, named as though it could.
    """
    with pytest.raises(acquire.AcquisitionError):
        acquire._safe_name("https://example.org/thing", "application/octet-stream")


# ---------------------------------------------------------------------------
# The refusal that remains names the route
# ---------------------------------------------------------------------------
def test_a_document_refused_as_a_dataset_is_told_where_to_go():
    """`fetch_source` is the obvious door for a paper and the wrong one.

    It can only ever say no -- a paper has no rows. Saying no without naming
    the door that works leaves a true sentence and nowhere to go.
    """
    err = str(acquire._unreadable("data/paper.pdf"))
    assert "DOCUMENT" in err
    assert "fetch_api" in err and "read_document" in err
    # And it does not let the caller think a claim in the paper is a measurement.
    assert "claim" in err.lower()


def test_a_non_tabular_dataset_keeps_the_original_message():
    """NON-VACUITY for the branch above: a JSON blob is not a document.

    The World Bank's `[metadata, [rows]]` is the case that sentence was written
    for, and routing it to `read_document` would be advice that cannot work.
    """
    err = str(acquire._unreadable("data/worldbank.json"))
    assert "tabular shape" in err
    assert "fetch_api" not in err
