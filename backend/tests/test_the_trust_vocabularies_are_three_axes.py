"""Five trust vocabularies, THREE independent axes, and no ladder.

THE ASK WAS A CONFIDENCE LADDER over complete/certified/uncertified/partial/
unanswerable, and this file is the measured REFUSAL of it. Labrynn holds five
overlapping vocabularies for how much to trust an answer, built by different
seats at different times:

    runs.status            complete | partial | failed
    stopped_reason         25 doors (finished, max_steps, ungrounded,
                           uncertified, unanswerable, budget_partial, ...)
    GateResult             safe | certifiable | vacuous | claims_checked |
                           blocking_count | confidence
    conclusion part kind   measured | unverified | not_attempted
    ClaimVerdict           grounded | ungrounded | withdrawn | unresolved

They reduce to three axes that answer DIFFERENT QUESTIONS:

    AXIS 1  DELIVERY      did the run reach an answer under its own power?
    AXIS 2  TRACEABILITY  does every figure trace to something measured?
    AXIS 3  RELEVANCE     does the answer address the question that was asked?

THE DECISIVE EVIDENCE, and it is why a single ladder is the WRONG product
semantics rather than merely a crude one: a pair of real states in which a
HIGHER rung on one axis sits beside a LOWER rung on another, on the same run.
Any total order over the five would have to rank those two against each other
and the ranking would be arbitrary.

AXIS 2 IS THE ONE THAT MUST NOT BE PROMOTED. FIELD_07 settled it on a
deterministic arm of n=216: P(correct | certified) = 0.500, P(correct |
uncertified) = 0.200, and pooled over ledger states `certifiable` carries ZERO
information about correctness. It IS sound in one direction -- a fabricated
figure was refused 0 for 54 -- which is why it is reported at all. A ladder that
put `certified` above `complete` would rank a coin flip above a fact.

TWO DOMAINS, NO SHARED VOCABULARY, grepped `-riw` against `ledgers/`,
`backend/tests/`, `backend/scripts/`, `backend/app/` and `frontend/` before this
file existed, 0 hits each (BUILD_LADDER G3.4):

    FLETCHERY    shaft_id bowyer_bench nock_depth_mm fletch_vane
                 spine_deflection pile_grams   (Ashcombe Netherfold Quarrendon)
    SPONGEFLEET  dive_id lugger_berth sponge_mass_kg dive_minutes depth_fathoms
                 (Sanderling Tregarth Polwheal)

Their SHAPES differ: FLETCHERY measures run sub-unit to single digits,
SPONGEFLEET tens to hundreds, so a rule keyed on magnitude passes one and fails
the other.

NOTHING HERE READS MODEL PROSE. Every answer string is a fixed literal written
in this file, so no assertion can pass or fail on what a model wrote.
"""
from __future__ import annotations

import ast
import io
from pathlib import Path

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger)
from app.engines import converse
from app.run_health import HEALTHY_STOPS, NEXT_ACTION, assess

REPO = Path(__file__).resolve().parents[2]
VERDICT_TS = REPO / "frontend" / "lib" / "verdict.ts"

#: One traced figure per domain, and the measurement it traces to. The figure
#: cited is the one recorded, so NOTHING is refused for being unmeasured --
#: these are the conditions most favourable to axis 2, which is the point: the
#: axes still come apart.
DOMAINS = {
    "fletchery": (
        "The mean nock_depth_mm on bowyer_bench Ashcombe is 3.2.",
        "bowyer_bench Ashcombe mean nock_depth_mm 3.2",
    ),
    "spongefleet": (
        "The mean sponge_mass_kg at lugger_berth Tregarth is 14.0.",
        "lugger_berth Tregarth mean sponge_mass_kg 14.0",
    ),
}


def gate_over(text: str, measured: str = "") -> dict:
    ledger = EvidenceLedger()
    if measured:
        ledger.add(Evidence(EvidenceKind.DATASET_PROFILE, measured))
    return AntiHallucinationEngine.check(text, ledger).to_dict()


def run_status(stopped_reason: str) -> str:
    """What the `runs` row says, through the real producer.

    Imported rather than retyped: a hand-rolled copy of the status rule is how
    a probe ends up measuring a floor it built itself.
    """
    from app.engines.agent_loop import LoopResult

    return LoopResult(steps=[], answer="x", stopped_reason=stopped_reason).run_status


