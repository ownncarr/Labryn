"""Human row labels: the identity they hang off, and the honesty they owe.

`store.labels_for_file` is the interface the strategy layer scores detectors
against, so every defect here becomes a precision number nobody can challenge.
The four this file exists to catch, each with its own section:

1. LABELS FOLLOWING A PATH INSTEAD OF THE CONTENT. `data.csv` re-uploaded with
   different rows inheriting the old file's judgements — the class of bug
   `dataset_nature` uses a content hash to avoid, except that here the result is
   a precision estimate computed against judgements about other rows entirely.
2. AN UNLABELLED ROW READING AS NEGATIVE. The single most common way this exact
   feature goes wrong: `labels.get(i, "normal")` manufactures a true-negative
   for every row nobody opened, and the precision that falls out of it is
   fabricated rather than merely wrong.
3. A SAMPLE LOSING ITS FRAME. 50 rows the detector already flagged give a
   precision estimate and CANNOT give recall, at any sample size. If that does
   not travel with the labels, a tournament will compute recall from them.
4. PARTIAL COVERAGE READING AS COMPLETE. 50 of 60,000 must never present as a
   finished evaluation set, and "nobody said how big the file is" must never
   present as 0 or as 100%.

The route tests drive a private one-router app, assembled the way
`test_credentials_route.py` assembles one — and on their own they prove nothing
about the PRODUCT, which is why `test_the_real_api_tree_serves_labels` reads the
real tree. That is the defect this repo has shipped repeatedly: a finished engine
with no door, green tests and a 404 on every path.
"""

import re
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import store
from app.api import labels as api_labels
from app.api import projects as P
from tests.conftest import code_text

PID = "proj-labels"

