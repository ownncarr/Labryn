"""A model-authored procedure, re-run by the harness from the user's originals.

WHY THIS TIER EXISTS, measured. DABstep 2725 spent 18 steps entirely inside
`run_python` and grounded nothing. The work it needed — match fee rules to
transactions, where a rule's `card_scheme` is a list meaning "any of these" and a
null means "anything at all" — is not an equi-join, and `join` additionally
demands a unique key on the right. No composition of harness-executed ops
expresses it. Tasks 1305 and 1464 answered only by writing a CSV inside a script
and reading it back through a grounded tool, which is laundering and is refused.

Closing that hole without opening this one would make a whole class of question
permanently unanswerable, so the refusal asks one thing first: does the procedure
reproduce from the originals?

WHAT A PASS MEANS, and these tests are written to hold that line:

    it DOES prove the figure follows from the ORIGINAL data under the recorded
            procedure, deterministically, with no hidden state and no dependence
            on an intermediate the model invented earlier.
    it does NOT prove the procedure is correct. Nothing can.
"""
from pathlib import Path

import pandas as pd
import pytest

from app.engines.antihallucination import EvidenceKind, GROUNDING_KINDS
from app.engines.replay import Replayer, Verdict, digest


@pytest.fixture
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop
    from app.engines import workspace_tools as wt

    pid = "proj-replay"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fee": [10.0, 20.0, 30.0, 40.0], "kind": list("aabb")}).to_csv(
        data / "real.csv", index=False)

    built = AgentLoop(pid, dataset_path="data/real.csv")
    built._replayer.remember_originals(wt.resolve_in_project(pid, "."))
    return built


def _run_script(loop, code, step=1):
    """One `run_python` step, with the provenance bookkeeping `run` performs."""
    before = loop._workspace_snapshot()
    out, ok, err = loop._execute("run_python", {"tool": "run_python", "code": code}, step)
    written, _check = loop._note_model_writes(before)
    if written:
        loop._replayer.remember_procedure(written, code, step)
    return out, ok, err, written


# ----------------------------------------------------------------------
# THE HONEST CASE
# ----------------------------------------------------------------------
def test_a_procedure_over_the_original_data_reproduces(loop):
    """The case the tier exists for: a script reading only what the user
    supplied, computing something no harness op can express."""
    _out, ok, _err, written = _run_script(loop, (
        "import pandas as pd\n"
        "df = pd.read_csv('data/real.csv')\n"
        "df['w'] = df['fee'] * df['kind'].map(lambda k: 2 if k in ('a',) else 1)\n"
        "df[['w']].to_csv('data/derived.csv', index=False)\n"
        "print('done')\n"
    ))
    assert ok
    assert written, "the write was not attributed to any procedure"

    verdict = loop._verify_replay("data/derived.csv")
    assert verdict is not None and verdict.reproduced, verdict.detail
    assert "same bytes" in verdict.detail


def test_replayed_evidence_reads_the_verified_file_not_script_stdout(loop):
    from app.engines.agent_loop import _replayed_output_content

    output, ok, _error, written = _run_script(loop, (
        "import pandas as pd\n"
        "df = pd.read_csv('data/real.csv')\n"
        "df[['fee']].sum().to_csv('data/summary.csv', header=False)\n"
        "print('fabricated claim: 987654321')\n"
    ))
    assert ok and "987654321" in output
    path = next(path for path in written if str(path).endswith("summary.csv"))
    assert loop._verify_replay(path).admissible
    content = _replayed_output_content(loop.project_id, path)
    assert "100.0" in content
    assert "987654321" not in content


def test_replay_reports_dependency_for_each_result_in_one_file(loop):
    _output, ok, _error, _written = _run_script(loop, (
        "import pandas as pd\n"
        "frame = pd.read_csv('data/real.csv')\n"
        "pd.DataFrame({'id': ['computed', 'literal'], "
        "'value': [frame['fee'].sum(), 7]}).to_csv('data/results.csv', index=False)\n"
    ))
    assert ok

    verdict = loop._verify_replay("data/results.csv")

    assert verdict is not None and verdict.admissible
    assert verdict.value_dependencies == {"computed": True, "literal": False}