def test_answer_producer_is_explicit_not_inferred_from_text():
    from app.engines.agent_loop import LoopResult

    partial = LoopResult(answer="PARTIAL RESULT - measured one thing",
                         stopped_reason="budget_partial")
    finished = LoopResult(answer="The answer is 7.",
                          stopped_reason="finished")
    refused = LoopResult(answer="The data cannot answer this.",
                         stopped_reason="unanswerable")
    empty = LoopResult(answer=None, stopped_reason="schema_failure")

    assert partial.to_dict()["answerProducer"] == "harness_partial"
    assert finished.to_dict()["answerProducer"] == "model"
    assert refused.to_dict()["answerProducer"] == "model_refusal"
    assert empty.to_dict()["answerProducer"] == "none"


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_top_of_axis_one_sits_beside_the_bottom_of_axis_two(domain):
    """A run that FINISHED and traced nothing.

    `runs.status` is `complete`, which is the highest value that vocabulary
    has. `certifiable` is False, which is the lowest value axis 2 has. On a
    single ladder this state has to be given one rank and there is no honest one
    to give it.
    """
    text, _ = DOMAINS[domain]
    gate = gate_over(text)  # nothing measured anywhere
    assert gate["certifiable"] is False, gate
    assert run_status("finished") == "complete"
    # ...and the harness agrees the run WORKED while refusing to vouch for it.
    verdict = assess(text, "finished", gate=gate, evidence_count=1)
    assert verdict["run_health"] is True, verdict
    assert verdict["answer_certified"] is False, verdict


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_bottom_of_axis_one_sits_beside_the_top_of_axis_two(domain):
    """The same pair in the other direction, which is what kills the ladder.

    A run cut off before it could write a conclusion is `partial` -- below
    `complete` on axis 1 -- while every figure in what it did say traces, so
    axis 2 is at its ceiling. Rank the two states and whichever way round you
    put them, you are asserting something neither vocabulary measured.
    """
    text, measured = DOMAINS[domain]
    gate = gate_over(text, measured)
    assert gate["certifiable"] is True, gate
    assert run_status("max_steps_partial") == "partial"


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_an_axis_two_failure_is_recorded_as_an_axis_one_failure(domain):
    """THE COLLAPSE THAT ALREADY SHIPPED, named rather than fixed here.

    `uncertified` and `ungrounded` are AXIS 2 facts -- the figures did not trace
    -- and they are doors in `stopped_reason`, so `run_status` files them
    `failed`: axis 1's worst value, for an axis 2 outcome. That is the one place
    the two axes are genuinely fused in the persisted record.

    IT IS NOT MINE TO UNPICK. `run_status` and `STOP_REASONS` are in
    `agent_loop.py`, another seat's file, and splitting the doors is a change to
    what every historical row means. Asserted as the CURRENT behaviour so the
    next seat to touch it sees the fusion stated instead of inferring it, and so
    that unpicking it fails here loudly rather than silently.
    """
    _ = domain
    assert run_status("uncertified") == "failed"
    assert run_status("ungrounded") == "failed"


def test_axis_three_reaches_no_surface_that_words_a_verdict():
    """RELEVANCE IS REAL AND UNRENDERED, which is why no line claims it.

    `objective.check` is the only thing in the repository that asks whether an
    answer addresses the question asked, and FIELD_07 measured what its absence
    costs: when a run measures the wrong row subset the gate certifies the wrong
    answer 18 of 18 and refuses the right one 18 of 18. So the wording helper
    must not imply it -- and the only honest thing available is to SAY it does
    not, which is what this pins.
    """
    src = io.open(VERDICT_TS, encoding="utf-8", errors="replace").read()
    assert "objective.check" in src, (
        "the wording helper no longer names the axis it cannot speak on"
    )
    assert "does not test whether the answer addresses" in src, (
        "the scope sentence no longer disclaims relevance, so a reader is left "
        "to conclude the badge covers it"
    )


