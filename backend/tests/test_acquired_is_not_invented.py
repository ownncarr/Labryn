"""A dataset fetched mid-run is the user's data, not something the run invented.

This is the whole of paper reproduction, as a property. A reproduction has no
dataset at step 0 by construction: the agent reads the paper, works out which
dataset the authors used, fetches it, applies the paper's method, and the
statistics that come out ARE the reproduction. Every one of them is a
derivation, so if a derivation from a fetched file cannot be certified, nothing
a reproduction produces can ever be reported.

`originals` is a snapshot taken before the first step, which is the right
definition of "the user's own uploads" and the wrong definition of "data this
run did not make up". Measured on Gorman et al. 2014 before the fix: the
dataset was fetched correctly through `fetch_source` and grounded, and then
three separate derived tables were each refused as model-authored, because the
one input they all read was missing from the replay shadow.
"""
import json

import pytest

from app.engines.replay import Replayer


def _acquire(root, name="penguins_raw.csv", body="a,b\n1,2\n"):
    """Write a file the way the acquisition layer does: bytes plus a record."""
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / name).write_text(body, encoding="utf-8")
    record = data / ".provenance.json"
    entries = {}
    if record.is_file():
        entries = json.loads(record.read_text(encoding="utf-8"))
    entries[name] = {
        "url": f"https://example.org/{name}",
        "sha256": "0" * 64,
        "sizeBytes": len(body),
        "licence": "",
    }
    record.write_text(json.dumps(entries), encoding="utf-8")


def test_a_fetched_dataset_is_seeded_into_the_replay(temp_workspace):
    """The shadow has to contain the input, or the script cannot run at all."""
    r = Replayer("proj-acq")
    _acquire(r._project_root())

    assert r.originals == {}, "nothing was uploaded before the run"
    assert "data/penguins_raw.csv" in r.seeded_files()


def test_an_upload_still_wins_its_own_name(temp_workspace):
    """A re-download to the same name must not displace the user's own file.

    An upload is the more direct claim on "this is the user's data"; a fetch
    that lands on the same name is the weaker one.
    """
    r = Replayer("proj-acq2")
    root = r._project_root()
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "d.csv").write_text("uploaded\n", encoding="utf-8")
    r.remember_originals(root)
    before = next(v for k, v in r.originals.items() if "d.csv" in k)

    _acquire(root, name="d.csv", body="downloaded-over-the-top\n")

    seeded = r.seeded_files()
    matches = [v for k, v in seeded.items() if "d.csv" in k]
    assert matches == [before], (
        "the upload's digest is the only one seeded for that name: " + str(seeded))


def test_nothing_acquired_means_nothing_extra_seeded(temp_workspace):
    """The ordinary run is unchanged: no record, no additions.

    Non-vacuity for the test above — if `seeded_files` returned something here
    it would be inventing a seed rather than reading one.
    """
    r = Replayer("proj-acq3")
    root = r._project_root()
    (root / "own.csv").write_text("x\n", encoding="utf-8")
    r.remember_originals(root)

    assert r.seeded_files() == r.originals


def test_a_malformed_record_does_not_take_the_replay_down(temp_workspace):
    """This runs inside a provenance decision; a crash here refuses a real file."""
    r = Replayer("proj-acq4")
    data = r._project_root() / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / ".provenance.json").write_text("{not json", encoding="utf-8")

    assert r.seeded_files() == r.originals


def test_a_recorded_file_that_is_gone_is_not_seeded(temp_workspace):
    """The record says it was fetched; the disk is what decides if it is there.

    Seeding a name with no bytes behind it would make `shutil.copy2` raise
    inside the shadow build, which fails the replay of an unrelated file.
    """
    r = Replayer("proj-acq5")
    data = r._project_root() / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / ".provenance.json").write_text(
        json.dumps({"vanished.csv": {"url": "https://example.org/v.csv"}}),
        encoding="utf-8")

    assert "data/vanished.csv" not in r.seeded_files()
