"""A publisher that labels nothing is common, not exotic.

`_safe_name` decided from the URL path and the served content type and refused
when neither was informative. UCI -- the canonical host for benchmark datasets,
cited by a large share of every ML paper ever written -- serves `adult.data`
with NO content type under an extension nothing recognises. So one of the most
reproduced datasets in the field was unobtainable, and the refusal read like a
statement about the link rather than about Labrynn.

Measured: a run read Kohavi 1996 correctly, pulled its claimed accuracies
(C4.5 81.91%, Naive-Bayes 81.69%, NBTree 84.47%) straight out of the paper, and
then failed three times over to fetch the data it had just identified.

The bytes were already in hand and already discarded -- `probe` streams
PROBE_BYTES and reads only the headers. A path is a guess about the content, a
content type is the server's claim about it, and the content is the content.
"""
import pytest

from app.engines.acquire import AcquisitionError, _safe_name, sniff_suffix


# ---------------------------------------------------------------------------
# It identifies what it should
# ---------------------------------------------------------------------------
ADULT = (
    b"39, State-gov, 77516, Bachelors, 13, Never-married, Adm-clerical\n"
    b"50, Self-emp-not-inc, 83311, Bachelors, 13, Married-civ-spouse, Exec\n"
    b"38, Private, 215646, HS-grad, 9, Divorced, Handlers-cleaners\n"
    b"53, Private, 234721, 11th, 7, Married-civ-spouse, Handlers-cleaners\n"
)


@pytest.mark.parametrize("sample,expected", [
    (ADULT, ".csv"),
    (b"a\tb\tc\n1\t2\t3\n4\t5\t6\n7\t8\t9\n", ".tsv"),
    (b"x;y\n1;2\n3;4\n5;6\n", ".csv"),
    (b'[{"a": 1}, {"a": 2}]', ".json"),
    (b'{\n  "a": 1\n}', ".json"),
    (b'{"a":1}\n{"a":2}\n{"a":3}\n', ".jsonl"),
    (b"PAR1\x00\x01whatever follows", ".parquet"),
])
def test_the_bytes_say_what_they_are(sample, expected):
    assert sniff_suffix(sample) == expected


def test_a_truncated_last_line_does_not_defeat_it():
    """A 2 KB probe ends mid-line by construction.

    That partial line carries fewer delimiters than a real one, which reads as
    inconsistency -- so without dropping it, every sniff of a real probe sample
    would refuse a perfectly good CSV.
    """
    assert sniff_suffix(ADULT + b"41, Private, 1234") == ".csv"


# ---------------------------------------------------------------------------
# And refuses what it should. Guessing a parser is worse than refusing:
# the wrong parser SUCCEEDS, and reports a row count.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("sample,why", [
    (b"", "nothing to look at"),
    (b"   \n  \n", "whitespace only"),
    (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "binary that is not parquet"),
    (b"This is prose, with one comma.\nThis line has none\nNor this one\n",
     "one comma in one line is not a column"),
    (b"a,b;c\td\n1,2;3\t4\n5,6;7\t8\n", "three delimiters agree, so none identifies it"),
    (b"onecolumn\nvalue\nvalue\n", "a single column is not detectable and must not be guessed"),
])
def test_it_refuses_rather_than_guess(sample, why):
    assert sniff_suffix(sample) == "", why


# ---------------------------------------------------------------------------
# Wired into naming, in the right order of authority
# ---------------------------------------------------------------------------
def test_an_unlabelled_url_is_named_from_its_bytes():
    """The case that failed three times in a real run."""
    name = _safe_name(
        "https://archive.ics.uci.edu/ml/machine-learning-databases/adult/adult.data",
        "", sample=ADULT)
    assert name == "adult.csv"


def test_the_served_type_still_outranks_the_bytes():
    """`_safe_name` records why: a served type beats a path, and it beats a
    sniff for the same reason -- the server is stating what it sent."""
    assert _safe_name("https://x.org/thing", "text/tab-separated-values",
                      sample=ADULT).endswith(".tsv")


def test_a_known_extension_still_wins_before_anything_is_read():
    assert _safe_name("https://x.org/real.csv", "", sample=b"PAR1") == "real.csv"


def test_unidentifiable_by_every_route_is_still_refused():
    """NON-VACUITY for the whole change, and the reason the sniffer refuses
    ties: nothing may be named on a guess."""
    with pytest.raises(AcquisitionError) as e:
        _safe_name("https://x.org/thing", "application/octet-stream",
                   sample=b"\x00\x01\x02\x03")
    # The sentence says all three routes were tried, so a reader knows the
    # refusal is about the file and not about a missing feature.
    assert "first bytes" in str(e.value)


def test_no_sample_behaves_exactly_as_before():
    """Every existing caller passes no sample; none of them may change."""
    with pytest.raises(AcquisitionError):
        _safe_name("https://x.org/thing", "")