def test_the_conclusion_kind_collapses_two_axes_and_the_gate_un_collapses_it():
    """The fifth vocabulary mixes an axis-1 value in with two axis-2 values.

    `not_attempted` answers "did the run deliver"; `measured` and `unverified`
    answer "do the figures trace". One enum, two questions -- so the kind ALONE
    cannot be un-collapsed and a reader needs `gate` beside it, which the DTO
    already ships. Asserted because a seat reading these three as a RANK is the
    dominant defect class in this repository arriving again.
    """
    text, measured = DOMAINS["fletchery"]
    assert converse.conclusion(None, composed=False, checkable=True)[0] == (
        converse.CONCLUSION_NOT_ATTEMPTED)
    traced = gate_over(text, measured)
    assert converse.conclusion(traced, composed=True, checkable=True)[0] == (
        converse.CONCLUSION_MEASURED)

    # THE AMBIGUITY, in one assertion: the SAME kind for three different axis-2
    # states, which is why the kind is not the whole answer.
    nothing_checkable = gate_over("This is broadly consistent with expectations.")
    assert nothing_checkable["claims_checked"] == 0, nothing_checkable
    same_kind = {
        converse.conclusion(nothing_checkable, composed=True, checkable=True)[0],
        converse.conclusion(None, composed=True, checkable=True)[0],
        converse.conclusion(None, composed=True, checkable=False)[0],
    }
    assert same_kind == {converse.CONCLUSION_UNVERIFIED}, same_kind
    # ...and the three SENTENCES differ, because the facts differ. Three states
    # wearing one kind is survivable; three states wearing one sentence is the
    # collapse.
    sentences = {
        converse.conclusion(nothing_checkable, composed=True, checkable=True)[1],
        converse.conclusion(None, composed=True, checkable=True)[1],
        converse.conclusion(None, composed=True, checkable=False)[1],
    }
    assert len(sentences) == 3 and "" not in sentences, sentences


def test_every_stop_door_carries_advice_or_is_a_healthy_one():
    """A door with no next action tells a user what happened and not what to do.

    MEASURED AT `d767ce9`: `assess` strips a `_partial` suffix to get the door,
    so `budget_partial` -- the door the loop leaves by when a run runs out of
    room mid-argument, and the one 28 alpha runs died at -- resolved to `budget`,
    while the only budget advice in the table was keyed `budget_exhausted`.
    `dict.get` returned the generic fallback and nothing raised. Same shape as
    the `blocking` vs `blocking_count` bug this module's own header records: a
    stringly-typed key no producer emits FAILS QUIET.

    And the advice was on the wrong door besides.
    `STOP_REASONS["budget_exhausted"]` says the budget was refused BEFORE THE
    FIRST STEP, so "the measurements taken so far stand" was false of every run
    that reached it.

    GENERAL, not a patch for two keys: every door either has advice or is a stop
    where "read the answer" IS the advice.
    """
    from app.engines.agent_loop import STOP_REASONS

    doors = {r[:-8] if r.endswith("_partial") else r for r in STOP_REASONS}
    missing = sorted(d for d in doors if d not in NEXT_ACTION and d not in HEALTHY_STOPS)
    assert not missing, f"doors with no next action: {missing}"
    dead = sorted(set(NEXT_ACTION) - doors)
    assert not dead, f"advice keyed on doors no producer emits: {dead}"
    # NON-VACUITY: the partial budget door reaches real advice, not the fallback.
    advice = assess("x", "budget_partial")["next_action"]
    assert "stopped_detail" not in advice and "token" in advice, advice
    # ...and the pre-first-step door no longer promises surviving measurements.
    refused = assess("", "budget_exhausted")["next_action"]
    assert "so far stand" not in refused, refused


def test_the_axis_map_is_stated_in_every_module_that_holds_one():
    """A mapping that lives only in a ledger is a mapping the next seat re-derives.

    Three modules carry a piece of this and each has to name the axes, or a
    reader of one of them concludes its vocabulary is the whole story. The
    needle is the WORD, matched against the prose that explains it -- `relevance`
    is the axis no code on these surfaces can compute, so a module that names it
    has read the mapping and one that does not has not.
    """
    for rel in ("backend/app/run_health.py",
                "backend/app/engines/converse.py",
                "frontend/lib/verdict.ts"):
        src = io.open(REPO / rel, encoding="utf-8", errors="replace").read().lower()
        assert "axis" in src, rel
        assert "relevance" in src, f"{rel} does not name the axis it cannot see"


