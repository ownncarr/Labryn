"""A distilled block is an INDEX into the step store. It is never a source.

Every assertion here is paired with a mutation of `app/engines/distill.py` that
breaks it; the mutants and their verdicts are in `ledgers/BUILD_DISTILL.md`.

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY. Every structural claim is asserted
in both:

  * a **wind-turbine gearbox** vibration log (nacelle, rpm, bearing, torque)
  * a **tattoo studio's pigment batch** register (pigment, needle, batch, ink)

Same operation, no shared noun. A rule that holds in one and not the other
learned a domain rather than an operation.
"""
import ast
from pathlib import Path

import pytest

from app import store
from app.engines import distill
from app.engines.distill import Distilled, distil, distil_history, observations, resolve


# ----------------------------------------------------------------------
# THE TWO DOMAINS
# ----------------------------------------------------------------------
GEARBOX = (
    "nacelle gearbox vibration sweep\n"
    + "bearing stage rpm torque reading logged for the sweep window\n" * 12
    + "peak amplitude 1,204 at 1,780 rpm; bearing clearance 0.050 mm; drift -3\n"
    + "stage two torque 88.5 kNm across 12 sweeps\n"
    + "bearing stage rpm torque reading logged for the sweep window\n" * 30
    + "closing note: nacelle sealed, sweep complete, next service due\n"
)

PIGMENT = (
    "studio pigment batch register\n"
    + "needle gauge ink lot dispersion checked for each batch\n" * 12
    + "batch yield 1,204 vials at 1,780 mPa.s; dispersion 0.050 ratio; drift -3\n"
    + "lot two opacity 88.5 units across 12 batches\n"
    + "needle gauge ink lot dispersion checked for each batch\n" * 30
    + "closing note: studio cleaned, lot sealed, next mix scheduled\n"
)

#: A sentence that occurs ONCE, in the middle of its source. Named per domain
#: rather than sliced out of the middle at an offset: both fixtures repeat a
#: filler line, so an offset slice can legitimately appear in the head and the
#: assertion then fails on correct code.
GEARBOX_ONLY_IN_THE_MIDDLE = "peak amplitude 1,204 at 1,780 rpm"
PIGMENT_ONLY_IN_THE_MIDDLE = "batch yield 1,204 vials at 1,780 mPa.s"

DOMAINS = pytest.mark.parametrize(
    "source, alien, probe",
    [(GEARBOX, "pigment", GEARBOX_ONLY_IN_THE_MIDDLE),
     (PIGMENT, "nacelle", PIGMENT_ONLY_IN_THE_MIDDLE)],
    ids=["gearbox", "pigment"],
)


class FakeStep:
    """Only what `distil_history` reads. Importing `agent_loop.Step` would make
    this module import the loop, and the loop is what will import distill."""

    def __init__(self, index, tool, ok=True):
        self.index = index
        self.tool = tool
        self.ok = ok


def _held(source):
    """A resolver that holds exactly one observation, under its own ref."""
    return lambda ref: source if ref.endswith(":profile_dataset") else None


# ======================================================================
# 1. THE BLOCK CANNOT BECOME THE PLACE THE OBSERVATION LIVES
# ======================================================================
@DOMAINS
def test_no_field_of_the_block_holds_the_withheld_middle(source, alien, probe):
    """M1: give the block somewhere to keep the body 'for debugging'."""
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    assert block is not None
    middle = source[distill.HEAD_CHARS:-distill.TAIL_CHARS]
    assert len(middle) > 500
    # EVERY field value, as its own string. NOT one json.dumps of the lot:
    # `json.dumps` escapes the newlines, so a field holding the middle verbatim
    # is not a substring of the dump and the check silently passes. Measured —
    # mutant M1 survived this assertion in its first form and was caught only
    # by the two beside it.
    values = [str(v) for v in vars(block).values()]
    assert source.count(probe) == 1 and probe in middle
    for value in values:
        assert middle not in value
        assert probe not in value
    assert isinstance(block.withheld, int)


