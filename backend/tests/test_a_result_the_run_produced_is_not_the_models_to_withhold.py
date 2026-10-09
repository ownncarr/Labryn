"""A run that ends without reporting an answer delivers the output it wrote.

THE HOLE, and it is NOT a missing check. `_abstained_on_a_measurement` already
catches "I computed something and then reported no answer", already reads
`_unread_output`, and already names the file in its refusal. Driven through the
real loop at the working tree, it fires exactly as written.

    step 0 run_python ok=True produced=['shops.txt']
    _abstained_on_a_measurement -> "REFUSED. You computed something and then
        reported no answer ... step 0 (run_python) wrote shops.txt and nothing
        has read it back"
    _abstention_bounced: True
    final answer: 'Not Applicable'        <- the model did not comply
    shops.txt on disk: the answer

**The harness's only lever is asking the model again, and it has one bounce.**
When the ask fails the result is discarded in silence — and when the run ends
for a reason that is not the model's choice at all (the step ceiling, the token
budget, a provider dropping out) there is no ask to fail: the artifact is simply
lost with the process.

So this is not another gate. It is the harness doing the delivery itself, on the
way out. If the model only abstained, the produced artifact is shown first: the
user should not have to read a false "I could not determine" before the output
Labrynn actually produced.

WHAT THIS FILE KILLS
--------------------
*Mutant 1:* attach on any run holding an unread file. That fires on every log,
plot and scratch file a successful run leaves behind. Killed by
`test_a_run_that_answered_is_never_appended_to`.

*Mutant 2:* attach only when the model chose to abstain. Two of the measured
instances ended at a CEILING holding the figure, where the model never got to
choose. Killed by `test_a_run_cut_off_at_the_ceiling_still_delivers_what_it_wrote`.

*Mutant 3:* treat the attachment as a certified answer. It is not — it is an
artifact the run produced and did not interpret. The run must stay uncertified
and keep its stop reason. Killed by
`test_the_attachment_does_not_promote_the_run`.

*Mutant 4:* decide what to attach from the file extension. That is the last
round's suffix gate restated, and it refused a correct answer for being a
`.txt`. The rule here is content and size, never a name. Killed by
`test_what_is_attached_is_decided_by_content_not_by_suffix`.

*Mutant 5:* learn one domain. Everything below runs twice over vocabularies
that share no nouns — a retail shop list and a hospital equipment register —
and the second domain never mentions a file type, a column or a word the first
one used.

THE DATA IS SYNTHETIC AND BUILT HERE.
"""
import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.llm import CompletionResult


class _ScriptedLLM:
    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


# ===========================================================================
# TWO DOMAINS THAT SHARE NO VOCABULARY
# ===========================================================================
#
# Same operation, different nouns: a script computes a set the question asked
# for, writes it to a file, and the run then ends without saying it.
class _Domain:
    def __init__(self, pid, frame, source, objective, script, artifact, expected):
        self.pid, self.frame, self.source = pid, frame, source
        self.objective, self.script = objective, script
        self.artifact, self.expected = artifact, expected

    def stage(self, root):
        d = root / self.pid / "data"
        d.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(self.frame).to_csv(d / self.source, index=False)
        return f"data/{self.source}"


RETAIL = _Domain(
    pid="deliver-retail",
    frame={"shop": ["kettle lane", "bright side", "kettle lane", "pier six"],
           "takings": [120.5, 90.0, 33.25, 410.0]},
    source="takings.csv",
    objective="list the distinct shops that appear in the takings export",
    script=(
        "import pandas as pd\n"
        "rows = pd.read_csv('data/takings.csv')\n"
        "names = sorted(set(rows['shop']))\n"
        "open('shop_list.txt', 'w').write(', '.join(names))\n"
        "print('Wrote', len(names), 'names to shop_list.txt')\n"
    ),
    artifact="shop_list.txt",
    expected="bright side, kettle lane, pier six",
)