def test_the_wording_helper_gives_distinct_words_to_distinct_states():
    """THE DEFECT THIS BUILD CLOSED, asserted on the source of the one reader.

    MEASURED AT `d767ce9`: `ChatPanel.tsx` rendered the bare phrase "not
    verified" in TWO branches -- a gate that examined claims of which some did
    not hold, and no gate at all -- so axis-2-NEGATIVE and axis-2-ABSENT shared
    four words. And the state the server computes for the dominant population
    (a gate that ran and raised zero checkable claims; 94.8% of runs resolve no
    evidence ref) rendered NO line, because the only branch that could carry it
    required `!gate` and a gate was present.

    WHY A SOURCE SCAN. The invariant is about what a human may conclude from a
    phrase, and there is no backend assertion available for that;
    `test_the_certified_badge_states_its_own_scope` reads the same files for the
    same reason. The BEHAVIOUR of the function is checked where it runs, in
    `frontend/lib/verdict.check.ts`, which `test_frontend_checks_run` executes.
    """
    src = io.open(VERDICT_TS, encoding="utf-8", errors="replace").read()
    assert "export function trustLine" in src
    body = src[src.index("export function trustLine"):]
    words = [ln.split("words:", 1)[1].strip().rstrip(",")
             for ln in body.splitlines() if "words:" in ln]
    assert len(words) == 5, words
    assert len(set(words)) == 5, f"two states share one phrase: {words}"
    # The one phrase that caused it must not come back as a bare label.
    assert "'not verified'" not in body, (
        "'not verified' is a label for two different facts; it is why this "
        "function exists"
    )
    # Every state names its axis, so no line can imply a rank it did not earn.
    axes = [ln for ln in body.splitlines() if "axis:" in ln]
    assert len(axes) == 5, axes


def test_the_reader_renders_one_line_and_derives_nothing():
    """The panel picks an icon and a tone; it does not decide the state.

    Five branches in a component is how two of them came to share a phrase
    without anyone noticing. By AST over the real JSX this is not available, so
    the assertion is that the panel calls the helper and does not re-read the
    fields the helper reads -- which is the condition under which the words can
    only be wrong in one place.
    """
    panel = io.open(REPO / "frontend" / "components" / "workspace" / "ChatPanel.tsx",
                    encoding="utf-8", errors="replace").read()
    assert "trustLine(gate, conclusion)" in panel
    # SCOPED TO THE LINE, and the scope is a finding of its own. `gate` is read
    # elsewhere in this file for two things that are NOT a verdict's wording:
    # `gate.safe` drives the WITHHELD panel, which is a separate and louder
    # disclosure, and `isPipelineWorthy` re-reads the whole certified predicate
    # to decide whether to OFFER a pipeline. That second one is an affordance
    # gate rather than a sentence about trust, so it is left alone rather than
    # folded in -- but it is a second reading of axis 2 in this file and it is
    # named here so it is not discovered a third time.
    row = panel[panel.index("const line = trustLine"):panel.index("{withheld ? (")]
    for field in ("gate.certifiable", "gate.claims_checked", "conclusion ==="):
        assert field not in row, (
            f"{field} is read beside the line again; the state is decided twice"
        )
    # The one place the enum is compared is inside the helper.
    assert "conclusion ===" not in panel, "the panel branches on the kind again"


def test_this_build_asks_no_model_anything():
    """DETERMINISM. Every axis is computed from what the RUN recorded.

    A ladder derived from a model's own confidence rating is the circularity the
    gate exists to prevent, and it is also unaffordable: headroom on the alpha
    preamble is 36 tokens. So: no new prompt text, and `conclusion` holds no
    string that could be one.
    """
    src = io.open(REPO / "backend" / "app" / "engines" / "converse.py",
                  encoding="utf-8").read()
    tree = ast.parse(src)
    fn = next(n for n in tree.body
              if isinstance(n, ast.FunctionDef) and n.name == "conclusion")
    assert not [n for n in ast.walk(fn) if isinstance(n, (ast.Import, ast.ImportFrom))]
    # Narrowed to two words that exist nowhere else in this vocabulary, per the
    # standing rule that a needle must be checked against the prose it matches:
    # "confidence" occurs legitimately in the gate's own field names.
    for banned in ("how sure are you", "rate your confidence"):
        assert banned not in src.lower(), banned

