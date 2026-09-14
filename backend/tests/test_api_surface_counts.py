"""The numbers `app/api/README.md` quotes, read off the live app.

That README opens with a count of routers and operations, as orientation. It
said "Six routers... 52 operations on /api" while the tree served NINE routers
and 58 operations — the resources, credentials and graph routers had all landed
since it was written.

A count in prose that nothing checks is the same defect as any other fact
stated twice: it drifts, and it drifts silently. This one drifts in the
direction that wastes a reader's time most, because someone counting routers to
find where to add theirs will stop at the wrong place.

No test in this suite read a README before this one (`grep -rn README tests/`
found nothing), so every doc number in the project was unfalsifiable. This
covers the four that are load-bearing for orientation.
"""

import re
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[1] / "app" / "api"
README = API_DIR / "README.md"
_METHODS = ("get", "post", "put", "patch", "delete")


@pytest.fixture(scope="module")
def surface():
    from app.main import app

    paths = app.openapi()["paths"]

    def ops(prefix):
        return sum(
            len([m for m in paths[p] if m in _METHODS])
            for p in paths
            if p.startswith(prefix)
        )

    src = (API_DIR / "router.py").read_text(encoding="utf-8")
    return {
        "routers": len(re.findall(r"api_router\.include_router\(", src)),
        "api_ops": ops("/api"),
        "v1_ops": ops("/v1"),
        "loose": sorted(p for p in paths if not p.startswith(("/api", "/v1"))),
    }


_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}


def _num(word: str) -> int:
    """The number a README word states. RAISES on a word it does not know.

    It used to return -1 there, which every caller compared against a real
    count and reported as "the README's count is stale". When a thirteenth
    router landed and the README correctly said "Thirteen", the list stopped at
    "twelve" and the failure read as a stale document rather than a test that
    could not count that high -- sending the reader to fix the thing that was
    already right.
    """
    word = word.lower()
    if word in _WORDS:
        return _WORDS[word]
    if word.isdigit():
        return int(word)
    raise AssertionError(
        f"this test cannot read the number word {word!r} -- the README is not "
        f"necessarily wrong. Add it to _WORDS (known: {sorted(_WORDS)})."
    )


def _stated(pattern: str) -> int:
    head = README.read_text(encoding="utf-8")[:1200]
    found = re.search(pattern, head, re.I)
    assert found, f"the README no longer states {pattern!r} in its opening"
    return _num(found.group(1))


def test_the_router_count_is_the_one_the_readme_states(surface):
    assert _stated(r"(\w+) routers under `/api`") == surface["routers"], (
        f"the README's router count is stale; the tree includes "
        f"{surface['routers']} routers under /api"
    )


def test_the_operation_counts_are_the_ones_the_readme_states(surface):
    assert _stated(r"(\d+) operations on `/api`") == surface["api_ops"], (
        f"the README's /api operation count is stale; the app serves "
        f"{surface['api_ops']}"
    )
    assert _stated(r"(\d+) on `/v1`") == surface["v1_ops"], (
        f"the README's /v1 operation count is stale; the app serves "
        f"{surface['v1_ops']}"
    )


def test_the_two_loose_routes_are_still_the_two_named(surface):
    """`/health` and `/` hang off the app rather than the router, so they are
    outside `harden()` — which is exactly why the README names them, and why a
    third one appearing must not go unremarked."""
    assert surface["loose"] == ["/", "/health"], (
        f"the routes outside the guarded tree are now {surface['loose']}; a new "
        f"one is unhardened and the README does not mention it"
    )


def test_the_readme_count_is_not_the_only_copy_of_it():
    """`router.py`'s own docstring quotes the router count too ("Nine routers
    now, nine chances to forget"). Two copies of one number, so this pins them
    to each other — the alternative is fixing one and leaving the other."""
    doc = (API_DIR / "router.py").read_text(encoding="utf-8")[:1500]
    found = re.search(r"(\w+) routers", doc, re.I)
    assert found, "router.py's docstring no longer states a router count"
    # Read off the README rather than written here. A literal in this line was
    # a THIRD copy of the same number, so mounting a router meant editing three
    # files and the test was the one you found last.
    stated = _stated(r"(\w+) routers under `/api`")
    assert _num(found.group(1)) == stated, (
        f"router.py says {found.group(1)!r} routers and the README says {stated}"
    )