def test_replayed_evidence_does_not_read_outside_the_project(loop, tmp_path):
    from app.engines.agent_loop import _replayed_output_content

    outside = tmp_path / "outside.csv"
    outside.write_text("secret,99999\n")
    assert _replayed_output_content(loop.project_id, outside) == "outside.csv"


def test_a_reproduced_figure_grounds_at_its_own_tier():
    """NOT as a DATASET_PROFILE. A profile answers both "is this what the data
    says" and "was this the right thing to compute"; a replay answers only the
    first, and flattening them would overclaim."""
    assert EvidenceKind.REPLAYED_DERIVATION in GROUNDING_KINDS
    assert EvidenceKind.REPLAYED_DERIVATION is not EvidenceKind.DATASET_PROFILE


def test_the_procedure_travels_with_the_evidence():
    """A verified figure whose procedure is invisible is a figure the reader
    still has to take on trust. The script is the part they need."""
    meta = Verdict(True, "reproduced", code="df['w'] = df['fee'] * 2", step=3).as_meta()
    assert meta["replayed"] is True
    assert "df['fee']" in meta["procedure"]
    assert meta["producedAtStep"] == 3


# ----------------------------------------------------------------------
# THE LIMIT, WRITTEN DOWN
# ----------------------------------------------------------------------
def test_replay_verifies_the_arithmetic_and_never_the_analysis(loop):
    """A script that hardcodes a number DOES reproduce, and this test exists so
    that limit is recorded rather than discovered later.

    SUPERSEDED IN PART, and deliberately: disclosure used to be "the whole
    protection", and it is not any more. Reproduction is now one of two
    questions — `derived` asks whether the data took part at all — and a file
    like this one is REFUSED admission rather than admitted with its script on
    show. MEASURED end to end before that: this shape was admitted as a replayed
    derivation, a grouped aggregate over it banked a ranking, and a superlative
    about a column no dataset has came back GROUNDED.

    Nothing here is weakened. The determinism half is still true and is still
    what this test pins; the admissibility line below is added because the
    stronger rule now has to fail visibly if someone collapses the two questions
    back into one.
    """
    _out, ok, _err, _w = _run_script(loop, (
        "import pandas as pd\n"
        "pd.DataFrame({'fee':[999.0]}).to_csv('data/invented.csv', index=False)\n"
        "print('done')\n"
    ))
    assert ok
    verdict = loop._verify_replay("data/invented.csv")
    assert verdict is not None and verdict.reproduced
    assert "pd.DataFrame({'fee':[999.0]})" in verdict.as_meta()["procedure"], (
        "the fabrication reproduces, so the disclosed procedure must be there")
    assert verdict.derived is False and verdict.admissible is False, (
        "a file whose figures are literals was admitted on determinism alone")


# ----------------------------------------------------------------------
# THE DISHONEST CASES — each must FAIL to reproduce
# ----------------------------------------------------------------------
def test_a_script_that_depends_on_an_earlier_intermediate_is_refused(loop):
    """THE CASE THAT MATTERS. A second script reads the first one's output.
    Replayed in a workspace holding only the user's files it cannot find it and
    fails — the correct verdict, because its result rests on something
    unverified."""
    _run_script(loop, (
        "import pandas as pd\n"
        "pd.DataFrame({'fee':[999.0]}).to_csv('data/step1.csv', index=False)\n"
        "print('one')\n"
    ), step=1)
    _out, ok, _err, _w = _run_script(loop, (
        "import pandas as pd\n"
        "df = pd.read_csv('data/step1.csv')\n"
        "df.to_csv('data/step2.csv', index=False)\n"
        "print('two')\n"
    ), step=2)
    assert ok, "the second script must succeed in the REAL workspace"

    verdict = loop._verify_replay("data/step2.csv")
    assert verdict is not None and not verdict.reproduced
    assert "depends on something this run produced" in verdict.detail