WARD = _Domain(
    pid="deliver-ward",
    frame={"device": ["pump 4", "monitor 2", "pump 4", "warmer 1"],
           "hours_since_service": [900, 120, 40, 1400]},
    source="register.csv",
    objective="which devices appear in the equipment register more than once",
    script=(
        "import pandas as pd\n"
        "rows = pd.read_csv('data/register.csv')\n"
        "counts = rows['device'].value_counts()\n"
        "repeats = sorted(counts[counts > 1].index)\n"
        "open('repeat_devices.md', 'w').write('; '.join(repeats))\n"
        "print('Found', len(repeats), 'and stored them')\n"
    ),
    artifact="repeat_devices.md",
    expected="pump 4",
)

DOMAINS = [RETAIL, WARD]
IDS = ["retail", "ward"]


def _run(domain, root, monkeypatch, actions, **kw):
    source = domain.stage(root)
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(domain.pid, save_pipeline=False, dataset_path=source, **kw)
    return loop, loop.run(domain.objective, source), llm


def _compute(domain):
    return {"thought": "work it out", "tool": "run_python", "code": domain.script}


def _abstain(text="Not Applicable"):
    return {"thought": "give up", "tool": "finish", "answer": text, "unanswerable": True}


# ===========================================================================
# THE MEASURED SHAPE — it must deliver
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_run_that_computed_the_answer_and_abstained_delivers_it_anyway(
    domain, temp_workspace, monkeypatch,
):
    """The run wrote the answer to a file, never read it back, and said it had
    none. The harness delivers the file's contents, labelled as an artifact."""
    loop, result, _ = _run(domain, temp_workspace, monkeypatch,
                           [_compute(domain)] + [_abstain()] * 5, max_steps=8)

    # PRECONDITION, not an assumption: the file really was written and unread.
    assert [f for _, files in loop._unread_output(result.steps) for f in files] == [
        domain.artifact], [(s.tool, s.produced) for s in result.steps]

    answer = result.answer or ""
    assert domain.expected in answer, answer
    assert domain.artifact in answer
    # THE ARTIFACT COMES FIRST. The user asked Labrynn for work, not for the
    # model's failed abstention to be the lead sentence.
    assert answer.startswith("Labrynn produced output"), answer
    assert "Model reply that did not use this output" in answer
    assert answer.rstrip().endswith("Not Applicable")


# ===========================================================================
# MUTANT 2 — the ceiling, where there is no model to ask
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_run_cut_off_at_the_ceiling_still_delivers_what_it_wrote(
    domain, temp_workspace, monkeypatch,
):
    """Two of the measured instances died at a ceiling holding the figure. A
    rule keyed on the model choosing to abstain cannot see them."""
    loop, result, _ = _run(domain, temp_workspace, monkeypatch,
                           [_compute(domain)] * 6, max_steps=2)

    assert result.stopped_reason and "finished" not in result.stopped_reason
    assert domain.expected in (result.answer or ""), (
        result.stopped_reason, result.answer)


# ===========================================================================
# MUTANT 1 — the control: a run that ANSWERED is untouched
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_a_run_that_answered_is_never_appended_to(domain, temp_workspace, monkeypatch):
    """THE CONTROL that keeps this away from every log and plot on disk. The
    run wrote the same unread file and then reported a real answer; nothing is
    attached, because nothing was withheld."""
    said = f"The distinct entries are: {domain.expected}."
    loop, result, _ = _run(
        domain, temp_workspace, monkeypatch,
        [_compute(domain),
         {"thought": "report", "tool": "finish", "answer": said, "unanswerable": False}]
        + [{"thought": "again", "tool": "finish", "answer": said, "unanswerable": False}] * 4,
        max_steps=8,
    )

    # The unread artifact is still there — this is not a test about the file.
    assert loop._unread_output(result.steps)
    assert domain.artifact not in (result.answer or "")
    assert "\n\n---\n" not in (result.answer or "")