PATCH = """\
--- frontend/lib/store.tsx
@@ beside the other useState declarations (~line 405)
+  // THE OUTCOME IS AXIS 1 AND IT WAS BEING DROPPED. `RunOutcome` arrives on
+  // `workflow_completed`, one sentence of it is pushed into the transcript, and
+  // the rest is discarded -- so no component can ask whether the run
+  // DELIVERED, only whether the gate liked the prose.
+  const [lastOutcome, setLastOutcome] = useState<RunOutcome | null>(null);
@@ on the context type (~line 117, beside `messageConclusion`)
+  lastOutcome: RunOutcome | null;
@@ inside onComplete, BEFORE the existing `if (outcome.runStatus && ...)` block
+        setLastOutcome(outcome);
@@ in the context value (~line 1869, beside `messageConclusion`)
+        lastOutcome,

--- frontend/components/workspace/ChatPanel.tsx
@@ isPipelineWorthy
-const isPipelineWorthy = (step: InvestigationStep | null, stepCount: number): boolean => {
-  if (stepCount < 2 || !step) return false;
+const isPipelineWorthy = (
+  step: InvestigationStep | null,
+  stepCount: number,
+  runStatus: string | null
+): boolean => {
+  // AXIS 1 FIRST, and it FAILS CLOSED: a run that did not deliver is not a
+  // pipeline, whatever the gate thought of the prose it managed to write. An
+  // ABSENT status is not a pass -- a project with no run has nothing to repeat.
+  if (runStatus !== 'complete') return false;
+  if (stepCount < 2 || !step) return false;
@@ the call site (~line 303)
-  const canOfferPipeline = isPipelineWorthy(lastAgentStep, steps.length);
+  const canOfferPipeline = isPipelineWorthy(
+    lastAgentStep, steps.length, lastOutcome?.runStatus ?? null);
"""


@pytest.mark.xfail(strict=True, reason=f"""AXIS 1 CANNOT REACH THE CTA, and the
patch is a handover rather than a build because `frontend/lib/store.tsx` is not
this seat's file.

THE CRITERION: "Pipeline CTA appears only after user success/satisfaction, not
after failures."

MEASURED ON THE LIVE CORPUS, 291 runs / 156 projects with agent messages, read
`mode=ro`: the CTA would appear on 2 projects and BOTH ran to `complete`. **0 of
the 73 failed/partial runs would show it.** So the criterion is NOT violated
today -- and it holds by coincidence of this corpus, not by construction. Every
condition in `isPipelineWorthy` is AXIS 2 (`safe`, `certifiable`,
`blocking_count`, `claims_checked`), `certifiable` carries zero information
about correctness pooled over ledger states, and `max_steps_partial` beside
`certifiable: true` is proved reachable above on two unrelated registers.

WHY IT IS NOT FIXED IN PLACE: `RunOutcome.runStatus` is received in
`store.tsx`'s `onComplete`, used for one sentence, and discarded. Adding a
third parameter here for a field nothing supplies would ship an inert route,
which is this round's most-named failure. So the signature is unchanged and the
patch lands in one commit, in two files, when the seat that owns `store.tsx`
takes it.

{PATCH}""")
def test_the_pipeline_cta_waits_for_a_run_that_delivered():
    """XPASSES the day the patch above lands. Deleting the marker is the signal.

    Both halves are asserted, because either alone is the inert-route failure:
    the store must RETAIN the outcome, and the predicate must READ it.
    """
    store_tsx = io.open(REPO / "frontend" / "lib" / "store.tsx",
                        encoding="utf-8", errors="replace").read()
    panel = io.open(REPO / "frontend" / "components" / "workspace" / "ChatPanel.tsx",
                    encoding="utf-8", errors="replace").read()
    assert "setLastOutcome" in store_tsx, "store.tsx still discards the outcome"
    assert "runStatus !== 'complete'" in panel, (
        "the CTA predicate still cannot ask whether the run delivered"
    )