#: Two different files. Nothing about them matters except that the digests
#: differ, which is the whole point of the first section.
SHA_A = "a" * 64
SHA_B = "b" * 64


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    """A real store on a throwaway path, with one project row."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="labels", objective="find bad transactions")
    return store


@pytest.fixture()
def client(db):
    holder = APIRouter(prefix="/api")
    holder.include_router(api_labels.router)
    P.harden(holder)
    app = FastAPI()
    app.include_router(holder)
    return TestClient(app, raise_server_exceptions=False)


def _save(**over):
    body = dict(
        file_sha256=SHA_A,
        labels={0: "anomaly", 1: "normal", 2: "normal"},
        method="random",
        file_row_count=1000,
    )
    body.update(over)
    return store.save_label_sample(PID, **body)


# ---------------------------------------------------------------------------
# 1. Identity is the file's CONTENT
# ---------------------------------------------------------------------------
def test_a_rewritten_file_inherits_nothing(db):
    """Same name, same path, different bytes — and therefore no labels.

    The scenario: `txns.csv` is labelled, then re-exported with a fixed column
    and re-uploaded. Under a path key the 50 judgements would silently attach to
    rows they were never made about.
    """
    _save(file_name="txns.csv", file_sha256=SHA_A)
    rewritten = store.labels_for_file(PID, SHA_B)

    assert rewritten["samples"] == []
    assert rewritten["labels"] == {}
    assert rewritten["labelledCount"] == 0
    # And the empty answer does not present as a usable evaluation set: no
    # judgements support no supervised score, which must look different from
    # "supported, and the score came out zero".
    assert rewritten["supportsPrecision"] is False
    assert rewritten["supportsRecall"] is False
    # The original is untouched by the question having been asked.
    assert store.labels_for_file(PID, SHA_A)["labelledCount"] == 3


def test_two_workspaces_do_not_share_one_files_labels(db):
    """The same bytes in two workspaces are two sets of judgements.

    A content hash is global; a judgement is not. Someone else's call on row 7
    must not arrive in this workspace's tournament.
    """
    store.upsert_project("proj-other", name="other")
    _save()
    assert store.labels_for_file("proj-other", SHA_A)["labelledCount"] == 0


def test_the_sha_is_matched_case_insensitively(db):
    """A digest is hex; `A1B2` and `a1b2` are the same file.

    Without this, the same file labelled from two callers that format hex
    differently reads as two files and the labels never meet.
    """
    _save(file_sha256=SHA_A.upper())
    assert store.labels_for_file(PID, SHA_A)["labelledCount"] == 3


# ---------------------------------------------------------------------------
# 2. An unlabelled row is unlabelled
# ---------------------------------------------------------------------------
def test_an_unlabelled_row_is_absent_and_not_normal(db):
    """Rows 3..999 were never looked at, and the store says nothing about them."""
    _save(labels={0: "anomaly", 1: "normal", 2: "normal"}, file_row_count=1000)
    view = store.labels_for_file(PID, SHA_A)

    assert set(view["labels"]) == {0, 1, 2}
    assert 3 not in view["labels"], (
        "a row nobody judged has an opinion attached to it"
    )
    # The negatives are the two rows a person actually called normal — not the
    # 997 nobody opened.
    assert view["counts"]["normal"] == 2
    assert view["counts"]["anomaly"] == 1
    assert view["unlabelled"] == 997


def test_unsure_is_neither_a_positive_nor_a_negative(db):
    """Somebody looked and could not tell. That is evidence, and it is its own.

    Folding `unsure` into `normal` would inflate the negatives that precision is
    divided by, which moves the number in the flattering direction.
    """
    _save(labels={0: "anomaly", 1: "unsure", 2: "unsure"})
    counts = store.labels_for_file(PID, SHA_A)["counts"]
    assert counts == {"anomaly": 1, "normal": 0, "unsure": 2}
    assert "unsure" not in store.SCORABLE_VERDICTS


def test_there_is_no_verdict_meaning_not_looked_at(db):
    """The refusal names the accepted verdicts, so the caller knows what to send."""
    with pytest.raises(store.LabelError) as e:
        _save(labels={0: "unlabelled"})
    assert "anomaly" in str(e.value) and "normal" in str(e.value)


def test_two_people_disagreeing_about_a_row_is_not_resolved_by_order(db):
    """Last-writer-wins would invent an agreement nobody reached."""
    _save(labels={5: "anomaly"}, method="random")
    _save(labels={5: "normal"}, method="random")
    view = store.labels_for_file(PID, SHA_A)
    assert view["disputedRows"] == [5]
    assert 5 not in view["labels"]


# ---------------------------------------------------------------------------
# 3. How the sample was drawn travels with it
# ---------------------------------------------------------------------------
def test_a_flagged_sample_says_it_cannot_support_recall(db):
    """The one fact this whole area exists to carry.

    Labelling the rows a detector flagged gives precision on the flagged set and
    NO information about what it missed, so recall is not merely imprecise — it
    is uncomputable. The sample has to say so itself, in words, because the
    caller reading it is deciding whether to publish a recall figure.
    """
    sample = _save(method="flagged_by_detector", labels={4: "anomaly", 9: "normal"})

    assert sample["method"] == "flagged_by_detector"
    assert sample["supportsPrecision"] is True
    assert sample["supportsRecall"] is False
    assert "recall" in sample["caveat"].lower()

    view = store.labels_for_file(PID, SHA_A)
    assert view["supportsRecall"] is False
    assert view["recallBlockedBy"] == ["flagged_by_detector"]
    assert any("recall" in c.lower() for c in view["caveats"])


def test_one_narrow_sample_makes_the_merged_set_narrow(db):
    """A random batch beside a flagged batch does not rescue the flagged one.

    The merged judgements are only as general as the narrowest frame that fed
    them; a union that reported `supportsRecall` because one contributor did is
    the quiet way this becomes wrong.
    """
    _save(method="random", labels={0: "normal"})
    _save(method="flagged_by_detector", labels={7: "anomaly"})
    view = store.labels_for_file(PID, SHA_A)
    assert sorted(view["methods"]) == ["flagged_by_detector", "random"]
    assert view["supportsRecall"] is False
    assert view["supportsPrecision"] is True


def test_an_analyst_picked_sample_is_not_an_evaluation_set(db):
    """Neither score generalises from rows a person chose because they looked wrong."""
    sample = _save(method="analyst_selected", labels={3: "anomaly"})
    assert sample["supportsPrecision"] is False
    assert sample["supportsRecall"] is False
    assert "not a general-purpose evaluation set" in sample["caveat"].lower()


def test_the_method_is_required_and_the_refusal_lists_the_options(db):
    """House rule 6: a control that refuses must say what would have worked."""
    with pytest.raises(store.LabelError) as e:
        _save(method="")
    message = str(e.value)
    for name in store.SAMPLING_METHODS:
        assert name in message, f"the refusal does not offer {name}"


def test_every_method_declares_both_supports_and_a_caveat():
    """Mechanical, so a fifth method cannot arrive without its frame.

    A method missing `supportsRecall` would read as False through `.get`, and a
    method missing its caveat would render as a blank chip beside a number.
    """
    for name, spec in store.SAMPLING_METHODS.items():
        assert set(spec) == {"supportsPrecision", "supportsRecall", "meaning", "caveat"}, name
        assert isinstance(spec["supportsPrecision"], bool), name
        assert isinstance(spec["supportsRecall"], bool), name
        assert spec["meaning"].strip() and spec["caveat"].strip(), name
    # At least one of each, or the distinction the column exists for is not
    # actually being drawn by any row and the tests above are vacuous.
    assert any(not s["supportsRecall"] for s in store.SAMPLING_METHODS.values())
    assert any(s["supportsRecall"] for s in store.SAMPLING_METHODS.values())


# ---------------------------------------------------------------------------
# 4. The denominator is impossible to miss
# ---------------------------------------------------------------------------
def test_partial_coverage_reports_its_denominator(db):
    """50 of 60,000 — the fraction, the remainder, and the total, all present."""
    _save(labels={i: "normal" for i in range(50)}, file_row_count=60000)
    view = store.labels_for_file(PID, SHA_A)
    assert view["labelledCount"] == 50
    assert view["rowCount"] == 60000
    assert view["unlabelled"] == 59950
    assert view["coverage"] == pytest.approx(50 / 60000)


def test_an_unstated_row_count_is_none_and_never_zero_or_complete(db):
    """Absence is a value: "nobody said how big the file is" is its own answer.

    A 0 here would make `coverage` divide by zero or read as complete, and a
    guessed denominator (say, the labelled count) would report 100% coverage of
    a file nobody measured — which is the flattering failure, not the loud one.
    """
    _save(labels={0: "anomaly"}, file_row_count=None)
    view = store.labels_for_file(PID, SHA_A)
    assert view["rowCount"] is None
    assert view["unlabelled"] is None
    assert view["coverage"] is None
    assert view["labelledCount"] == 1


def test_two_samples_cannot_disagree_about_how_many_rows_the_file_has(db):
    """One sha256 is one set of bytes, so it is one row count.

    A second sample with a different total would silently move every coverage
    figure computed afterwards, and nothing downstream could tell which total
    it had been divided by.
    """
    _save(file_row_count=1000)
    with pytest.raises(store.LabelError) as e:
        _save(labels={4: "normal"}, file_row_count=900)
    assert "1000" in str(e.value) and "900" in str(e.value)


def test_a_row_index_past_the_end_of_the_file_is_refused(db):
    """Index 5000 of a 1000-row file means the indices and the total disagree."""
    with pytest.raises(store.LabelError) as e:
        _save(labels={5000: "anomaly"}, file_row_count=1000)
    assert "5000" in str(e.value)


def test_an_empty_batch_is_refused_rather_than_recorded_as_a_clean_sweep(db):
    """A zero-label sample reads downstream as "looked, found nothing"."""
    with pytest.raises(store.LabelError):
        _save(labels={})


# ---------------------------------------------------------------------------
# 5. Labels die with the project
# ---------------------------------------------------------------------------
def test_labels_are_destroyed_with_their_project(db):
    """The founder's rule: deleting a workspace deletes everything made with it.

    Judgements about a person's data are exactly the kind of record that must
    not outlive the workspace they were made in — the same reason the credential
    vault is destroyed by hand in `delete_project`.
    """
    _save()
    assert store.labels_for_file(PID, SHA_A)["labelledCount"] == 3

    assert store.delete_project(PID) is True

    assert store.list_label_samples(PID) == []
    assert store.labels_for_file(PID, SHA_A)["labelledCount"] == 0
    # The child rows too, not just the sample header: `labels` cascades through
    # `label_samples`, which only happens with foreign keys ON.
    with store.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0] == 0


def test_deleting_one_workspace_leaves_anothers_labels_alone(db):
    store.upsert_project("proj-keep", name="keep")
    _save()
    store.save_label_sample(
        "proj-keep", file_sha256=SHA_A, labels={0: "anomaly"}, method="random"
    )

    store.delete_project(PID)

    assert store.labels_for_file("proj-keep", SHA_A)["labelledCount"] == 1


def test_a_batch_for_a_project_that_does_not_exist_is_refused(db):
    """Otherwise it is evidence `delete_project` will never reach."""
    with pytest.raises(store.LabelError):
        store.save_label_sample(
            "no-such-project", file_sha256=SHA_A, labels={0: "anomaly"}, method="random"
        )


def test_a_sample_can_be_forgotten_on_its_own(db):
    sample = _save()
    assert store.delete_label_sample(PID, sample["id"]) is True
    assert store.labels_for_file(PID, SHA_A)["labelledCount"] == 0
    assert store.delete_label_sample(PID, sample["id"]) is False


# ---------------------------------------------------------------------------
# 6. The door
# ---------------------------------------------------------------------------
def test_the_real_api_tree_serves_labels_and_serves_them_hardened():
    """The PRODUCT, not the fixture's private app.

    Both halves in one test on purpose: a route that exists but is not behind
    `NoSourceRoute` is the leak `router.py` was rewritten to make structural, and
    a route that is hardened but never mounted is the "finished engine, no door"
    defect this repo has shipped eight times.
    """
    from app.main import app as real_app

    found = []

    def walk(routes, prefix=""):
        for route in routes:
            if isinstance(route, APIRoute):
                found.append((prefix + route.path, route.methods,
                              isinstance(route, P.NoSourceRoute)))
            elif hasattr(route, "original_router"):
                walk(route.original_router.routes,
                     prefix + (route.include_context.prefix or ""))
            elif hasattr(route, "routes"):
                walk(route.routes, prefix + getattr(route, "path", ""))

    walk(real_app.routes)
    mine = [r for r in found if r[0].endswith(("/labels", "/labels/{sample_id}"))]
    assert mine, "the labels router is not mounted on the real /api tree"

    methods = {m for _, ms, _ in mine for m in ms} - {"HEAD", "OPTIONS"}
    assert methods == {"GET", "POST", "DELETE"}
    assert all(hardened for _, _, hardened in mine), (
        f"a labels route is served raw: {[p for p, _, h in mine if not h]}"
    )


def test_the_route_round_trips_a_sample_with_its_frame_and_denominator(client):
    """One POST, and the response already says what the labels are worth."""
    posted = client.post(
        f"/api/projects/{PID}/labels",
        json={
            "fileSha256": SHA_A,
            "fileName": "txns.csv",
            "method": "flagged_by_detector",
            "rowCount": 60000,
            "labelledBy": "asha",
            "labels": {"4": "anomaly", "9": "normal"},
        },
    )
    assert posted.status_code == 200, posted.text
    body = posted.json()
    assert body["sample"]["supportsRecall"] is False
    assert body["file"]["rowCount"] == 60000
    assert body["file"]["unlabelled"] == 59998
    # The vocabulary rides along, so a panel renders the real methods rather
    # than a copy of this list that drifts — and it does NOT overwrite the
    # file's own record of which methods drew these labels.
    assert set(body["samplingMethods"]) == set(store.SAMPLING_METHODS)
    assert body["file"]["methods"] == ["flagged_by_detector"]
    assert body["verdicts"] == list(store.VERDICTS)

    got = client.get(f"/api/projects/{PID}/labels", params={"fileSha256": SHA_A})
    assert got.status_code == 200
    assert got.json()["labels"] == {"4": "anomaly", "9": "normal"}


def test_the_route_refuses_an_unknown_method_by_naming_the_real_ones(client):
    r = client.post(
        f"/api/projects/{PID}/labels",
        json={"fileSha256": SHA_A, "method": "vibes", "labels": {"1": "anomaly"}},
    )
    assert r.status_code == 400
    for name in store.SAMPLING_METHODS:
        assert name in r.json()["detail"]


def test_the_route_publishes_only_the_methods_the_store_will_accept(client):
    """A form that offers an option the writer refuses is a refusal that offers
    itself — the thing house rule 6 forbids. Derived, so it cannot drift."""
    listing = client.get(f"/api/projects/{PID}/labels").json()
    assert set(listing["samplingMethods"]) == set(store.SAMPLING_METHODS)
    assert listing["verdicts"] == list(store.VERDICTS)
    assert listing["samples"] == []
    # Every offered method arrives with what it can and cannot support, so the
    # form cannot present `flagged_by_detector` as an ordinary choice.
    assert listing["samplingMethods"]["flagged_by_detector"]["supportsRecall"] is False


def test_an_unknown_project_is_a_404_on_every_label_route(client):
    assert client.get("/api/projects/nope/labels").status_code == 404
    assert client.post("/api/projects/nope/labels", json={}).status_code == 404
    assert client.delete("/api/projects/nope/labels/lbl-1").status_code == 404


def test_deleting_a_sample_that_is_not_there_is_a_404_not_a_quiet_200(client):
    """A 200 reads as "those labels are gone" for a sample still feeding a
    tournament, which is the one wrong answer this operation must not give."""
    r = client.delete(f"/api/projects/{PID}/labels/lbl-nothing")
    assert r.status_code == 404
    assert "labels" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 7. The counts that orient a reader
# ---------------------------------------------------------------------------
def test_the_router_docstring_count_matches_the_routers_actually_mounted():
    """`router.py` states its own router count in prose; prose drifts.

    `test_api_surface_counts.py` pins that number to the README's. This pins it
    to the FILE ITSELF, so mounting a router without bumping the sentence fails
    here even if the README is mid-edit — which is the state the file is in
    while several people are adding routers at once.
    """
    # THE TABLE RAN OUT AND THE FAILURE MESSAGE LIED ABOUT IT. This stopped at
    # `fourteen`. The docstring moved to "Seventeen" when three routers were
    # mounted, `words.get` returned None, and the assertion reported
    # "router.py says 'Seventeen' routers and mounts 17" -- a count mismatch,
    # about two numbers that are the same number. Whoever read that would have
    # gone looking at the routers.
    #
    # So the lookup reaches further than anyone is likely to mount, AND an
    # unknown word is now its own failure with its own sentence. A check whose
    # message names the wrong cause is worse than one that fails silently: it
    # spends the reader's attention in the wrong file.
    words = {
        "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
        "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
        "nineteen": 19, "twenty": 20, "twentyone": 21, "twentytwo": 22,
    }
    src = Path(store.__file__).resolve().parents[1] / "app" / "api" / "router.py"
    text = src.read_text(encoding="utf-8")
    stated = re.search(r"(\w+) routers now", text)
    assert stated, "router.py's docstring no longer states a router count"
    mounted = len(re.findall(r"api_router\.include_router\(", code_text(text)))

    word = stated.group(1).lower()
    assert word in words, (
        f"router.py says {stated.group(1)!r} routers and this test cannot read "
        f"that word -- the lookup here stops at {max(words, key=words.get)!r}. "
        f"The tree mounts {mounted}. Extend the table; the count may well be right."
    )
    assert words[word] == mounted, (
        f"router.py says {stated.group(1)!r} routers and mounts {mounted}"
    )