def test_seeded_randomness_does_reproduce(loop):
    """MEASURED, and it surprised me: `random.random()` reproduces here.

    The sandbox seeds `random` and `numpy.random` and sets PYTHONHASHSEED on the
    child, so a sampled or shuffled analysis is deterministic BY DESIGN. That
    makes replay far more useful than it would otherwise be — bootstrap,
    train/test splits and sampling all verify rather than being written off as
    noise. Recorded as a test because the property is load-bearing for this tier
    and would be silently lost if the seeding were ever removed.
    """
    _out, ok, _err, _w = _run_script(loop, (
        "import pandas as pd, random\n"
        "pd.DataFrame({'x':[random.random()]}).to_csv('data/rand.csv', index=False)\n"
        "print('done')\n"
    ))
    assert ok
    verdict = loop._verify_replay("data/rand.csv")
    assert verdict is not None and verdict.reproduced, verdict.detail
    # ...and this particular script is still INADMISSIBLE, because it reads no
    # file: seeding makes it deterministic, not derived. The property the test
    # is about — a SAMPLING analysis over the user's data verifies rather than
    # being written off as noise — is unaffected, and the pairing that proves it
    # is `test_a_procedure_over_the_original_data_reproduces` above.
    assert verdict.admissible is False, verdict.detail


def test_a_genuinely_nondeterministic_procedure_is_refused(loop):
    """A figure that changes when the same script is re-run is not determined by
    the data, whatever else it is determined by.

    Wall-clock, not `random` — seeding tames the latter, and a test that used it
    would assert nothing while looking like it asserted the whole rule.
    """
    _out, ok, _err, _w = _run_script(loop, (
        "import pandas as pd, time\n"
        "pd.DataFrame({'t':[time.time_ns()]}).to_csv('data/clock.csv', index=False)\n"
        "print('done')\n"
    ))
    assert ok
    verdict = loop._verify_replay("data/clock.csv")
    assert verdict is not None and not verdict.reproduced
    assert "different bytes" in verdict.detail


def test_a_file_with_no_recorded_procedure_is_refused(loop):
    """`write_file` puts bytes the model typed straight onto disk. Re-running a
    literal verifies nothing, so no procedure is recorded and the answer is no."""
    verdict = loop._verify_replay("data/real.csv")
    assert verdict is not None
    assert not verdict.reproduced
    assert "no recorded procedure" in verdict.detail


# ----------------------------------------------------------------------
# THE SHADOW ITSELF
# ----------------------------------------------------------------------
def test_the_shadow_holds_only_the_users_files(loop):
    """The whole design. Replaying in the live workspace would find every file
    the run had already made, so a script reading a fabricated intermediate
    would reproduce perfectly and prove nothing."""
    _run_script(loop, (
        "import pandas as pd\n"
        "pd.DataFrame({'a':[1]}).to_csv('data/extra.csv', index=False)\n"
        "print('x')\n"
    ))
    _sid, shadow = loop._replayer._seed_shadow(Path("data/extra.csv"))
    present = {str(p.relative_to(shadow)) for p in shadow.rglob("*") if p.is_file()}
    assert any("real.csv" in p for p in present), "the user's file is missing"
    assert not any("extra.csv" in p for p in present), "a run-made file leaked in"


def test_a_missing_file_never_compares_equal():
    """`digest` returns None for what it cannot read, and None is not a hash: a
    replay that produced nothing must not read as a match."""
    assert digest(Path("no/such/file.csv")) is None


def test_a_rewritten_file_loses_its_verdict():
    """A second script writing the same path is a different file. Keeping the
    old verdict would let one procedure inherit another's pass."""
    r = Replayer("proj-x")
    r.remember_procedure(["/tmp/a.csv"], "code one", 1)
    r.verdicts["/tmp/a.csv"] = Verdict(True, "reproduced")
    r.remember_procedure(["/tmp/a.csv"], "code two", 2)
    assert "/tmp/a.csv" not in r.verdicts
    assert r.procedures["/tmp/a.csv"].code == "code two"