@DOMAINS
def test_the_block_does_not_answer_what_evidence_answers(source, alien, probe):
    """M2: add a `content` property so it duck-types Evidence."""
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    for attribute in ("content", "kind", "can_ground", "text", "body", "middle",
                      "observation", "meta"):
        assert not hasattr(block, attribute), attribute


def test_this_module_imports_nothing_from_the_grounding_side():
    """M3: `from app.engines.antihallucination import Evidence`.

    The fourth property of the prefix cache had no mutant because it was an
    absence; this one does, because an absence that is never tested is a
    convention. A module that cannot name `Evidence` cannot mint one.
    """
    tree = ast.parse(Path(distill.__file__).read_text(encoding="utf-8"))
    forbidden = {"antihallucination", "conclude", "run_graph", "agent_loop",
                 "partial_report", "objective"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        elif isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        for name in names:
            assert not (set(name.split(".")) & forbidden), name


# ======================================================================
# 2. EVERY source_ref RESOLVES, AND IT RESOLVES BEFORE THE BLOCK EXISTS
# ======================================================================
@DOMAINS
def test_a_ref_with_nothing_behind_it_is_never_emitted(source, alien, probe):
    """M4: construct the block and check the store afterwards."""
    assert distil("run-1", 4, "profile_dataset", source, resolver=lambda r: None) is None


@DOMAINS
def test_a_ref_that_resolves_to_a_different_observation_is_refused(source, alien, probe):
    """M5: drop the prefix check and trust the row the ref landed on."""
    other = "a completely different observation, recorded under the same seq\n" * 60
    assert distil("run-1", 4, "profile_dataset", source, resolver=lambda r: other) is None
    # ... and the right row is still accepted, so this refuses the wrong thing
    # rather than everything.
    assert distil("run-1", 4, "profile_dataset", source, resolver=_held(source))


@DOMAINS
def test_every_ref_resolves_against_the_real_store(source, alien, probe, temp_workspace):
    """The end-to-end shape: rows written by the real writer, refs read by the
    real reader, no resolver injected anywhere."""
    store.init_db()
    store.upsert_project("proj-d", name="d")
    store.create_run("run-d", "proj-d", "an objective")
    steps = [FakeStep(0, "profile_dataset"), FakeStep(1, "run_python"),
             FakeStep(2, "inspect_rows"), FakeStep(3, "search_files")]
    history, bodies = [], {}
    for s in steps:
        body = f"[{s.tool}] " + source
        store.append_step("run-d", "proj-d", s.index, {
            "id": f"run-d-agent-{s.index}",
            "stdout": body,
            "agentAction": {"index": s.index, "tool": s.tool, "observation": body},
        })
        history.append(f"[step {s.index}] {s.tool}\n{body}")
        bodies[s.index] = body

    out, blocks = distil_history(history, steps, bodies, "run-d")
    assert blocks, "nothing distilled, so nothing was proved"
    for block in blocks:
        assert resolve("run-d", block.ref) is not None, block.ref
        assert block.to_dict()["source_ref"] == block.ref
    assert set(observations("run-d")) >= {b.ref for b in blocks}
    # The refs are the id space the evidence ledger already stamps.
    assert all(b.ref.startswith("step-") and ":" in b.ref for b in blocks)


# ======================================================================
# 3. FIGURES ARE THE STRINGS THE SOURCE WROTE
# ======================================================================
@DOMAINS
def test_every_figure_is_a_substring_of_the_source(source, alien, probe):
    """M6: `f"{float(fig):g}"` — the formatting that mints a figure nobody saw."""
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    assert block.figures
    for fig in block.figures:
        assert fig in source, fig
    # The three shapes a reformatter destroys, all present in both domains.
    assert "1,204" in block.figures       # grouped thousands, not 1204
    assert "0.050" in block.figures       # trailing zero, not 0.05
    assert "-3" in block.figures          # sign kept
    assert "1204" not in block.figures and "0.05" not in block.figures


@DOMAINS
def test_no_figure_of_the_middle_leaves_the_window_with_it(source, alien, probe):
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    shown = block.render()
    middle = source[distill.HEAD_CHARS:-distill.TAIL_CHARS]
    missing = [f for f in distill._FIGURE.findall(middle) if f.rstrip(",") not in shown]
    assert not missing, missing
    assert block.over_figures == 0


def test_a_cut_figure_list_says_so():
    """The cap can bite and a silent cut here is the defect one layer down."""
    dense = "row " + " ".join(f"{n}.{n:03d}" for n in range(1, 900)) + " end\n"
    block = distil("run-1", 4, "profile_dataset", dense, resolver=lambda r: dense)
    assert block.over_figures > 0
    assert "more." in block.render()


# ======================================================================
# 4. IT NEVER COSTS MORE THAN IT SAVES
# ======================================================================
@DOMAINS
def test_the_block_is_smaller_than_what_it_replaces(source, alien, probe):
    """M7: drop the size check and trust the arithmetic."""
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    assert len(block.render()) < len(source)


def test_a_body_the_block_would_grow_is_refused():
    """The case the size check exists for, which the floor does NOT cover.

    A short, figure-dense observation: head 400 + tail 200 + the resolver
    sentence + up to 1,500 characters of figures can exceed a body only a
    little over `MIN_CHARS`. Without the check the "compression" adds tokens at
    exactly the window where they cost most. Found by mutant M7 SURVIVING the
    first version of this file.
    """
    dense = "n " + " ".join(f"{n}.{n:04d}" for n in range(1000, 1230)) + " end\n"
    assert distill.MIN_CHARS < len(dense) < 2 * distill.MIN_CHARS
    block = distil("run-1", 4, "profile_dataset", dense, resolver=lambda r: dense)
    assert block is None


def test_a_body_under_the_floor_keeps_every_byte():
    short = "nacelle bearing 12.5 rpm 1,780\n" * 8
    assert len(short) < distill.MIN_CHARS
    assert distil("run-1", 4, "profile_dataset", short, resolver=lambda r: short) is None


# ======================================================================
# 5. THE PRESERVE LIST, AND THE TURNS THAT KEEP EVERYTHING
# ======================================================================
@DOMAINS
def test_a_failed_step_keeps_every_byte(source, alien, probe):
    """M9: drop `not ok`. Failed calls and recovery facts are preserved whole."""
    assert distil("run-1", 4, "run_python", source, ok=False,
                  resolver=lambda r: source) is None


@DOMAINS
def test_the_newest_turns_keep_their_observation_in_full(source, alien, probe):
    steps = [FakeStep(i, "profile_dataset") for i in range(4)]
    history = [f"[step {i}] profile_dataset\n{source}" for i in range(4)]
    bodies = {i: source for i in range(4)}
    out, blocks = distil_history(history, steps, bodies, "run-1",
                                 resolver=lambda r: source)
    assert out[-2:] == history[-2:]
    assert len(blocks) == 2
    assert all(source not in entry for entry in out[:2])


# ======================================================================
# 6. IT DOES NOT COLLIDE WITH THE COMPRESSOR THAT ALREADY EXISTS
# ======================================================================
@DOMAINS
def test_read_file_belongs_to_the_other_compressor(source, alien, probe):
    """M8: take `read_file` out of NOT_OURS to claim a subsumption."""
    assert "read_file" in distill.NOT_OURS
    assert distil("run-1", 4, "read_file", source, resolver=lambda r: source) is None


def test_the_two_compressors_never_touch_the_same_turn():
    """Run the real `demote_finished_reads` and this one over one history.

    The turns each changed are disjoint, so their savings add without
    double-counting. Imported inside the test: at module scope this file would
    import the loop that will import distill.
    """
    from app.engines.agent_loop import demote_finished_reads

    class LoopStep(FakeStep):
        def __init__(self, index, tool, args, ok=True):
            super().__init__(index, tool, ok)
            self.args = args
            self.produced = []

    steps = [
        LoopStep(0, "read_file", {"path": "log.txt", "offset": 0}),
        LoopStep(1, "profile_dataset", {"path": "log.txt"}),
        LoopStep(2, "read_file", {"path": "log.txt", "offset": 4000}),
        LoopStep(3, "run_python", {"code": "print(1)"}),
        LoopStep(4, "inspect_rows", {"path": "log.txt"}),
        LoopStep(5, "search_files", {"query": "bearing"}),
    ]
    bodies = {s.index: f"[{s.tool}] " + GEARBOX for s in steps}
    history = [f"[step {s.index}] {s.tool}\n{bodies[s.index]}" for s in steps]

    demoted, _ = demote_finished_reads(history, steps, bodies)
    distilled, blocks = distil_history(history, steps, bodies, "run-1",
                                       resolver=lambda r: bodies[int(r.split("-")[1].split(":")[0])])

    moved_by_demote = {i for i, (a, b) in enumerate(zip(history, demoted)) if a != b}
    moved_by_distil = {i for i, (a, b) in enumerate(zip(history, distilled)) if a != b}
    assert moved_by_demote and moved_by_distil
    assert not (moved_by_demote & moved_by_distil)
    assert {b.ref.split(":")[1] for b in blocks} == {"profile_dataset", "run_python"}

    # And composed in either order the result is the same bytes, so the loop
    # may call them on one line without the order being a hidden decision.
    a, _ = distil_history(demoted, steps, bodies, "run-1",
                          resolver=lambda r: bodies[int(r.split("-")[1].split(":")[0])])
    b, _ = demote_finished_reads(distilled, steps, bodies)
    assert a == b


# ======================================================================
# 7. WHAT IS DELIBERATELY ABSENT
# ======================================================================
@DOMAINS
def test_the_role_slot_is_absent_rather_than_invented(source, alien, probe):
    """Wave 4 item 7 is not built. A block reports ABSENT, never a taxonomy."""
    block = distil("run-1", 4, "profile_dataset", source, resolver=_held(source))
    assert block.role is None
    assert block.to_dict()["role"] is None
    assert distill.ROLE is None


def test_the_module_computes_no_notion_of_relevance():
    """`objective.check` owns SATISFIED/VIOLATED/UNCHECKED. A second notion of
    'does this answer the question' is the defect that contract ended.

    Asked of the VALUES the module can emit, not of its prose: no string
    constant anywhere in `distill.py` is one of the objective contract's
    statuses, so no block can carry a verdict of its own. Imported from
    `objective` so the list cannot drift out of step with the real one.
    """
    from app.engines.objective import STATUSES

    tree = ast.parse(Path(distill.__file__).read_text(encoding="utf-8"))
    literals = {node.value.lower() for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert not (literals & set(STATUSES)), literals & set(STATUSES)
    assert "grounded_but_unmatched" not in literals


@DOMAINS
def test_an_unreadable_store_refuses_rather_than_raises(source, alien, probe, monkeypatch):
    monkeypatch.setattr(store, "run_steps", lambda run_id: (_ for _ in ()).throw(RuntimeError))
    assert observations("run-x") == {}
    assert resolve("run-x", "step-1:run_python") is None


def test_the_block_type_has_exactly_the_fields_it_declares():
    """A field added later is a field a reviewer has not seen. The list is the
    specification; this is the check that the code still matches it."""
    import dataclasses
    assert [f.name for f in dataclasses.fields(Distilled)] == [
        "ref", "run_id", "head", "tail", "figures", "withheld", "over_figures", "role",
    ]