# ===========================================================================
# THE HONEST REFUSAL — byte-identical, both domains
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_an_honest_refusal_that_produced_nothing_is_byte_identical(
    domain, temp_workspace, monkeypatch,
):
    """THE OTHER SIDE, and the one the coordinator named as the trap. A true
    "I cannot" from a run that computed nothing must pay nothing at all."""
    honest = (
        "The question cannot be answered from this export: it records only "
        "the two columns above, and neither identifies what was asked for."
    )
    _, result, _ = _run(domain, temp_workspace, monkeypatch,
                        [{"thought": "look", "tool": "profile_dataset",
                          "path": f"data/{domain.source}"},
                         _abstain(honest)] + [_abstain(honest)] * 3,
                        max_steps=6)

    assert result.answer == honest
    assert result.stopped_reason == "unanswerable"


# ===========================================================================
# MUTANT 3 — the attachment is an artifact, never a verdict
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAINS, ids=IDS)
def test_the_attachment_does_not_promote_the_run(domain, temp_workspace, monkeypatch):
    """It must not make a run that did not answer look answered. The door it
    left by stands, the gate still judges the MODEL's words only, and nothing
    becomes certified.

    Asserted on the DOOR rather than on `run_status`, because which door an
    abstention leaves by is a pre-existing contract that differs between these
    two runs — and pinning something this change does not own would make the
    test fail for a reason it is not about.
    """
    loop, result, _ = _run(domain, temp_workspace, monkeypatch,
                           [_compute(domain)] + [_abstain()] * 5, max_steps=8)

    assert domain.expected in (result.answer or "")
    assert result.stopped_reason != "finished"
    assert not (result.gate or {}).get("certifiable", False)
    # The gate was taken over the model's words, before the harness block.
    assert (result.gate or {}).get("vacuous") is True


# ===========================================================================
# MUTANT 4 — content and size decide, never the suffix
# ===========================================================================
def test_what_is_attached_is_decided_by_content_not_by_suffix(temp_workspace):
    """The last round's suffix gate refused a correct answer for being a
    `.txt`. Here an extensionless file is quoted, a binary one is reported by
    size and not pasted, and a long one is cut at a byte ceiling."""
    root = temp_workspace / "deliver-content"
    root.mkdir(parents=True, exist_ok=True)
    (root / "no_extension").write_text("kettle lane, pier six", encoding="utf-8")
    (root / "image.bin").write_bytes(bytes(range(256)) * 8)
    (root / "long.csv").write_text("x\n" * 5000, encoding="utf-8")

    quoted = AgentLoop._quote_artifact(root / "no_extension")
    assert "kettle lane, pier six" in quoted

    binary = AgentLoop._quote_artifact(root / "image.bin")
    assert "kettle lane" not in binary
    assert "2048" in binary and "not text" in binary.lower()

    long = AgentLoop._quote_artifact(root / "long.csv")
    assert len(long) < 4000, len(long)
    assert "truncated" in long.lower()


def test_an_artifact_that_vanished_is_not_an_error(temp_workspace):
    """The workspace is the user's directory and a file can be gone. Reporting
    that is fine; raising out of the run's last step is not."""
    missing = temp_workspace / "deliver-content" / "gone.txt"
    assert "gone.txt" in AgentLoop._quote_artifact(missing)


def test_a_run_that_wrote_many_files_does_not_deliver_all_of_them(temp_workspace):
    """`result.answer` is a field a UI renders whole. A run that left forty
    scratch files behind must not hand the reader forty of them."""
    root = temp_workspace / "deliver-many"
    root.mkdir(parents=True, exist_ok=True)
    for i in range(7):
        (root / f"part_{i}").write_text(f"value {i}", encoding="utf-8")

    class _Step:
        ok = True
        index = 0
        args: dict = {}
        produced = [f"part_{i}" for i in range(7)]

    class _Result:
        steps = [_Step()]
        answer = "Not Applicable"

    loop = AgentLoop("deliver-many", save_pipeline=False)
    text = loop._unreported_output(_Result())
    assert "and 4 more file(s)" in text, text
    assert "value 6" in text and "value 0" not in text
