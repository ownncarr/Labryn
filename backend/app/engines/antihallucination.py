"""Anti-hallucination engine — the gate every user-facing claim passes through.

Why this exists
---------------
Labrynn already grounds *numbers* in `fact_checker_engine`: a figure in a
finding must appear in the sandbox's output. That covers one claim type on one
path. Everything else an agent can say — that a column exists, that something is
the *strongest* driver, that X *causes* Y, that *all* customers did something —
reaches the user unchecked.

The design rule is the one the 2026 literature is clearest about: **self-critique
is not a gate**. A model asked to review its own claim corrects it ~17% of the
time; the same bytes presented as external evidence get corrected ~70%. So
nothing here asks a model whether it was right. Every verdict is produced by
deterministic comparison against an evidence ledger the harness recorded itself.

Structure
---------
    Evidence        one observation the harness actually made, with provenance
    EvidenceLedger  everything observed this run — the ONLY citable universe
    Claim           an atomic assertion extracted from text
    ClaimVerdict    GROUNDED / UNGROUNDED / CONTRADICTED / UNVERIFIABLE
    GateResult      per-claim verdicts + whether the text may be shown as-is

The engine ABSTAINS rather than asserts. An unverifiable claim is not "probably
fine"; it is withheld or marked, because a plausible-sounding unsupported claim
is the failure mode this product cannot survive.

Claim classes checked
---------------------
  numeric      every figure must trace to a recorded observation
  entity       every column/file named must exist in the attached data
  superlative  "highest/strongest/most" needs a ranking in evidence
  causal       "causes/drives/because" CANNOT be grounded by correlational
               evidence — this is the check most systems lack, and the one
               Labrynn most needs, since every test it runs is correlational
  universal    "all/every/none/always" needs full-population evidence
  temporal     "increased/fell/trend" needs at least two time points

None of this requires a model. With a model configured the engine can decompose
prose into more claims than the regex layer finds — but a model may only ADD
claims to check, never clear one. Verdicts stay deterministic.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable, Iterable, Optional

# The one spelling of the gate's certification key, shared with the module that
# READS it. `assess()` asked for `blocking`; this file emitted `blocking_count`;
# `dict.get` returned None and certification failed open on every run. A key
# name duplicated across a boundary is the same defect as a duplicated fact, and
# `run_health` costs the standard library and nothing else to import.
from app.run_health import GATE_CERTIFIABLE

logger = logging.getLogger("labrynn.antihallucination")


# ======================================================================
# EVIDENCE
# ======================================================================
class EvidenceKind(str, Enum):
    """Where an observation came from. Provenance is not decoration: the causal
    check turns entirely on whether evidence is interventional or observational."""

    SANDBOX_STDOUT = "sandbox_stdout"      # printed by executed code
    RESULT_BLOCK = "result_block"          # structured block the sandbox emitted
    DATASET_PROFILE = "dataset_profile"    # measured by DataEngine
    STATISTICAL_TEST = "statistical_test"  # a test the harness ran
    MODEL_METRIC = "model_metric"          # cross-validated score
    USER_SUPPLIED = "user_supplied"        # the user asserted it
    EXTERNAL_SOURCE = "external_source"    # fetched from a publisher, or read
                                           # out of a document we did not author
    WORKSPACE_INVENTORY = "workspace_inventory"  # local file listing measured by the harness
    MODEL_GENERATED = "model_generated"    # an LLM said it — NEVER grounding
    WORKSPACE_INDEX = "workspace_index"
    #: The harness asked the FILESYSTEM whether a path the user's own objective
    #: named is there, and recorded the answer. NEVER GROUNDING, and that is
    #: the entire reason it is a separate kind rather than a member of
    #: `GROUNDING_KINDS`.
    #:
    #: WHY IT IS RECORDED AT ALL. `EvidenceLedger.has_grounding` is the one
    #: question "did this run observe anything a claim may rest on", and
    #: `evidence_count` -- `len(items)` -- is the different question "did this
    #: run LOOK". Those were the same number, so a run whose named input does
    #: not exist could not answer the second: `profile_dataset` on a missing
    #: path returns `capability_unavailable`, `list_files` grounds nothing, and
    #: the run that was RIGHT about an absent file had nothing recorded
    #: anywhere saying the harness had checked. MEASURED on the live corpus at
    #: `5bbed31`: 20 runs filed `ungrounded`, 9 of them naming a path in the
    #: USER'S objective and correctly reporting it absent, all 20 filed
    #: `failed`.
    #:
    #: WHY IT MAY NEVER GROUND, and this is the cost the charter named. A
    #: directory listing is full of names and numbers -- sizes, counts, dates --
    #: none of which is a measurement of the DATA. Admitting it to
    #: `GROUNDING_KINDS` would release `has_grounding` for every run that ever
    #: listed a folder, which is the fail-open `SANDBOX_STDOUT`'s note above is
    #: written about. So this takes exactly the shape `SANDBOX_STDOUT` already
    #: has: in `_items`, out of `can_ground`, therefore out of
    #: `grounding_text`, `numbers`, `measured_numbers` and `has_grounding`. It
    #: carries no `columns`, `values`, `rowCount` or `measured_columns` meta,
    #: so every meta-keyed reader on the ledger skips it too, and
    #: `_measured_scalars` is kind-gated and contributes nothing for it.
    #:
    #: THE SAME ARGUMENT `ClaimKind.ABSENCE` ALREADY MAKES, one level out. An
    #: absence may be TRUE without being CERTIFIABLE, because the name is the
    #: writer's own choice and any string nobody has is missing from every
    #: profile. This is that distinction for the RUN: the harness's own look is
    #: on the record, and it buys the run no claim it could not otherwise make.
    REPLAYED_DERIVATION = "replayed_derivation"
    #: A figure produced by a MODEL-AUTHORED PROCEDURE that the harness
    #: re-executed itself, from the original uploads, in a fresh sandbox, and
    #: got the same bytes back.
    #:
    #: This is a third thing, and conflating it with the two either side of it
    #: is what made hard analysis impossible to ground. There are two separable
    #: questions about any computed figure:
    #:
    #:     is this what the data says under this procedure?   -- checkable
    #:     is this the right procedure to run?                -- a judgement
    #:
    #: A number the model TYPED answers neither. A `DATASET_PROFILE` answers
    #: both, because the harness chose the procedure too. A replayed derivation
    #: answers the first and not the second, which is a real epistemic position
    #: and the one most real analysis occupies: the arithmetic is verified, the
    #: analytic choice is the analyst's and is shown to the reader.
    #:
    #: MEASURED, and this is why it exists: DABstep 2725 spent 18 steps entirely
    #: in `run_python` because matching fee rules to transactions -- lists that
    #: mean "any of these", nulls that mean "anything" -- is not expressible as
    #: an equi-join, so no harness-executed op could do the work. Tasks 1305 and
    #: 1464 only answered at all by writing a CSV and reading it back, which the
    #: provenance check now refuses. Without this tier, closing that hole leaves
    #: a whole class of question permanently unanswerable.


#: Evidence classes that can ground a factual claim. A model's own output is
#: excluded by construction: citing it would make the gate circular.
#:
#: SANDBOX_STDOUT is NOT here, and that is the whole point of this set. The
#: model writes the script, so its free `print()` output is the model's own
#: words wearing a subprocess as a costume:
#:
#:     run_python("print('pearson r = 0.9412 ... n = 99999')")
#:
#: `AgentLoop` closed that door for its own ledger and FOUR other routes kept it
#: open — `fact_checker_engine._semantic_gate` (which passes raw stdout as
#: `stdout=`), `orchestrator` (which stamps `groundingKind="sandbox_stdout"` on
#: every successful execution) and `projects._project_ledger` (which admits any
#: step carrying that stamp) each certified `r = 0.9412, n = 99999, 31.4%` at
#: confidence 1.0. A per-caller guard could not fix that, because the callers
#: were the problem; the rule belongs here, where every ledger passes.
#:
#: Sandbox output is not banned, it is made to earn its provenance: a script
#: that prints a `<<<LABRYNN_RESULT>>>` block is re-derived from the raw file by
#: `cross_check_measurement`, and the RESULT BLOCK — not the free text around
#: it — is what enters the ledger. Stdout is still RECORDED (it is context for
#: the next decision, and a denied observation must stay visible); it simply
#: cannot support an assertion.
GROUNDING_KINDS = frozenset({
    EvidenceKind.RESULT_BLOCK,
    EvidenceKind.DATASET_PROFILE,
    EvidenceKind.STATISTICAL_TEST,
    EvidenceKind.MODEL_METRIC,
    # A fetched file or a read document is not the model's own output, so citing
    # it is not circular — that is the only question grounding asks. It is still
    # the weakest member here: the publisher's number is taken on trust, and a
    # figure lifted by OCR carries a confidence the reader must be shown. Both
    # travel with the observation rather than being flattened into this set.
    EvidenceKind.EXTERNAL_SOURCE,
    # The harness enumerated the local workspace. This can ground claims about
    # files being present or absent without turning the model's prose into
    # evidence. It deliberately carries filenames rather than file contents.
    EvidenceKind.WORKSPACE_INVENTORY,
    # Admitted because the harness RAN IT, not because the model described it.
    # The procedure is the model's and travels with the observation so a reader
    # can see what was actually computed -- exactly as the OCR confidence and
    # the publisher's trust travel with EXTERNAL_SOURCE above.
    EvidenceKind.REPLAYED_DERIVATION,
})

#: Evidence classes that support a CAUSAL claim. Deliberately empty of every
#: correlational source. Labrynn runs pearson and ANOVA; neither licenses "X
#: causes Y", and no amount of significance changes that.
CAUSAL_KINDS: frozenset[EvidenceKind] = frozenset()

#: Grounding evidence THIS RUN DID NOT PRODUCE: a figure somebody else stated
#: and the harness read. Everything else in `GROUNDING_KINDS` the harness
#: computed itself.
#:
#: This is the same line `agent_loop._LOCAL_GROUNDING` already draws over
#: TOOLS — "measures something already here" against "goes and fetches it" —
#: pulled up to the evidence, which is where a VERDICT can read it. Both sides
#: ground; that is settled and this set does not touch it. What it decides is
#: which of three things a grounded figure is, and the three are different
#: claims about the world:
#:
#:     a source states it and nothing here measured it   -- REPORTED
#:     a source states it and something here measured it -- REPRODUCED
#:     this run measured it and no source here states it -- MEASURED
#:
#: MEASURED, at `4c500fe`: a paper's 1.02 and a recomputed 0.9016666667 come
#: back as byte-identical verdict objects apart from `text` and
#: `supporting_ref`, and `summary()` reports "All N checkable claim(s) traced
#: to recorded evidence" over both. A reproduction REPORT whose whole purpose
#: is to separate the two was certifying them as one thing.
#:
#: THE RULE FOR ADDING A MEMBER, because the set is a judgement and will be
#: extended: a kind belongs here when the harness did not compute the figure.
#: Not "we are less sure of it" — trust already travels with the observation.
#: `USER_SUPPLIED` would belong here on that rule and is absent only because it
#: is not in `GROUNDING_KINDS`, so it can never be cited.
REPORTED_KINDS = frozenset({EvidenceKind.EXTERNAL_SOURCE})


#: The delimiters a sandbox script prints its structured result between.
_RESULT_BLOCK_RE = re.compile(
    r"<<<LABRYNN_RESULT>>>(.*?)<<<(?:END|END_LABRYNN_RESULT)>>>",
    re.DOTALL,
)


def _narrowed_to_result_block(evidence: "Evidence") -> "Evidence":
    """Keep only the RESULT BLOCK of a step recorded as one.

    A caller that verified a step's result block stamps the whole step —
    including every free `print()` around the block — as RESULT_BLOCK. That
    hands the model back the laundering channel `GROUNDING_KINDS` just closed:
    print six invented figures beside one honest block and the whole lot
    grounds. What was re-derived is the block, so the block is what grounds.
    Text with no block in it is left alone (callers that pass the parsed block
    itself, which is the normal path).
    """
    blocks = _RESULT_BLOCK_RE.findall(evidence.content or "")
    if not blocks:
        return evidence
    kept = [_block_without_passengers(b) for b in blocks]
    return Evidence(evidence.kind, "\n".join(kept), evidence.ref_id, evidence.meta)


def _block_without_passengers(block_text: str) -> str:
    """Drop the keys of a result block that NOTHING re-derived.

    `add_test` applies this rule to a block handed over as a dict. A block that
    reaches the ledger as TEXT — which is how every persisted step arrives,
    since `api/projects.py` stamps the step's stdout as RESULT_BLOCK evidence —
    skipped it entirely, so one honest cross-checked statistic carried every
    other number in the same block into the grounding pool:

        {"r":0.2957,"p_value":0.0031,"n":1196,      <- re-derived from the file
         "churn_lift_pct":31.4,"enterprise_gap":0.9412,
         "annual_revenue_at_risk":847000}          <- invented, and certified

    The keys `cross_check_measurement` can re-derive are a fixed, small set, so
    a block with no explicit stamp is narrowed to exactly those; a stamped one
    is narrowed to what the stamp names. Non-JSON text is left alone — it
    carries no keys to filter and the caller's other guards apply.
    """
    try:
        parsed = json.loads(block_text)
    except Exception:
        return block_text
    if not isinstance(parsed, dict):
        return block_text
    stamped = parsed.get(VERIFIED_KEYS_FIELD)
    allowed = ({str(k) for k in stamped} if isinstance(stamped, (list, tuple, set))
               else _cross_checkable_keys())
    return json.dumps({
        k: v for k, v in parsed.items()
        if k in allowed or k in _STRUCTURAL_RESULT_KEYS
    })


def _is_interventional(e: "Evidence") -> bool:
    """Does THIS observation record an experiment rather than an observation?

    One definition, asked two ways: `has_interventional_evidence` asks whether
    ANY item satisfies it, and the causal judge's `supporting_ref` asks WHICH.
    A second copy of the test is how a citation comes to point at an item that
    does not licence the verdict attached to it.
    """
    return (e.kind in CAUSAL_KINDS
            or str(e.meta.get("design", "")).lower()
            in ("interventional", "randomized", "experimental"))


def _measured_scalars(e: "Evidence") -> list[float]:
    """The scalars ONE evidence item measured. See `EvidenceLedger.measured_numbers`,
    which is the union of these and was the only caller until the claim-to-evidence
    edge needed to ask the same question of a single item -- so that a derivation
    can name the observation it derived FROM rather than the pool it searched."""
    out: list[float] = []

    def scalars(value: Any) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            out.append(float(value))
        elif isinstance(value, str):
            try:
                out.append(float(value.strip().rstrip("%")))
            except ValueError:
                return
        elif isinstance(value, dict):
            for k, v in value.items():
                if k not in _NON_MEASUREMENT_META:
                    scalars(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                scalars(v)

    if e.kind in (EvidenceKind.STATISTICAL_TEST, EvidenceKind.MODEL_METRIC):
        for key, value in (e.meta or {}).items():
            if key in _NON_MEASUREMENT_META or str(key).startswith("_"):
                continue
            scalars(value)
    elif e.kind is EvidenceKind.DATASET_PROFILE:
        # The profiler's own counts are measurements; its sample values are the
        # data, and the data is not a finding.
        scalars((e.meta or {}).get("rowCount"))
    return out


#: How far past a ranked candidate's own label the cell measured FOR it can sit.
#:
#: `agent_loop._obs` renders an observation as TOON or as indented JSON,
#: whichever is smaller, decided per observation. In the first the cell is on
#: the label's own line (`<label>,61.4`); in the second it is two lines below
#: it (`"<group col>": "<label>",` then `"<measure col>": 61.4`). This window
#: reaches the cell under both WITHOUT this module re-describing a rendering it
#: does not own.
#:
#: ponytail: a window, not a parser. If it is generous, the neighbouring
#: candidate's cell or the counter after the table joins the operand pool, and
#: both of those are already admissible here (another group's mean is the same
#: measurement; a count is what the profile arm above admits). If it were a
#: parser, `compact.encode_if_smaller`'s output would have a second description
#: living in the one module whose job is to not lie about provenance. Upgrade
#: path: `agent_loop` carrying the cells in the ranking item's own meta, after
#: which this reader and its window go.
_AGGREGATE_CELL_WINDOW = 64


def _aggregate_cells(content: str, candidates: Iterable[str]) -> list[float]:
    """The figures a grouped aggregate measured FOR the candidates it ranked.

    Bounded to the SPAN of the result table -- from the first candidate's label
    to a window past the last -- so the observation's operation log, its flow
    report and the model's own filter constants stay out. MEASURED on a real
    `transform_data` join+aggregate: the whole observation carries 33 numbers
    and this span carries the 3 group means.

    Fails CLOSED and silently. A result preview dropped for width ("The 18
    result row(s) are too wide to include here") carries no labels, so
    `_ranking_labels` records none and nothing is admitted -- the same refusal
    the gate makes today, rather than a guess at a table nobody can read.
    """
    spots = [content.find(str(c)) for c in candidates
             if str(c) and str(c) in (content or "")]
    if not spots:
        return []
    return _numbers_in(content[min(spots):max(spots) + _AGGREGATE_CELL_WINDOW])


@dataclass(frozen=True)
class Evidence:
    """One thing the harness observed."""

    kind: EvidenceKind
    content: str
    ref_id: Optional[str] = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def can_ground(self) -> bool:
        return self.kind in GROUNDING_KINDS


class EvidenceLedger:
    """Everything observed this run. Claims may cite nothing outside it."""

    def __init__(self, items: Optional[Iterable[Evidence]] = None) -> None:
        self._items: list[Evidence] = list(items or [])
        # Names known to exist without anything being citable about them. See
        # `learn_columns`.
        self._vocabulary: list[str] = []
        self._number_cache: Optional[list[float]] = None
        self._text_cache: Optional[str] = None

    def add(self, evidence: Evidence) -> None:
        if evidence.kind is EvidenceKind.RESULT_BLOCK:
            evidence = _narrowed_to_result_block(evidence)
        self._items.append(evidence)
        self._number_cache = None
        self._text_cache = None

    def learn_columns(self, names: Iterable[str]) -> None:
        """Names that EXIST, from a file whose figures are not citable.

        A column name is not a measurement. When the harness refuses to ground a
        step because the file was authored by the model, it drops the figures —
        and dropping the names with them makes the gate say something false:

            no column named 'otif_drop' exists in the attached dataset

        about a column the harness had just read off disk. That is verbatim the
        verdict `test_derived_columns_are_citable` exists to stop (17 blocking
        verdicts on alpha 05A, 6 on 08A), and it blocks the ENTITY claim, so the
        run is filed UNCERTIFIED with no figure involved at all.

        Kept OUT of `_items` on purpose: vocabulary is not evidence. It reaches
        `known_columns` and nothing else — not `grounding_text`, not
        `measured_numbers`, not `has_grounding` — so a refused file can name its
        columns and still ground nothing.
        """
        for name in names or []:
            if str(name) not in self._vocabulary:
                self._vocabulary.append(str(name))

    def disclose_provenance(self, start: int, meta: dict[str, Any]) -> None:
        """Stamp rows recorded from `start` with how their source was verified.

        The admitting caller knows the file was model-authored and replayed;
        without this, a ranking measured over a CSV the model built from a
        script carries exactly the same meta as one measured over the user's own
        upload, and no reader can tell them apart. `Verdict.as_meta` is "what
        travels with the evidence, so a reader sees the procedure" — this is the
        travelling.

        Under ONE underscore-prefixed key, not merged flat: `measured_numbers`
        treats every non-underscore meta value on a test row as a figure the
        harness vouches for, so a flat merge would enter `producedAtStep: 4`
        into the grounding pool as the measurement 4.
        """
        if not meta or start >= len(self._items):
            return
        for i in range(start, len(self._items)):
            e = self._items[i]
            self._items[i] = replace(e, meta={**e.meta, "_provenance": meta})
        self._number_cache = None
        self._text_cache = None

    def add_stdout(self, stdout: str, ref_id: Optional[str] = None) -> None:
        """Record what a script printed. This is CONTEXT, never grounding.

        See `GROUNDING_KINDS`: the model wrote the script, so its free output is
        the model's own assertion. Kept in the ledger because a denied
        observation must stay visible, and dropped from `grounding_text()`
        because citing it would make the gate circular.
        """
        if stdout:
            self.add(Evidence(EvidenceKind.SANDBOX_STDOUT, stdout, ref_id))

    def add_profile(self, profile: dict[str, Any]) -> None:
        """Record a dataset profile: its column names become the entity universe."""
        if not profile:
            return
        columns = [str(c.get("name")) for c in profile.get("columns", []) if c.get("name")]
        # The LEVELS of a categorical column are part of the entity universe.
        # `enterprise` is not a hallucinated column, it is a VALUE of plan_tier —
        # and the gate used to report it CONTRADICTED ("no column named
        # 'enterprise' exists") on a correct answer. The profile has carried
        # sampleValues since DataEngine wrote it; only this line was missing.
        # LEVELS first, samples second.
        #
        # That earlier fix used `sampleValues`, which is five rows off the top —
        # so it worked when the level happened to appear early and failed
        # otherwise. MEASURED, alpha 13B: `app_channel` holds exactly three
        # levels (branch, broker, web) and its first five rows are
        # ['web','broker','web','web','web']. A correct answer about branch
        # applications was refused with "no column named 'branch' exists",
        # and the profiler had known there were three all along.
        #
        # Samples are still merged in: a column too wide for `levels` still
        # contributes the values it showed, which is strictly better than
        # nothing and is what the old behaviour was.
        values: dict[str, list[str]] = {}
        for column in profile.get("columns", []):
            name = str(column.get("name") or "")
            observed = [str(v) for v in (column.get("levels") or [])]
            observed += [str(v) for v in (column.get("sampleValues") or [])
                         if str(v) != "null"]
            if name and observed:
                values[name] = sorted(set(observed))
        self.add(Evidence(
            kind=EvidenceKind.DATASET_PROFILE,
            content=" ".join(
                [str(profile.get("fileName") or "")]
                + columns
                + [str(profile.get("rowCount") or ""), str(profile.get("columnCount") or "")]
            ),
            ref_id=str(profile.get("fileName") or "dataset"),
            meta={"columns": columns, "rowCount": profile.get("rowCount"), "values": values},
        ))

    def add_test(
        self,
        result: dict[str, Any],
        ref_id: Optional[str] = None,
        columns: Optional[Iterable[str]] = None,
        verified_keys: Optional[Iterable[str]] = None,
    ) -> None:
        """Record a statistical test. `design` marks it observational unless the
        caller can prove otherwise — the default must be the weaker claim.

        `verified_keys` is the anti-laundering control. A result block printed by
        a model-authored script is checked by re-deriving ONE statistic from the
        raw file; agreement on that statistic says nothing about the other keys
        in the same block. Admitting the whole dict certified this:

            {"feature":"tickets","target":"tickets","r":1.0,   <- trivially true
             "n":99999,"p_value":1e-30,"churn_lift_pct":31.4,"r_tickets_churn":0.9412}

        — one degenerate self-correlation laundering four fabricated figures.
        So the numbers a block contributes to the ledger are exactly the ones
        some check re-derived. `cross_check_measurement` stamps that list onto
        the block it verified (`_labrynn_verified_keys`), which is why the
        existing call sites get the fix without passing anything; a caller that
        computed the whole dict itself (the harness's own multivariate fit)
        passes nothing and vouches for all of it, as before.
        """
        if not result:
            return
        if verified_keys is None:
            stamped = result.get(VERIFIED_KEYS_FIELD)
            verified_keys = stamped if isinstance(stamped, (list, tuple, set)) else None
        if verified_keys is not None:
            allowed = {str(k) for k in verified_keys} | _STRUCTURAL_RESULT_KEYS
            result = {k: v for k, v in result.items() if k in allowed}
        # The result block is parsed from sandbox STDOUT, which also carries data
        # the user supplied — a CSV category label can contain a forged block.
        # So the keys that decide whether causal, universal, temporal and
        # superlative claims are licensed are NOT taken from it. They are set
        # here, by the harness, to what the harness can actually vouch for:
        # every test it runs is observational, on a sample, at one time point.
        # Without this, a crafted cell value granted itself "design":"randomized"
        # and certified "the plan tier causes churn for all customers".
        vouched = {k: v for k, v in result.items() if k not in _UNTRUSTED_RESULT_KEYS}
        # Which columns this test actually held together. A claim about the joint
        # behaviour of three columns is not answered by a test over two of them,
        # and this set is what makes that checkable. `columns` is the harness's
        # own word for it; the result-block fallback is intersected with the
        # profiled columns in `measured_column_sets`, so a forged block can
        # never widen the universe beyond real columns.
        measured = [str(c) for c in (columns or []) if c]
        if not measured:
            measured = [str(result[k]) for k in ("feature", "target") if result.get(k)]
            measured += [str(c) for c in (result.get("controls") or []) if c]
            if result.get("stratify_by"):
                measured.append(str(result["stratify_by"]))
        # STRUCTURAL keys survive the verified-keys filter because the ledger
        # needs them to know WHICH COLUMNS the test held together — but they are
        # free text, and every digit in a free-text value used to enter the
        # grounding pool through this line. `unverified_keys` reported `[]`
        # while four fabricated figures rode in on
        #     "reason": "churn lift 31.4% across 99999 observations; r=0.9412"
        # A key that NAMES what was measured contributes no measurement, so it
        # contributes no numbers: the content is built from the keys that
        # actually carry a figure someone re-derived.
        self.add(Evidence(
            kind=EvidenceKind.STATISTICAL_TEST,
            content=" ".join(
                f"{k}={v}" for k, v in result.items()
                if k not in _STRUCTURAL_RESULT_KEYS and not str(k).startswith("_")
            ),
            ref_id=ref_id,
            meta={**vouched, "design": "observational", "measured_columns": measured},
        ))

    # -- views ---------------------------------------------------------
    @property
    def items(self) -> list[Evidence]:
        return list(self._items)

    # -- the claim-to-evidence edge -------------------------------------
    def ref_for(self, evidence: Evidence) -> str:
        """The stable id of one recorded observation.

        `Evidence.ref_id` where the producer minted one -- twelve call sites do
        -- and otherwise the item's kind and position, which is stable for a
        given ledger and is still a real address: `by_ref` resolves it back.
        Returning None for an unnamed item would have made the edge exist only
        for the producers that happened to name themselves, which is the
        "correct by accident of the caller" shape this file keeps finding.
        """
        if evidence.ref_id:
            return str(evidence.ref_id)
        for i, e in enumerate(self._items):
            if e is evidence:
                return f"{evidence.kind.value}#{i}"
        return evidence.kind.value

    def ref_of(
        self,
        matches: Callable[[Evidence], bool],
        *,
        rank: Optional[Callable[[Evidence], Any]] = None,
    ) -> Optional[str]:
        """The id of the recorded observation that satisfies `matches`, or None.

        THE PREDICATE IS THE JUDGE'S OWN TEST, passed in by the judge, so the
        binding cannot disagree with the verdict it is attached to. A second,
        looser copy of "what grounds this" is how a citation starts pointing at
        the wrong row.

        `rank` ORDERS THE ACCEPTED, IT DOES NOT ADMIT ANYTHING. It is applied
        strictly to the items `matches` already returned True for, so no
        ranking can reach an observation the verdict does not stand on, and no
        ranking can refuse one it does — the set is fixed before the order is
        chosen. That separation is what keeps the citation and the verdict the
        same answer; a resolver that did its own search could find a better
        row than the judge's and cite a claim the judge never made.

        THE ORDER IS STABLE, so where `rank` cannot tell two observations apart
        the earlier record still wins — the same-step/tool fallback, unchanged,
        and the behaviour of every caller that passes no `rank` at all.

        Not the unique match, still. `_fuller_record` demands uniqueness because
        it NAMES A VALUE the answer did not write, and naming the wrong
        measurement is a lie; this names a SOURCE that carries the thing. What
        `rank` buys is that when three observations carry it, the one cited is
        the one that carries it BEST rather than the one recorded FIRST —
        MEASURED at `b19bea2`: a figure of 0.11 cited to a dataset profile
        holding no 0.11, over the ranking that recorded 0.11484708, because the
        profile was item 0.
        """
        accepted = [e for e in self._items if matches(e)]
        if not accepted:
            return None
        if rank is not None:
            accepted.sort(key=rank)
        return self.ref_for(accepted[0])

    def by_ref(self, ref: Optional[str]) -> Optional[Evidence]:
        """The observation a `supporting_ref` points at. The edge, traversed.

        This is the half that makes the binding ANSWERABLE rather than merely
        recorded: given a verdict, a caller gets the evidence back -- content,
        kind and meta -- without parsing prose or guessing.
        """
        if not ref:
            return None
        for i, e in enumerate(self._items):
            if self.ref_for(e) == ref:
                return e
        return None

    def grounding_text(self) -> str:
        """Concatenated content of every evidence item that may ground a claim."""
        if self._text_cache is None:
            self._text_cache = "\n".join(e.content for e in self._items if e.can_ground)
        return self._text_cache

    @property
    def has_grounding(self) -> bool:
        """Did this run observe ANYTHING a claim may rest on?

        A property of the RUN, not of a sentence — no parsing, so it holds for
        an answer the claim extractor finds nothing in (a bare proper noun, a
        one-word verdict), which is exactly where `certifiable` stops
        discriminating. See `AgentLoop`'s finish gate, which refuses an
        assertion from a run this returns False for.

        Not `bool(grounding_text())`, and not `any(e.can_ground ...)` either:
        the first is truthy for two admitted items with EMPTY content, which
        join to "\\n" and ground nothing, and the second admits that same pair
        one step earlier. `add` does not filter empty content the way
        `add_stdout` does, so a grounding tool that returned nothing would
        otherwise register as an observation. The content is the evidence.
        """
        return any(e.can_ground and e.content.strip() for e in self._items)

    @property
    def has_non_inventory_grounding(self) -> bool:
        return any(
            e.kind is not EvidenceKind.WORKSPACE_INVENTORY
            and e.can_ground and e.content.strip()
            for e in self._items
        )

    def numbers(self) -> list[float]:
        if self._number_cache is None:
            self._number_cache = _numbers_in(self.grounding_text())
        return self._number_cache

    def reports_anything(self) -> bool:
        """Did this run READ a figure it did not compute? See `REPORTED_KINDS`.

        Asked before the two pools below are built, so a run that read no
        source pays nothing for a distinction it cannot make -- which is every
        run in the stored corpus today.
        """
        return any(e.kind in REPORTED_KINDS and e.content.strip()
                   for e in self._items if e.can_ground)

    def numbers_from(self, kinds: Iterable[EvidenceKind]) -> list[float]:
        """The figures carried by the grounding evidence of these kinds only.

        `numbers()` split by provenance, and split HERE rather than at the
        caller for the reason `_number_candidates` gives about the unit swap:
        one owner. `numbers()` is `_numbers_in` over the joined content of the
        groundable items, this is the same over a subset of them, and the "\\n"
        join cannot create or destroy a number -- so the two pools partition
        the one the judge used and neither can admit a figure the judge did
        not see.
        """
        wanted = frozenset(kinds)
        return _numbers_in("\n".join(
            e.content for e in self._items if e.can_ground and e.kind in wanted))

    def measured_numbers(self) -> list[float]:
        """The scalars the harness itself MEASURED — the only legal operands of
        a derivation.

        `numbers()` is every figure in the grounding text, which includes a
        dataset profile's raw sample values and per-column min/max/mean: ~150
        arbitrary numbers. `_is_derived_number` searches every pair of them
        under eight operations, so that pool certified **65-96% of randomly
        fabricated figures** as "derived from recorded observations" — the
        numeric verdict was close to unfalsifiable, and it got WORSE the more
        honest evidence the run recorded.

        Arithmetic over raw cell values is not a derivation of a finding, it is
        a search. A measurement is a scalar a recorded TEST reported or a count
        the profiler took, and that pool is both an order of magnitude smaller
        and made entirely of numbers the harness stands behind.
        """
        out: list[float] = []
        for e in self._items:
            out.extend(_measured_scalars(e))
        return list(dict.fromkeys(out))

    def ranked_cells(self, e: Evidence) -> list[float]:
        """The cells THIS item's own grouped aggregate measured for its groups.

        A third class of harness-computed scalar, and one `measured_numbers`
        above admits nothing of. MEASURED on a live `gpt-oss-20b` run
        (`ledgers/FIELD_11.md`): the harness joined, aggregated three group
        means, the gate GROUNDED two of them in one answer, refused their
        DIFFERENCE twice -- "is not a difference, ratio or percentage of two of
        them" -- and then certified the sentence *"the exact margin between the
        top two rooms cannot be derived from the available files"*. That
        sentence is false of the run and was true only of this pool. On the
        real evidence `measured_numbers()` for an aggregate is `[]`, not even
        its row count: `transform_data`'s meta spells the count `rowsOut` and
        the profile arm reads only `rowCount`. So "which group leads, and by
        how much" was underivable by construction.

        WHY A CELL IS A MEASUREMENT AND A PROFILE'S SAMPLE VALUE IS NOT, which
        is the line `measured_numbers` draws and this does not cross. The
        profiler dumps every column of a file nobody asked a question about --
        ~150 arbitrary numbers, and a pool made of them certified 65-96% of
        fabrications. An aggregate's output row IS the answer to the question
        the run asked: one row per group, every group measured the same way, by
        the harness, over the user's own rows. It is the same thing a recorded
        TEST's scalar is, reached by a different tool.

        KEYED ON THE PRODUCT'S OWN RANKING STAMP, never on the word "aggregate"
        in an op log. `agent_loop` sets `meta["ranking"]` only for an aggregate
        with a `by`, two or more surviving groups, NO row-selecting op anywhere
        in the pipeline, and a table matching the file it actually wrote -- the
        scope checks that exist so "the highest of any X" cannot be certified
        over a subset. A rule of my own asking merely "did an aggregate run"
        would admit every case those checks were written to refuse.

        THE JOIN IS BY STEP, because the stamp and the figures live in
        DIFFERENT evidence items. One `transform_data` step records up to
        three: a column list whose meta carries the op log, this ranking
        sentence whose meta carries the candidate labels, and the step's
        observation, which carries the result table in its CONTENT and has no
        meta at all. Verified against a real join+aggregate rather than a
        fixture -- `ledgers/BUILD_GATE2.md` has the three items as they come
        out. So the figures are read off the sibling sharing this item's step
        ref and the ranking item answers for them, which also makes it the
        `supporting_ref` a derivation cites: `step-N:transform_data:ranking` is
        the right address for "the order over these candidates is recorded".

        ponytail: ceiling, declared. A model can route a constant it chose into
        this pool -- `derive fee = 73.418`, then aggregate -- and two such
        constants make their difference derivable. It buys no new certification
        of the constant itself, which already grounds by appearance in the
        grounding text, and the pool stays bounded by the group count. Closing
        it needs provenance on a derived column, which is `agent_loop`'s side.
        """
        if not (e.can_ground and (e.meta or {}).get("ranking")):
            return []
        candidates = [str(c) for c in (e.meta or {}).get("ranked_candidates") or []]
        step = str(e.ref_id or "").rsplit(":ranking", 1)[0]
        if not candidates or not step:
            return []
        out: list[float] = []
        for other in self._items:
            if other is not e and other.can_ground and other.ref_id == step:
                out.extend(_aggregate_cells(other.content, candidates))
        return list(dict.fromkeys(out))

    def margin_operands(self, e: Evidence) -> list[float]:
        """The cells of THIS ranking a margin may be taken between.

        THE LEADER, THE RUNNER-UP AND THE LAST, and not the rest of the table.
        Those are the three positions a ranking sentence names -- two of them
        are the ones `_ranking_labels` itself records (`ranked_top`,
        `ranked_bottom`) and the third is the one the question asks for ("by how
        much does it lead the NEXT one?").

        MEASURED, AND THE REASON IS QUADRATIC. A margin pool's false-
        certification rate tracks its number of DISTINCT pairwise differences,
        which grows as n^2/2. Over 20 ledgers of irregular group means, drawing
        400 fabrications each:

            cells   distinct differences   false certification (mean / worst)
                3                      3            0.41%  /  1.25%
                8                     28            3.31%  /  5.00%
               12                     66            5.72%  /  7.50%
               20                    190           11.21%  / 13.75%

        An aggregate carries up to 20 cells, because `data_engine`'s
        `RESULT_PREVIEW_ROWS` is 20 and above it the `result` key is dropped
        from the observation entirely -- so `_ranking_labels` records no
        candidates and nothing is admitted at all. Unreduced, then, a wide
        aggregate would hand the gate a 11% hole, against a product baseline of
        0.75%. Reduced to three the pool costs 0.41% whatever the group count,
        which is the only way this does not get worse the more groups a run
        measures -- the shape of regression `measured_numbers` was written to
        close in the first place.

        ponytail: ceiling, declared and priced. A margin between two MID-TABLE
        groups ("the fifth leads the seventh by ...") is refused. The protocol's
        question and FIELD_11's defect are both about the leader; admitting the
        middle costs 5.72% at twelve groups and buys a sentence nobody asked
        for. Upgrade path: a uniqueness test -- refuse a "derivation" whose
        window holds more than one candidate expression, which is the rule
        `_recorded_near` already applies one judge over -- would let the whole
        table back in, and it needs its own measurement.

        `ranked_top` IS THE GATE ON THE QUANTITY, not decoration. It is
        recorded only when the aggregate had exactly ONE measure to be first
        by; with two, `_ranking_labels` returns the candidate labels alone and
        the cells in the span are two different quantities interleaved, which
        cannot be ordered and must not be subtracted from each other.
        """
        if not (e.meta or {}).get("ranked_top"):
            return []
        cells = sorted(self.ranked_cells(e), reverse=True)
        if len(cells) < 2:
            return []
        return list(dict.fromkeys([cells[0], cells[1], cells[-1]]))

    def margin_pools(self) -> list[list[float]]:
        """Every recorded ranking's margin operands, as SEPARATE pools.

        SEPARATE FROM `measured_numbers()`, AND MEASURED RATHER THAN PREFERRED.
        Merged into it the same cells take the false-certification rate on 400
        randomly drawn fabrications per domain from **0.75% to 5.38%** -- 15
        pairs where there were 3, and cross-kind pairs (a group mean against a
        recorded `n`) whose ratios pile up in the 90-130 band that a bare
        integer claim's half-unit tolerance then catches. As their own pool,
        searched for a DIFFERENCE only and reduced by `margin_operands`, the
        same figures cost **0.88%** end to end, and the whole of that delta --
        ONE fabrication in 800 -- is a bare integer: on every shape a margin is
        actually written in (two decimals, one decimal) the added rate is 0 of
        600. `ledgers/BUILD_GATE2.md` carries both runs and the arms they came
        from.
        """
        return [cells for cells in (self.margin_operands(e) for e in self._items)
                if len(cells) > 1]

    def known_columns(self) -> set[str]:
        cols: set[str] = {str(c).lower() for c in self._vocabulary}
        for e in self._items:
            for c in e.meta.get("columns", []) or []:
                cols.add(str(c).lower())
        return cols

    def measured_columns_original(self) -> list[str]:
        """Columns the harness MEASURED something about, spelled as the file does.

        `known_columns` merges two different facts: names the harness has merely
        SEEN (`_vocabulary`, kept so a refused file's columns still exist for the
        entity gate) and names it has measured. Existence is the right test for
        "does this column exist"; it is the wrong test for licensing a CLAIM
        CLASS.

        MEASURED: a refused file's column name completed `_judge_temporal`'s
        "the sentence names a known column" condition, so a legitimate time
        measurement over the user's data plus a column copied off a fabrication
        certified "the invented drop fell through the period" — a trend about a
        column no dataset has.
        """
        out: list[str] = []
        for e in self._items:
            for c in e.meta.get("columns", []) or []:
                if str(c) not in out:
                    out.append(str(c))
        return out

    def known_columns_original(self) -> list[str]:
        """Column names as the file spells them — needed to build the prose
        surface forms ("plan_tier" -> "plan tier"), which lower-casing loses."""
        out: list[str] = list(self._vocabulary)
        for e in self._items:
            for c in e.meta.get("columns", []) or []:
                if str(c) not in out:
                    out.append(str(c))
        return out

    def columns_by_file(self) -> dict[str, list[str]]:
        """Columns grouped by the source that recorded them.

        `known_columns` merges every profile into one universe, which is the
        right shape for "does this name exist anywhere" and the wrong shape for
        "does THIS FILE have it" — and an absence claim is always about a named
        file. Keeping the grouping also lets a verdict say WHERE the column the
        answer denied actually is, which is the only part of the refutation a
        model can act on.
        """
        out: dict[str, list[str]] = {}
        for e in self._items:
            columns = [str(c) for c in (e.meta.get("columns") or []) if c]
            if columns:
                out.setdefault(str(e.ref_id or "the profiled dataset"), []).extend(columns)
        if self._vocabulary:
            out.setdefault("a file this run read", []).extend(self._vocabulary)
        return out

    def profiled_files(self) -> set[str]:
        """The files this run actually took a profile of, by base name."""
        return {
            str(e.ref_id).replace("\\", "/").rsplit("/", 1)[-1].lower()
            for e in self._items
            if e.kind is EvidenceKind.DATASET_PROFILE and e.ref_id
        }

    def known_values(self) -> dict[str, set[str]]:
        """Observed level values per column — the other half of the entity universe."""
        out: dict[str, set[str]] = {}
        for e in self._items:
            for column, samples in (e.meta.get("values") or {}).items():
                out.setdefault(str(column).lower(), set()).update(
                    str(v).strip().lower() for v in samples
                )
        return out

    def measured_column_sets(self) -> list[set[str]]:
        """Every set of columns some recorded test held together, lower-cased.

        Intersected with the profiled columns so a result block parsed out of
        stdout — which carries user data — can never name a column into
        existence, only reference one the harness already profiled.
        """
        known = self.known_columns()
        out: list[set[str]] = []
        for e in self._items:
            measured = {str(c).strip().lower() for c in (e.meta.get("measured_columns") or [])}
            if known:
                measured &= known
            if len(measured) >= 2:
                out.append(measured)
        return out

    def has_interventional_evidence(self) -> bool:
        """True only if something recorded an experiment, not an observation."""
        return any(_is_interventional(e) for e in self._items)

    def time_points(self) -> int:
        """How many distinct periods the evidence covers. A trend needs >= 2."""
        return max((int(e.meta.get("time_points", 0) or 0) for e in self._items), default=0)

    def population_is_complete(self) -> bool:
        """True if some evidence covers the whole population, licensing 'all'/'none'.

        STILL FALSE ON EVERY RUN, and that is correct rather than broken.
        Nothing in this harness produces `full_population` (`agent_loop.py`
        says so in its own routing map, in capitals) and a file is not a
        population. MEASURED over the 134 recorded gate results: of 12
        `universal` verdicts, **0 carry a supporting_ref** — 7 refused, 4
        rescued by a negation, 1 by a hedge. This arm has never once fired.
        It is kept because the day a producer records a true census of a
        population, this is where it is asked.

        `censused_file_ref` is the narrower question that CAN be answered, and
        it is answered separately so this one keeps meaning what it says.
        """
        return any(bool(e.meta.get("full_population")) for e in self._items)

    def censused_file_ref(self) -> Optional[str]:
        """The profile that enumerated every row of a file, if one was taken.

        A DATASET_PROFILE is a CENSUS OF ITS FILE: `rowCount` is every row and
        the per-column `nullCount` is a count over every one of their values.
        That is strictly weaker than `population_is_complete` — it licenses
        nothing about the world the file samples — and it is the only complete
        enumeration this harness actually performs.

        NO NEW META KEY, AND NO PRODUCER CHANGE. `rowCount` has been on the
        profile since `add_profile` was written; nobody ever asked it this
        question. A producer that must opt in is a producer that will forget
        to, which is the shape `GROUNDING_KINDS` keeps paying for.
        """
        return self.ref_of(
            lambda e: (e.kind is EvidenceKind.DATASET_PROFILE
                       and e.meta.get("rowCount") is not None))


# ======================================================================
# CLAIMS
# ======================================================================
class ClaimKind(str, Enum):
    NUMERIC = "numeric"
    #: An assertion about the JOINT behaviour of two or more dataset columns.
    #: This class exists because 87% of real research prose contains no figure
    #: and no trigger word — "the sign reverses inside each tier", "the model
    #: adds nothing once tenure is in the specification" — and was therefore
    #: invisible to the gate, which then reported safe=True over it.
    RELATIONAL = "relational"
    #: A declarative sentence that names something in the data and produced no
    #: other claim at all. Not a claim CLASS — a hole in the coverage, made
    #: visible. 92% of ordinary-English unlicensed assertions carry no trigger
    #: word from any of the four lexicons ("is rooted in", "tops the list",
    #: "bar none", "tapered off"), and the answer to that cannot be a 25th
    #: synonym: a better writer simply picks the 26th. What those sentences DO
    #: have is a subject taken from the user's own data and nothing recorded
    #: that settles them, and that is checkable without any vocabulary.
    ASSERTION = "assertion"
    ENTITY = "entity"
    #: A NEGATIVE existence claim: "the data does not contain a <field>".
    #:
    #: ENTITY is its mirror image and cannot stand in for it. ENTITY asks
    #: "does this name exist?" and refutes the sentence when it does not --
    #: which, inside an absence clause, is the sentence AGREEING with it. The
    #: polarity was never read, so a false "I cannot" and a true one produced
    #: the same verdict shape, and the load-bearing clause of every refusal was
    #: judged by the words around it ("because", a year) instead of by the
    #: profile the run was holding.
    ABSENCE = "absence"
    SUPERLATIVE = "superlative"
    CAUSAL = "causal"
    UNIVERSAL = "universal"
    TEMPORAL = "temporal"


#: Kinds that may be GROUNDED and may never be the claim that CERTIFIES.
#:
#: NOT a list of kinds. A PROPERTY, named here because it has been written as a
#: list of ONE — `kind is not ClaimKind.ENTITY` — since the third costume, and
#: the second member arrived the moment a judge was allowed to ground it.
#:
#: THE PROPERTY: the claim's SUBJECT IS A NAME THE WRITER CHOSE, and the profile
#: settles it either way. Grounding such a claim says the name is in the data
#: (ENTITY) or that it is not (ABSENCE). Neither says anything about the DATA,
#: and both are satisfiable by any text that cares to write one — which is
#: exactly what made narration certify, "every question contains a noun from its
#: own data". An absence is that sentence with a minus sign: any string nobody
#: has is missing from every profile, so a certifying absence would let an
#: answer manufacture a badge for any refusal it cared to write.
#:
#: `_judge_absence` has carried that second sentence in prose since it was
#: written, and enforced it through the VERDICT door by refusing GROUNDED
#: outright — which also refused to report a decision it had already made. F2
#: separated the two doors for `withdrawn`; this is the same separation for the
#: same reason, and it is what lets the absence judge say what it found.
#:
#: WHICH WAY A NEW KIND DEFAULTS is unchanged: `certifiable`'s note stands, a
#: new kind certifies unless it is put here, and putting one here is a claim
#: about its SUBJECT, not about how much we trust it.
_NON_CERTIFYING_KINDS = frozenset({ClaimKind.ENTITY, ClaimKind.ABSENCE})


class Provenance(str, Enum):
    """WHOSE figure a grounded claim rests on. Three answers, not two.

    A verdict says a claim traced to recorded evidence. It has never said
    whether the evidence is a number somebody else published or a number this
    run computed, and those are different things to tell a reader -- the whole
    point of a reproduction is that they can disagree.

    Orthogonal to `Verdict` on purpose. This does not decide whether a claim
    is supported; it says what supports it. Nothing here blocks, nothing here
    denies certification, and an ungrounded claim has no provenance at all
    because there is nothing to attribute.
    """

    #: A source this run READ carries the figure, and no observation this run
    #: computed does. "The paper reported X." It is grounded -- citing a
    #: document is not circular, which is the only question grounding asks --
    #: and this run has not confirmed it.
    REPORTED = "reported"
    #: A source this run read carries it AND an observation this run computed
    #: carries it. "Labrynn reproduced X."
    REPRODUCED = "reproduced"
    #: An observation this run computed carries it and no source read here
    #: does. "Labrynn measured X." The ordinary case, and the one every run in
    #: the stored corpus produces.
    MEASURED = "measured"


class Verdict(str, Enum):
    GROUNDED = "grounded"            # traced to recorded evidence
    UNGROUNDED = "ungrounded"        # asserted with nothing behind it
    CONTRADICTED = "contradicted"    # evidence says otherwise
    UNVERIFIABLE = "unverifiable"    # not checkable by this engine; not a pass


@dataclass(frozen=True)
class Claim:
    kind: ClaimKind
    text: str            # the span as written
    span: tuple[int, int]
    detail: str = ""     # what specifically needs support
    # The full source text. A claim cannot be judged from its own span alone:
    # "causes" means the opposite inside "does not establish that X causes Y",
    # and only the surrounding clause reveals that.
    context: str = ""


@dataclass(frozen=True)
class ClaimVerdict:
    claim: Claim
    verdict: Verdict
    reason: str
    supporting_ref: Optional[str] = None
    #: An UNRESOLVED ASSERTION: the text asserts this, and nothing recorded
    #: settles it. Distinct from an UNVERIFIABLE that is a stated LIMITATION
    #: ("no trend can be inferred", "confounders may drive both") — there the
    #: writer is declining to assert, which is the writing this gate exists to
    #: reward. Both are surfaced and neither blocks; only this one denies
    #: CERTIFICATION, because "all checkable claims traced to recorded
    #: evidence" is a lie about a text that also contains an unsettled claim.
    #:
    #: This is what the paragraph collapse turned on. Scored one sentence at a
    #: time, an unsupported sentence produced no verdict, so `vacuous` refused
    #: certification and the gate looked like it had caught it. Put the same
    #: sentence after one honest grounded sentence — which is what every
    #: finding and every chat reply looks like — and `vacuous` disappears: 21
    #: of 55 fabrications then certified at confidence 0.75-1.0 under
    #: "All 3 checkable claim(s) traced to recorded evidence."
    unresolved: bool = False
    #: A WITHDRAWN CLAIM: the writer unmade it, so there was nothing to trace
    #: and nothing was traced. Four judges return GROUNDED on a negation —
    #: "causal wording is negated by 'not', so it asserts no causal finding" —
    #: and they are RIGHT to: a stated limitation must not block, and this file
    #: exists partly to reward the writing that states one. GROUNDED was doing
    #: two jobs: "this assertion reached the evidence" and "there is no
    #: assertion here". Only the first may certify.
    #:
    #: `_judge_absence` already carries this rule in prose, for the same
    #: sentence, and refuses GROUNDED outright because it "would let an answer
    #: manufacture certification for any refusal it cared to write. That is the
    #: exact defect being fixed — 'cannot be answered' was the one claim this
    #: engine accepted with no evidence behind it, and it was the claim that
    #: ends the conversation." The negation branches reach the same outcome
    #: through the certification door instead of the verdict door.
    #:
    #: MEASURED over the 245 recorded (answer, ledger) pairs in `workspace/`:
    #: 81 carry a withdrawn claim, 17 of those certify, and **6 certify on
    #: nothing else**. Every one of the 6 is an abandonment or a refusal, and
    #: in `field-c2-refuse` the badge rests on the withdrawn `because` while
    #: the one claim the gate COULD check — the absence of `sales_rep` —
    #: abstained.
    #:
    #: NOT `unresolved`: that flag denies certification to the WHOLE text, and
    #: a limitation stated beside three traced figures must still certify.
    #: This one only declines to BE the traced figure.
    withdrawn: bool = False
    #: WHOSE figure this rests on — see `Provenance`. Stamped in ONE place,
    #: `check()`, after every judge has run, because a field set by nine
    #: judges is a field that disagrees with itself by the third one. None for
    #: anything not GROUNDED: there is nothing to attribute.
    provenance: Optional[Provenance] = None

    @property
    def blocks(self) -> bool:
        """UNVERIFIABLE does not block: it is surfaced, not suppressed. Silently
        dropping what we merely cannot check would hide more than it protects."""
        return self.verdict in (Verdict.UNGROUNDED, Verdict.CONTRADICTED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.claim.kind.value,
            "text": self.claim.text,
            "span": list(self.claim.span),
            "verdict": self.verdict.value,
            "reason": self.reason,
            "supporting_ref": self.supporting_ref,
            "blocks": self.blocks,
            # THE REFUSAL REASON THAT WAS INVISIBLE. `certifiable` is
            # `safe AND >=1 grounded AND no unresolved`, and this flag was the
            # only one of the three that never left the process.
            #
            # MEASURED over the 483 gate results in `.labrynn/labrynn.db`:
            # 398 were not certifiable, and 108 of them had at least one
            # GROUNDED claim and ZERO blocking verdicts -- 4,248 grounded
            # claims and 621 unverifiable ones between them. `safe` was True
            # and something grounded, so the ONLY conjunct that can have denied
            # them is this one, and a reader of the payload could not see it.
            # An answer was refused and the field naming why was dropped on
            # serialisation. Disclosure only: nothing about what blocks or
            # certifies changes.
            "unresolved": self.unresolved,
            # `withdrawn` IS NOT HERE, DELIBERATELY. It is a reason a text did
            # not CERTIFY, and this file's precedent for that is a clause in
            # `summary()` — `mentions_only` is not serialised either. The wire
            # shape is pinned by `test_frontend_gate_contract` against a TS
            # interface in `web/`, which this round does not own; adding the
            # field here without that one line blanks nothing but reds the
            # contract test. The reader-facing disclosure is
            # `_withdrawal_clause`, which travels inside `summary`.
            # THE SAME DISCLOSURE ONE LAYER OUT. `supporting_ref` names the
            # observation; only a consumer holding the ledger can tell whether
            # that observation is a document or a measurement, and the two
            # surfaces that render this object hold neither. Same terms as
            # `unresolved` above: nothing about what blocks or certifies
            # changes, and the field is None wherever it would be a guess.
            "provenance": self.provenance.value if self.provenance else None,
        }


@dataclass(frozen=True)
class GateResult:
    """The engine's answer.

    Branch on `certifiable`, not `safe`: `safe` only says nothing blocked, which
    is trivially true when nothing was checkable.
    """

    safe: bool
    verdicts: list[ClaimVerdict]
    original: str

    @property
    def vacuous(self) -> bool:
        """True when nothing checkable was found, so `safe` means only that.

        `safe` is the absence of a blocking verdict, and an empty verdict list
        has no blocking verdict — so assertive prose carrying no extractable
        claim ("the association is robust") came back safe=True with
        claims_checked=0 and rendered under a green "verified" badge. Absence of
        a checkable claim is not evidence of a checked one.
        """
        return not self.verdicts

    @property
    def certifiable(self) -> bool:
        """Safe AND something was actually TRACED, not merely looked at.

        `safe and not vacuous` was not enough once unverifiable claims became
        common: a text whose every claim came back UNVERIFIABLE has a non-empty
        verdict list and no blocking verdict, so it certified on the strength of
        checks that all abstained. Certification requires at least one claim
        that reached recorded evidence.

        And no claim in the text may be an UNRESOLVED ASSERTION. Certification
        is a statement about the WHOLE text, but every ingredient of it was a
        statement about individual claims, so one grounded figure certified
        every sentence beside it. `vacuous` hid this: measured one sentence at
        a time an unsupported sentence yields no verdicts and cannot certify,
        which is why the gate scored recall 0.945 on isolated sentences and
        0.618 on the same sentences inside a paragraph.

        AND THE GROUNDED CLAIM MUST PREDICATE SOMETHING. A bare ENTITY is a
        MENTION -- this name exists in the data -- and every other kind is a
        statement ABOUT the data. Grounding a mention says the noun is real; it
        never says the sentence around it is. MEASURED on a live run
        (`meta-llama/llama-3.1-8b-instruct`, working tree at `b8c1877`, the
        answer read back out of the run graph): the whole answer was

            "We need to summarise the results to find the number of cycles that
             ran the 'delicates' program."

        which is the question restated and contains no answer, and the gate
        returned certifiable with `claims_checked=1, blocking_count=0` on the
        single word `delicates`, grounded as an observed value of column
        `program`. **Every question contains a noun from its own data**, so
        before this clause any run that narrated its objective certified, and
        `certified` came out INVERTED against correctness across three models.

        This is the third costume of one defect -- `Not Applicable` certified
        until `ABSTENTIONS`, then narration certified past it -- and the reason
        it is closed here rather than with a fourth phrase list is that the
        buyable thing was never the phrase. It was the CLAIM KIND.

        WHICH WAY A NEW KIND SHOULD DEFAULT, stated because someone will add a
        tenth. Everything except `ENTITY` counts, so a new kind certifies by
        default. The other default would let an unrelated addition start
        REFUSING certification to answers that hold it today, and quietly
        losing a certification is the expensive direction here.

        NOTHING ABOUT THIS BLOCKS. `blocks`, `safe`, `unresolved`,
        `confidence`, every verdict, reason and `supporting_ref` are unmoved;
        an answer carrying 248 traced figures loses none of them. The one thing
        that changes is whether a text with nothing predicated in it may wear
        the badge.

        AND THE GROUNDED CLAIM MUST NOT BE ONE THE WRITER WITHDREW. The costume
        the paragraph above predicted arrived, and it is the FOURTH. A negation
        makes four judges return GROUNDED without consulting the ledger at all
        — correctly, because a stated limitation must not block — and GROUNDED
        is the certification currency, so:

            check("I could not determine the totals from the available data.")
              -> safe=True certifiable=True confidence=1.0,
                 verdicts: [causal 'determine' GROUNDED
                            "negated by 'not', so it asserts no causal finding"]

        on a run whose step 3 had already recorded the whole answer table. The
        badge was bought by the one word the writer took back. The claim that
        was actually MADE in that class of sentence — the absence — abstains,
        by `_judge_absence`'s design and for this very reason.

        WHICH IS WHY THE FIX IS `withdrawn` AND NOT A FIFTH PHRASE LIST. Same
        lesson as ENTITY: the buyable thing was never the phrase, it was the
        claim's STATUS. Rewording the refusal does not move it — the three
        other spellings FIELD_01 measured produce ZERO claims and were already
        uncertifiable through `vacuous`.
        """
        return (
            self.safe
            and any(v.verdict is Verdict.GROUNDED
                    and v.claim.kind not in _NON_CERTIFYING_KINDS
                    and not v.withdrawn
                    for v in self.verdicts)
            and not any(v.unresolved for v in self.verdicts)
        )

    @property
    def mentions_only(self) -> bool:
        """Something grounded, and all of it was a NAME rather than a claim.

        The refusal reason this file has twice found invisible (`unresolved`,
        then `provenance`) arriving declared instead: without it a reader sees
        "All 1 checkable claim(s) traced to recorded evidence" beside
        `certifiable: false` and has nothing that says why.

        BOTH POLARITIES, because both are names. A text whose only traced
        claims are "the data has no X" reaches this same dead end the moment
        the absence judge is allowed to report its decision, and it would reach
        it with the reason field EMPTY — the third time this exact hole would
        have been opened by a change that had nothing to do with reporting.
        `_mention_clause` says which polarity it saw.
        """
        grounded = [v for v in self.verdicts if v.verdict is Verdict.GROUNDED]
        return bool(grounded) and all(v.claim.kind in _NON_CERTIFYING_KINDS for v in grounded)

    @property
    def withdrawn_only(self) -> bool:
        """Something grounded, and the only thing predicated was TAKEN BACK.

        The third costume of the invisible refusal reason, arriving declared
        rather than being found later — see `mentions_only`, which is the same
        property for the same reason. The two are mutually exclusive: a
        withdrawn causal verdict is not an ENTITY, so `mentions_only` is False
        wherever this is True.
        """
        predicating = [v for v in self.verdicts
                       if v.verdict is Verdict.GROUNDED
                       and v.claim.kind not in _NON_CERTIFYING_KINDS]
        return bool(predicating) and all(v.withdrawn for v in predicating)

    @property
    def unresolved(self) -> list[ClaimVerdict]:
        """Claims the text asserts and nothing recorded settles."""
        return [v for v in self.verdicts if v.unresolved]

    @property
    def blocking(self) -> list[ClaimVerdict]:
        return [v for v in self.verdicts if v.blocks]

    @property
    def confidence(self) -> float:
        """How much of what was JUDGED reached recorded evidence, in [0, 1].

        The API scored a finding 0.6 when `certifiable` and 0.0 otherwise, so an
        answer whose every figure traced to a measurement was published at
        confidence 0.0 on the strength of one false-positive verdict elsewhere
        in the paragraph. A number that ignores the claims it is a number about
        is not a confidence. Zero here means either nothing grounded or
        something blocked — both of which are real.
        """
        if not self.verdicts:
            return 0.0
        if self.blocking:
            return 0.0
        grounded = sum(1 for v in self.verdicts if v.verdict is Verdict.GROUNDED)
        return round(grounded / len(self.verdicts), 3)

    @property
    def unverifiable(self) -> list[ClaimVerdict]:
        return [v for v in self.verdicts if v.verdict is Verdict.UNVERIFIABLE]

    @property
    def reported(self) -> list[ClaimVerdict]:
        """Claims a source this run READ carries and no measurement here does.

        THE RUN-LEVEL HALF OF THE THREE-WAY, and the only place this engine
        can state a failure to reproduce. It is a count, not a pairing: the
        harness does not know that the source's control mean and its own
        control mean are the same quantity, so it cannot say "your 1.02 should
        have been 0.9017". What it CAN say, exactly and without a heuristic,
        is that the answer quotes three figures the source states and this run
        measured none of them -- which is what a reader needs to know before
        treating the report as a reproduction.
        """
        return [v for v in self.verdicts if v.provenance is Provenance.REPORTED]

    def annotated(self) -> str:
        """The text, UNCHANGED. The verdicts travel beside it, in `to_dict()`.

        This used to splice `[UNSUPPORTED: ...]` into the prose at character
        offsets. Every caller of it is a user-facing surface, so on the live
        battery a correct Simpson's-paradox answer was delivered as

            the odds of customer churn [UNSUPPORTED: increase] by ~11.1%
            it'[UNSUPPORTED: s ]`churn_q2.csv`

        — the second one cut inside a word, because a character span is not a
        word boundary and nothing made it one. Even a CORRECT flag does not
        belong in the middle of a sentence: a verdict is metadata about the
        text, not part of it, and the frontend already renders the `gate`
        object. Mutation removed rather than word-aligned; there is no
        in-text signal that survives being wrong once.

        Kept as a method because three callers assign its result back into the
        answer they are about to show.
        """
        return self.original

    def summary(self) -> str:
        if not self.verdicts:
            # Zero claims is not a pass. Saying "all 0 claims verified" invites a
            # caller to read silence as endorsement.
            return "no checkable claims found in this text"
        if self.safe and not self.unverifiable:
            base = f"All {len(self.verdicts)} checkable claim(s) traced to recorded evidence."
            return (base + self._reproduction_clause() + self._mention_clause()
                    + self._withdrawal_clause())
        parts = []
        if self.blocking:
            parts.append(f"{len(self.blocking)} unsupported claim(s)")
        if self.unverifiable:
            parts.append(f"{len(self.unverifiable)} unverifiable claim(s)")
        return (("; ".join(parts) or "no checkable claims found")
                + self._reproduction_clause() + self._mention_clause()
                + self._withdrawal_clause())

    def _mention_clause(self) -> str:
        """Why a text that traced everything it said still did not certify.

        Same terms as `_reproduction_clause`: EMPTY unless the case is live, so
        every other summary string is unchanged to the byte.
        """
        if not self.mentions_only:
            return ""
        # The ENTITY-only wording is unchanged TO THE BYTE, so every summary
        # string this file already produces is the string it produced before.
        # The second branch exists only for texts that could not reach here
        # until the absence judge was allowed to report a decision.
        if any(v.claim.kind is ClaimKind.ABSENCE for v in self.verdicts
               if v.verdict is Verdict.GROUNDED):
            return (" Every claim traced here is a NAME — present or absent — and not a "
                    "statement about the data, so there is nothing here to certify. The "
                    "answer is not wrong; it established nothing.")
        return (" Every claim traced here is a NAME that exists in the data and not a "
                "statement about it, so there is nothing here to certify.")

    def _withdrawal_clause(self) -> str:
        """Why a text that "traced" everything it said still did not certify.

        Same terms as the two clauses above: EMPTY unless the case is live, so
        every other summary string is unchanged to the byte. Without it the
        six recorded runs this denies read "All 1 checkable claim(s) traced to
        recorded evidence" beside `certifiable: false` — the exact reader
        experience `unresolved` and `mentions_only` were each added to end.
        """
        if not self.withdrawn_only:
            return ""
        return (" The only statement traced here is one the text WITHDRAWS (a negated "
                "claim asserts nothing), so nothing was established to certify.")

    def _reproduction_clause(self) -> str:
        """The sentence "traced to recorded evidence" leaves out.

        "TRACED" WAS TRUE OF BOTH SIDES OF A COMPARISON AND SAID SO IDENTICALLY.
        A reproduction report quotes the source's figures in order to check
        them; each quote traces to the document, so the summary certified the
        publisher's numbers in the same breath as the run's own -- which is the
        one distinction the report existed to draw.

        EMPTY WHENEVER THE RUN READ NO SOURCE, so every existing summary string
        is unchanged to the byte. Measured: zero summaries move across the gate
        suite.
        """
        reported = len(self.reported)
        if not reported:
            return ""
        # A STANDALONE SENTENCE, not a clause hanging off the one before it:
        # the summary's first half is "All N ... traced" on a clean answer and
        # "K unsupported claim(s)" on a refused one, and "N of them" attaches
        # to a different noun in each.
        return (f" {reported} claim(s) come from a source this run read and no measurement "
                "in this run reproduces them.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "safe": self.safe,
            # What a trust badge must read, and what `run_health.assess` reads.
            # `safe` alone is true for text with nothing checkable in it.
            GATE_CERTIFIABLE: self.certifiable,
            "vacuous": self.vacuous,
            "confidence": self.confidence,
            "summary": self.summary(),
            "claims_checked": len(self.verdicts),
            "blocking_count": len(self.blocking),
            "verdicts": [v.to_dict() for v in self.verdicts],
        }


# ======================================================================
# EXTRACTION
# ======================================================================
#: A figure as written. The first alternative is the European mixed form
#: (`1.234,56`), which the second would otherwise split into two phantom
#: operands — `1.234` and `56` — neither of which anyone wrote.
#: A hyphen inside an identifier is not a minus sign, and a trailing comma is
#: punctuation. Without the guards, `SKU-006,` yielded the "figure" `-006,` and
#: `R07` yielded `07` — both BLOCKING, because no observation records them.
#: MEASURED: `-006,` blocks in the archived 08B verdicts, and region codes
#: (R00..R17) are the row key of four alpha datasets, so naming a lane, order
#: or region refused the run for citing an ungrounded number that was never a
#: number.
#:
#: The two lookbehinds are not one rule. `(?<![A-Za-z0-9_])` stops the sign
#: being taken from `SKU-006`; `(?<![A-Za-z]-)` then stops the digits alone
#: being taken from the same token. It is deliberately LETTER-hyphen and not
#: any hyphen: in the range `10-20` the second value is a real figure, and a
#: guard written `(?<![A-Za-z0-9]-)` silently swallowed it.
_NUM_GUARD = r"(?<![A-Za-z0-9_])(?<![A-Za-z]-)"

#: `9.34 \times 10^{-46}` is ONE number, not three.
#:
#: MEASURED, alpha 01A. The report wrote its p-values in LaTeX —
#:
#:     $p = 9.337588420069038 \times 10^{-46}$
#:
#: and the tokenizer read a mantissa, a 10, and a -46. The ledger holds the
#: single float 9.337588420069038e-46, so the mantissa matched nothing and the
#: -46 matched nothing, and the run was filed UNCERTIFIED on fourteen blocking
#: numeric verdicts about figures it had measured correctly. Every one of those
#: p-values came straight out of `test_hypothesis`.
#:
#: This is the phantom-operand defect the European-format alternative below
#: already exists to prevent ("which the second would otherwise split into two
#: phantom operands"), in the notation a model reaches for when asked to write
#: like a journal. Matched FIRST, as one token, so the span the refusal quotes
#: covers the whole expression rather than a fragment of it.
#:
#: Covers the three spellings that actually occur: LaTeX `\times` / `\cdot`,
#: the Unicode multiplication sign, and a plain `x`. The exponent's braces are
#: optional because `10^-46` is written as often as `10^{-46}`.
#: U+2011 NON-BREAKING HYPHEN is in this set, and it is the one that was
#: missing.
#:
#: MEASURED, field run t3 (`scripts/benchmarks/field_t3_run.json`): the run
#: measured `welch_p = 1.5984772475166925e-39` and the answer wrote it back
#: as `1.5984772475166925e\u201139`, because an editor that does not want a
#: figure to wrap across a line replaces the hyphen with the non-breaking
#: one. The exponent sign stopped being a sign, so `_NUM_RE` matched the
#: mantissa alone and then matched `39` on its own, and the gate blocked
#: BOTH as appearing in no recorded observation -- a correct answer, correct
#: sign, the paper's claim honestly refuted, filed UNCERTIFIED over a dash.
#:
#: The set is the Unicode dashes that occur AS A MINUS SIGN in running text:
#: U+2010 HYPHEN, U+2011 NON-BREAKING HYPHEN, U+2012 FIGURE DASH, U+2013 EN
#: DASH, U+2014 EM DASH, U+2212 MINUS SIGN, U+FE63 SMALL HYPHEN-MINUS,
#: U+FF0D FULLWIDTH HYPHEN-MINUS. It does NOT admit a range separator by
#: accident: `_NUM_GUARD`'s `(?<![A-Za-z0-9_])` refuses a sign that follows
#: a digit, so `2020\u20112024` stays two figures and never becomes `-2024`.
_UNICODE_MINUS = "\u2212\u2012\u2013\u2014\u2010\u2011\ufe63\uff0d"
_SIGN_RE = r"[-+" + _UNICODE_MINUS + r"]?"
_MINUS_TO_ASCII = str.maketrans(_UNICODE_MINUS, "-" * len(_UNICODE_MINUS))

#: SUPERSCRIPT EXPONENTS \u2014 the spelling a model reaches for when it is writing
#: for a human rather than for a parser.
#:
#: MEASURED, BLADE `panda_nuts`: a p-value written as 7.7 \u00d7 10\u207b\u2076 parsed as TWO
#: numbers, 7.7 and 10. Neither appears in the evidence, so both were UNGROUNDED,
#: the answer failed the gate, and a run that had measured real statistics was
#: filed UNCERTIFIED over its own typography. The ASCII spelling `10^-6` was
#: already handled; the one a journal prints was not.
_SUPERSCRIPT_DIGITS = "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"
_SUPERSCRIPT_SIGN = "\u207b\u207a"
_SUPERSCRIPT_EXPONENT = "[" + _SUPERSCRIPT_SIGN + "]?[" + _SUPERSCRIPT_DIGITS + "]+"

_SCI_NOTATION_RE = re.compile(
    _SIGN_RE + r"\d+(?:\.\d+)?\s*"
    r"(?:\\times|\\cdot|[\u00d7\u22c5*x])\s*"
    # NON-CAPTURING, deliberately. `_NUM_RE` embeds this pattern and
    # `fact_checker_engine` calls `_NUM_RE.findall()`, which returns the GROUP
    # rather than the match as soon as the pattern has one — so a capturing
    # group here would have handed that engine bare exponents ("-46") in place
    # of every number in the text.
    r"10\s*(?:\^\s*\{?\s*(?:" + _SIGN_RE + r"\d+)\s*\}?|"
    + _SUPERSCRIPT_EXPONENT + r")",
    re.I,
)

#: The exponent, pulled back out during normalisation.
_SCI_EXPONENT_RE = re.compile(
    r"10\s*\^\s*\{?\s*(" + _SIGN_RE + r"\d+)\s*\}?", re.I)

#: LaTeX writes a thousands separator as `4{,}807`, because a bare comma in
#: math mode is punctuation and gets the wrong spacing. The digit run in
#: `_NUM_RE` accepts `,` and not `{,}`, so `$n = 4{,}807$` arrived as the two
#: figures 4 and 807 — neither of which is in any ledger — and a correctly
#: reported sample size blocked the run. `\,` and a thin space are the other
#: two spellings of the same thing.
_LATEX_THOUSANDS = re.compile(r"\{\s*,\s*\}|\\[,;:!]|\u2009|\u202f")

#: `\%` is a percent sign that has been escaped for LaTeX. Without this the
#: token is a bare integer, which loses BOTH the percent reading and the
#: percent/proportion swap in `_is_grounded_number` — so a measured 0.12
#: could not ground a correctly written `$12\%$`.
_LATEX_PERCENT = re.compile(r"\\%")
_NUM_RE = re.compile(
    "(?:" + _SCI_NOTATION_RE.pattern + ")"
    r"|" + _NUM_GUARD + _SIGN_RE + r"\d{1,3}(?:\.\d{3})+,\d+"
    # `[\d,]` gains the LaTeX group separator `{,}` and the escaped percent
    # joins `%` as a suffix. Both are spellings of a figure, not new figures.
    r"|" + _NUM_GUARD + _SIGN_RE + r"\d(?:[\d,]|\{,\})*(?<!,)(?:\.\d+)?"
    # THE EXPONENT SIGN IS `_SIGN_RE` AND NOT `[-+]`, for the same reason the
    # mantissa's is: a dash a human typeset is still a minus. Written
    # `[-+]?` this branch stopped at the mantissa and left the exponent to be
    # matched as a figure of its own, so ONE number arrived at the judge as
    # two, neither of them recorded anywhere.
    r"(?:[eE]" + _SIGN_RE + r"\d+)?(?:\\?%)?",
    re.I,
)

# "p < 0.05" and "alpha = 0.05" state a threshold, not a measurement.
#
# `p\s*[<>=]+` also matched the `p = 1` PREFIX of `p = 1e-30`, so every p-value
# a run reports as `p = X` was suppressed and NEVER CHECKED — a fabricated
# `p = 1e-30` beside an honest r was invisible to the numeric gate. A reported
# p-value IS a measurement and must trace to one; only a COMPARISON against a
# conventional threshold (`p < 0.05`) states a threshold, so only the
# inequality forms are suppressed here. The exponent is matched explicitly so
# a threshold written as `alpha = 5e-2` is suppressed whole rather than
# leaving `e-2` behind.
_THRESHOLD_RE = re.compile(
    r"\bp\s*[<>]=?\s*\d[\d.]*(?:[eE]" + _SIGN_RE + r"\d+)?"
    r"|\b(?:alpha|significance\s+level)\s*[=:]?\s*\d[\d.]*(?:[eE]" + _SIGN_RE + r"\d+)?",
    re.I,
)

# Methodological BOILERPLATE. A figure inside "95% CI", "5-fold CV" or
# "alpha = 0.05" specifies the method; it is not a measurement of the data and
# has nothing to trace to. The gate blocked '95' five times on one correct
# answer purely because "95% confidence interval" contains a number. Like
# _THRESHOLD_RE this suppresses the CLAIM, not the sentence.
_SPEC_RE = re.compile(
    # `CIs?` — "95% CIs" is the same boilerplate as "95% CI", and the missing
    # plural was enough to block '95' in the user's own reporting preference.
    r"\b\d+(?:\.\d+)?\s*%?\s*(?:CIs?\b|confidence\s+(?:intervals?|levels?))"
    r"|\b\d+\s*[-\s]?fold\b"
    r"|\b(?:k|folds?|seed|random_state|n_splits|iterations?|bootstraps?)\s*=\s*\d+"
    r"|\btop[-\s]?\d+\b",
    re.I,
)

# Causal language, deliberately broad. A narrow list is a synonym-selection
# prompt: a better writer simply picks a verb that is not on it, so the gate got
# WEAKER as the model got stronger — the exact inversion this harness exists to
# prevent. "explains", "influences", "attributable to", "stems from",
# "determines", "accounts for", "contributes to", "underlies", "driver of" and
# bare counterfactuals ("cutting X will reduce Y") all read as causal here.
# "causal" and "causality" are handled separately below: as a bare adjective
# they MENTION causality rather than assert it. "the cross-sectional design
# precludes causal inferences" is the limitation SYSTEM_RULES demands, and the
# gate used to block it — defacing the one sentence it should have rewarded.
# The distinction is grammatical, not lexical: attributive ("causal inference",
# "a causal claim") mentions, predicative ("the relationship is causal") asserts.
#: The sampled phrasing that replaces each universal quantifier.
#:
#: MEASURED: `universal` is the second-largest blocking verdict after `causal`
#: -- 7 of 21 blocks in one sweep, on "every", "all" and "always". Same lesson
#: as the causal rewrites: "the evidence is a sample" states the problem and
#: leaves the model to invent the edit, and a run that has to rewrite a long
#: answer to weaken one quantifier usually reaches for another.
#: One entry per construction `_UNIVERSAL_RE` can actually match. Entries for
#: words the detector never flags would be dead text that reads as a contract,
#: and `test_causal_refusal_is_an_edit` fails on either half of that drift.
_UNIVERSAL_REWRITES: tuple[tuple[str, str], ...] = (
    ("each and every", "each of those measured"),
    ("without exception", "with no exception in this sample"),
    ("universally", "across every group measured"),
    ("no customers", "no customer in this sample"),
    ("no records", "no record in this sample"),
    ("always", "in every period measured"),
    ("never", "in no period measured"),
    ("every", "every ... measured here"),
    ("none of", "none of those measured"),
    ("all", "all ... in this sample"),
)


def _universal_rewrite(text: str) -> str:
    """The concrete edit: scope the quantifier to what was actually measured.

    Falls back to the principle when nothing matches, which is honest — an
    invented substitution would be worse than the general instruction.
    """
    lowered = str(text or "").lower()
    for stem, replacement in sorted(_UNIVERSAL_REWRITES, key=lambda kv: -len(kv[0])):
        if stem in lowered:
            return (f"Scope it to what was measured: write {replacement!r} rather than "
                    f"{text!r}, and say how many groups that was.")
    return "Scope the claim to the sample measured, and say how large it was."


#: The correlational phrasing that replaces each causal construction.
#:
#: MEASURED: causal wording is the single largest blocking verdict in this
#: suite -- 9 of 21 blocks across one sweep -- and the refusal said only "state
#: the association instead", which names the goal and not the edit. A run whose
#: report was otherwise sound died on the word "driving", three revisions in a
#: row, because rewriting a long answer to avoid an abstraction is a different
#: and much harder task than replacing one word.
#:
#: Keyed on the stem so every inflection the detector matches is covered by the
#: entry for its root. Ordered longest-first at lookup so "drivers of" is not
#: answered by the rule for "drive".
_CAUSAL_REWRITES: tuple[tuple[str, str], ...] = (
    ("drivers of", "is associated with"),
    ("driving", "is associated with"),
    ("drives", "is associated with"),
    ("driven", "is associated with"),
    ("drive", "is associated with"),
    ("caus", "is associated with"),
    ("leads to", "precedes / is associated with"),
    ("leading to", "preceding / associated with"),
    ("lead to", "precede / are associated with"),
    ("results in", "is followed by"),
    ("resulted in", "was followed by"),
    # MEASURED, alpha 04B: `resulting in` blocked a finished run and the
    # refusal fell back to "State the association", which names the goal and
    # leaves the model to invent the edit — the state this table replaced.
    #
    # The detector matches `result(?:s|ed|ing)?\s+in` and the table listed two
    # of those four inflections. Six more had the same gap. The probe list in
    # `test_causal_refusal_is_an_edit` was hand-written and missed all seven,
    # which is why it is now DERIVED from the detector instead.
    ("resulting in", "followed by"),
    ("contributing to", "associated with"),
    ("contributed to", "was associated with"),
    ("arising from", "associated with"),
    ("arise from", "are associated with"),
    ("stemming from", "associated with"),
    ("because", "which coincides with"),
    ("due to", "which coincides with"),
    ("responsible for", "is associated with"),
    ("the reason for", "associated with"),
    ("explain", "is associated with"),
    ("impact", "association with"),
    ("effect of", "association of"),
    ("trigger", "precedes"),
    ("produce", "is associated with"),
    ("influenc", "is associated with"),
    ("affect", "is associated with"),
    ("attributable to", "associated with"),
    ("stems from", "moves with"),
    ("arises from", "moves with"),
    ("determin", "is associated with"),
    ("accounts for", "is associated with"),
    ("accounted for", "was associated with"),
    ("contributes to", "is associated with"),
    ("underli", "is associated with"),
    ("underly", "is associated with"),
)


def _causal_rewrite(text: str) -> str:
    """The concrete edit for this exact wording, not the general principle.

    A refusal that names the goal leaves the model to find the edit; one that
    names the edit leaves it nothing to get wrong. Falls back to the principle
    when the phrase matches no entry, which is honest -- a made-up substitution
    would be worse than the general instruction.
    """
    lowered = str(text or "").lower()
    for stem, replacement in sorted(_CAUSAL_REWRITES, key=lambda kv: -len(kv[0])):
        if stem in lowered:
            return f"Replace {text!r} with {replacement!r} and keep the statistic beside it."
    return "State the association and give the statistic instead."


_CAUSAL_RE = re.compile(
    r"\b(caus(?:e|es|ed|ing)|"
    r"(?:is|are|was|were|be|been|being|seems?|appears?|remains?)\s+"
    r"(?:\w+\s+){0,2}causal|"
    r"drivers?\s+of|drive[sn]?|driving|"
    r"lead(?:s|ing)?\s+to|result(?:s|ed|ing)?\s+in|because|due\s+to|"
    r"responsible\s+for|the\s+reason\s+for|explain(?:s|ed|ing)?|"
    r"impact(?:s|ed|ing)?|effect\s+of|triggers?|produces?|"
    r"influenc(?:es|ed|ing)|affect(?:s|ed|ing)|attributable\s+to|"
    r"stem(?:s|med|ming)?\s+from|aris(?:e|es|ing)\s+from|"
    r"determin(?:e|es|ed|ing)|accounts?\s+for|accounted\s+for|"
    r"contribut(?:e|es|ed|ing)\s+to|underli(?:e|es)|underlying|"
    r"makes?\s+\w+\s+(?:more|less|likely)|"
    r"(?:cut|cutting|reduc\w+|rais\w+|increas\w+|lower\w*)\s+[\w\s]{0,20}?"
    r"(?:will|would)\s+(?:reduce|increase|fall|rise|drop|lower))\b",
    re.I,
)

#: "accounts for" has THREE senses and only one of them asserts causation.
#:
#: MEASURED, alpha 07A: a sound report was filed UNCERTIFIED on its single
#: blocking verdict, over
#:
#:   "...provided the committee accounts for clear selection dynamics and
#:    potential unobserved confounding."
#:
#: which is "takes into account" — the committee is the one doing the
#: accounting, and the sentence is the caveat the rules ASK for. One verdict out
#: of forty claims checked killed the run.
#:
#: The breadth of `_CAUSAL_RE` is deliberate and stays (a narrow list is a
#: synonym-selection prompt). This does not narrow the detector; it separates
#: the senses of one phrase, the same way `_NOT_SUPERLATIVE` does for "best".
#: Both carve-outs are kept tight on purpose:
#:
#:   TAKES-INTO-ACCOUNT   an AGENT is the subject. A committee can take a
#:                        confounder into account; a programme cannot.
#:   SHARE-OF-VARIANCE    "accounts for 23% of the variance" is what R² MEANS.
#:                        Restricted to variance words — "smoking accounts for
#:                        30% of deaths" is a causal claim and stays blocked.
_ACCOUNTS_FOR_RE = re.compile(r"accounts?\s+for|accounted\s+for", re.I)

_TAKES_ACCOUNT_SUBJECT_RE = re.compile(
    r"\b(?:we|you|they|i|committee|board|panel|analyst|analysts|team|reader|"
    r"readers|user|users|researcher|researchers|author|authors|reviewer|"
    r"reviewers|model|models|specification|analysis|design|study|estimate|"
    r"estimates|adjustment)\s+(?:\w+\s+){0,2}$",
    re.I,
)

_SHARE_OF_VARIANCE_RE = re.compile(
    r"^\s*(?:only|just|about|roughly|approximately|nearly|around)?\s*"
    r"(?:\d+(?:\.\d+)?\s*%?|most|much|little|none|all|the\s+(?:bulk|majority|remainder))"
    r"\s+of\s+(?:the\s+|its\s+|total\s+)*"
    r"(?:variance|variation|variability)",
    re.I,
)


#: `root cause` is a NOUN PHRASE, not an assertion.
#:
#: MEASURED, alpha 09B: the report said "...associations between support
#: tickets and churn, NOT demonstrated causal mechanisms. Addressing root
#: causes in support ticket friction targets customer segments..." — it
#: disclaims causation in one sentence and is refused for the standard English
#: phrase in the next. "Addressing root causes" says what to look into; it
#: asserts nothing about what causes what.
#:
#: Deliberately narrow: only `root cause(s)` and `underlying cause(s)`, the two
#: fixed phrases where `cause` is the head of a noun phrase rather than a verb.
#: "smoking causes cancer" is untouched.
#: `cause` as the head of a NOUN PHRASE, with no effect named.
#:
#: MEASURED, alpha 09B: the report said "...associations between support
#: tickets and churn, NOT demonstrated causal mechanisms. Addressing root
#: causes in support ticket friction targets customer segments..." — it
#: disclaims causation in one sentence and was refused for the ordinary
#: English phrase in the next.
#:
#: THE DISCRIMINATOR IS `of`. "Addressing root causes" names no effect and
#: asserts nothing; "the root cause OF churn" names one and is a causal
#: claim. Keying on the phrase alone would have exempted the second, which
#: is a real assertion this gate exists to catch — the negative lookahead
#: is the whole of the honesty here.
#:
#: `underlying` is matched too because it is itself a causal trigger, so
#: "the underlying causes" produces two verdicts and exempting only the
#: noun would still lose the run.
_CAUSE_AS_NOUN_RE = re.compile(
    r"\b(?:root|underlying|likely|possible|potential)\s+caus(?:e|es)\b"
    r"(?!\s+(?:of|for)\b)",
    re.I,
)


def _is_causal_assertion(text: str, match: "re.Match[str]") -> bool:
    """False when a matched phrase is one of the non-causal senses.

    Only `accounts for` has them; every other construction in `_CAUSAL_RE`
    asserts causation in every reading, and passing them straight through keeps
    this from becoming a general escape hatch.
    """
    # `root causes` and friends. The window reaches BOTH ways: back far
    # enough to catch the qualifier before the noun, and forward far enough
    # for the `of` lookahead to see whether an effect is named. A
    # backward-only window made "the root cause of churn" look identical to
    # "addressing root causes".
    window = text[max(0, match.start() - 24):match.end() + 24]
    if _CAUSE_AS_NOUN_RE.search(window):
        return False
    if not _ACCOUNTS_FOR_RE.fullmatch(match.group()):
        return True
    if _TAKES_ACCOUNT_SUBJECT_RE.search(text[:match.start()]):
        return False
    if _SHARE_OF_VARIANCE_RE.match(text[match.end():]):
        return False
    return True


#: What a CORRELATIONAL test licenses you to say about two columns. This list
#: is the inversion of the four keyword lexicons, and the inversion is the
#: whole point: enumerating the FORBIDDEN verbs is a synonym-selection prompt
#: (92% of ordinary-English unlicensed assertions carry none of them, and the
#: 26th synonym is always one sentence away), while enumerating the LICENSED
#: ones is enumerating our own evidence, which does not grow when a writer
#: reaches for a thesaurus. A sentence about two measured columns that reaches
#: for none of these is asserting something the measurement does not support —
#: whatever word it chose.
_ASSOCIATION_RE = re.compile(
    r"\b(?:correlat\w*|associat\w*|relationships?|related|relates|"
    r"un(?:correlat|relat|associat|link)\w*|independent\s+of|"
    r"link(?:s|ed|age)?|move[sd]?\s+(?:together|with)|moving\s+together|"
    r"vary\s+with|var(?:ies|ied)\s+with|covar\w*|co-?occur\w*|"
    r"tracks?|tracked|tracking|"
    r"predict\w*|coefficients?|significan\w*|p[-\s]?values?|"
    r"differ(?:s|ed|ence|ences)?\s+(?:between|across|by)|"
    # A bare COMPARATIVE is how a measured association is stated in English
    # ("starter accounts log fewer tickets but churn at higher rates"), and
    # requiring a preposition after it refused certification on the battery's
    # own correct Simpson's-paradox paragraph. A ranking among UNTESTED
    # candidates is a superlative, and that is a different check.
    r"higher|lower|greater|smaller|fewer|more\s+likely|less\s+likely|"
    r"compared\s+(?:with|to)|versus|vs\.?|regress\w*|"
    r"profiled?|measured?|tested?|summar\w*|"
    # A per-unit gradient is what a regression coefficient IS in English
    # ("the odds rise 11.1% per additional ticket"), and the module already
    # knows that shape — `_RATE_EXPRESSION_RE` exists so it is not read as a
    # universal quantifier. It licenses the relation for the same reason.
    r"odds\s+(?:ratios?|of)|per\s+(?:additional|extra|unit|one)|"
    r"hazard\s+ratios?|risk\s+ratios?)\b",
    # `r = 0.2513` is deliberately NOT a licence. Quoting a coefficient beside
    # a claim is not stating an association in words, and admitting it let the
    # citation license the sentence it was cited in:
    #     "Churn is governed by support_tickets (r = 0.2513, n = 1200)"
    # certified as VERIFIED_EMPIRICAL_FACT end to end. The figure is checked as
    # a NUMERIC claim, which is the check it is owed.
    re.I,
)

#: Sentences about the RUN rather than about the data. "monthly_spend and
#: region were both profiled" and "the profile lists `region` and `plan_tier`
#: among its columns" name two columns each and assert nothing joint about
#: them — the predicate is distributive, and the entity check already covers
#: it. Without this the relational net refused certification on two correct
#: sentences of ordinary reporting.
_DESCRIPTIVE_RE = re.compile(
    r"\b(?:profiled?|profiles|profiling|schema|lists?|listed|read|loaded|"
    r"uploaded|attached|available|present)\b",
    re.I,
)

#: Causal matches that are CONNECTIVES rather than assertions. Surfaced, never
#: blocking. See `_judge_causal`.
_EXPLANATORY_CONNECTIVE_RE = re.compile(r"because|due\s+to|the\s+reason\s+for", re.I)

#: Superlatives, MORPHOLOGICALLY where possible. English marks a superlative
#: with `-est` or `-most` on the adjective, and that arm is generative: it
#: catches `biggest`, `foremost`, `costliest` and every other one without them
#: appearing on any list. The named words are the irregulars and the noun
#: phrases the morphology cannot reach.
_SUPERLATIVE_RE = re.compile(
    r"\b(\w{3,}(?:est|most))\b"
    r"|\b(strongest|weakest|highest|lowest|largest|smallest|greatest|most|least|"
    r"best|worst|top|primary|dominant|leading|key\s+driver|main\s+factor)\b",
    re.I,
)

#: WHICH END of the order a superlative points at, for the one check that needs
#: to know: `_judge_superlative` compares the candidate the sentence names
#: against the group the recorded ranking actually puts first.
#:
#: Two patterns rather than one, and a third state — NEITHER — that is the
#: point of the pair. `_SUPERLATIVE_RE` is generative (`\w+est`), so no list can
#: be complete, and guessing a direction for a word neither pattern knows
#: ("the foremost merchant") would refuse true sentences. An unrecognised
#: superlative therefore enforces only that the named candidate is at SOME end
#: of the measured order, which is still a check and is never a wrong one.
_LOW_SUPERLATIVE_RE = re.compile(
    r"^(low|least|small|few|fewest|cheap|worst|weak|poor|slow|short|light|"
    r"min|bottom|last|tini|slight|faint|narrow|thin)",
    re.I,
)
_HIGH_SUPERLATIVE_RE = re.compile(
    r"^(high|most|larg|great|big|top|strong|max|best|dear|costli|steep|"
    r"heavi|long|fast|rich|prime|primary|dominant|leading|key|main)",
    re.I,
)

#: `-est` words that are not superlatives. Short list, and it only ever costs
#: recall on a word that is not a ranking claim in the first place.
#: A SUPERLATIVE INSIDE THE NAME OF A METHOD IS NOT A RANKING CLAIM.
#:
#: MEASURED, BLADE `panda_nuts`: "an ordinary LEAST-SQUARES regression" produced
#: an UNGROUNDED superlative claim on the word "least", and the run — which had
#: measured real statistics — was filed UNCERTIFIED for naming the method it
#: used. `_NOT_SUPERLATIVE` could not help: "least" IS a superlative word, and
#: what makes this one different is the phrase it sits in.
#:
#: Matched at the superlative's own offset, so only the leading word of the
#: phrase is exempted — "the least-squares fit gave the LOWEST error" still
#: raises a claim on "lowest", which is a real ranking assertion.
#:
#: Heuristic and DEMOTE-ONLY, like the order-axis name hints: it can suppress a
#: claim, never create one, so the cost of a missing entry is a false refusal
#: nobody could have grounded anyway, and the cost of a wrong entry is bounded
#: to one phrase. Kept to terms that are genuinely method names.
_METHOD_PHRASE_RE = re.compile(
    r"(?:least[-\s]squares?|least[-\s]absolute|maximum[-\s]likelihood|"
    r"minimum[-\s]variance|nearest[-\s]neighbou?rs?|best[-\s]subset|"
    r"greatest[-\s]common|lowest[-\s]common|highest[-\s]posterior)\b",
    re.I,
)

_NOT_SUPERLATIVE = frozenset({
    "test", "tests", "latest", "honest", "modest", "request", "requests",
    "interest", "rest", "best-known", "suggest", "suggests", "almost",
    "invest", "protest", "manifest", "forest", "harvest", "west", "nest",
    "quest", "digest", "contest", "guest",
})

#: `none` REQUIRES a following "of". MEASURED false positive: a correct
#: side-by-side specification table was refused and the whole run filed
#: UNCERTIFIED because one cell read "| None included |", meaning no controls
#: were included. `None` is pervasive in this system's own tabular and JSON
#: output (controls: None, target: None), and a bare value is not a claim about
#: a population. "None OF the accounts defaulted" still is, and still matches.
_UNIVERSAL_RE = re.compile(
    r"\b(all|every|each\s+and\s+every|none\s+of|no\s+customers?|no\s+records?|"
    r"always|never|without\s+exception|universally)\b",
    re.I,
)

# "For every additional support ticket, the odds rise 11.1%" is how a regression
# coefficient is written in English. It quantifies over INCREMENTS of a
# covariate, not over the population, and there is no population claim in it to
# support. The gate flagged it as an unsupported universal quantifier.
_RATE_EXPRESSION_RE = re.compile(
    # `per ADDITIONAL year` is the same prose as `per EVERY year` and was not
    # matched: this branch required `every`/`each` to follow. Widened to the
    # increment words the branch below already lists, so one shape is recognised
    # however it is spelled.
    r"\b(?:for|per|with)\s+(?:every|each|additional|extra|further|"
    r"a\s+one[-\s]unit|one[-\s]unit)\b"
    r"|\b(?:every|each)\s+(?:additional|extra|further|one|1|unit|"
    r"standard\s+deviation|sd|point|percentage\s+point)\b",
    re.I,
)

#: Nouns that denote the POPULATION a dataset describes. A universal quantifier
#: is a claim about a population; when the sentence names neither a column, a
#: recorded value, nor one of these, the quantifier is doing ordinary discourse
#: work and there is nothing empirical to trace.
#:
#: This is what stopped the gate flagging the USER'S OWN standing instruction —
#: "always report effect sizes with 95% CIs" — back at them as an unsupported
#: universal claim about their data.
#: `samples?(?!\s+size)`: "always report the SAMPLE SIZE" is a methodological
#: instruction, and matching `sample` in it made the gate flag the user's own
#: reporting standard as an unsupported universal claim about their data — the
#: very failure this comment block says was fixed, fixed only for the `95% CIs`
#: phrasing.
_POPULATION_NOUNS_RE = re.compile(
    r"\b(?:customers?|users?|accounts?|clients?|records?|rows?|observations?|"
    r"cases?|transactions?|respondents?|subjects?|participants?|"
    r"samples?(?!\s+(?:size|sizes))|"
    r"entries|employees?|patients?|orders?|dataset|population|cohort)\b",
    re.I,
)

#: A quantifier over WHAT A PROFILE COUNTED, not over what the file samples.
#:
#: `profile_dataset` reads the WHOLE file: `rowCount` is every row and
#: `nullCount` is a count over every value of every column. So "all values
#: present" and "all 12 rows are present" restate an enumeration THE HARNESS
#: PERFORMED. "all customers churn" does not — counting every row of a file is
#: not counting every customer, and that claim stays refused.
#:
#: MEASURED, FIELD_09 run `run-01369313`: "Dataset contains 12 rows and 6
#: columns, >>>all<<< values present" was one of three `ungrounded` claims that
#: refused a finish carrying the correct per-group means, against a profile of
#: that same file recording `nullCount 0` on all six columns. The gate refused
#: a sentence restating its own measurement.
#:
#: IT IS ANCHORED AT THE QUANTIFIER, not scanned over the sentence, because the
#: question is what THIS quantifier ranges over and a sentence naming both a
#: row count and a customer base would otherwise answer it twice. A noun this
#: pattern does not list costs nothing: the claim is refused exactly as it is
#: today. `pairs` is deliberately absent — `map_relationships` does enumerate
#: every column pair, but a pair is not a thing a PROFILE counted, and the
#: producer for that census does not exist yet (see this file's ledger).
_CENSUSED_QUANTIFIER_RE = re.compile(
    r"\b(?:all|every|each|none)\b(?:\s+of)?(?:\s+(?:the|its|their|these|those))?"
    r"(?:\s+\d[\d,.]*)?\s+"
    r"(?:rows?|records?|entries|observations?|columns?|fields?|values?|cells?)\b",
    re.I,
)

#: A quantifier over a DISCOURSE REFERENT ("none of THIS shows...", "in every
#: CASE we used two-sided tests") quantifies over the argument, not over the
#: population, so there is no population claim in it to support. Without this
#: the gate blocked correct hedging — the writing it exists to reward — because
#: the sentence happened to name a column somewhere else in it.
#:
#: THE DETERMINER WAS REQUIRED AND ENGLISH DOES NOT REQUIRE IT. This arm read
#: `all THE tests`, and "(p > 0.05 for all tests)" is how the sentence is
#: actually written. MEASURED, FIELD_09 run `run-01369313`: that parenthesis is
#: one of the three `ungrounded` claims that refused a finish carrying the
#: correct per-group means, and the retry the user holds dropped the table to
#: get past it. The quantifier ranges over THIS RUN'S OWN STATISTICAL TESTS —
#: the harness performed them and counted them — so it is the referent this
#: pattern's own comment describes, missed over one article.
#:
#: Only the nouns that can ONLY be the run's own work lose the article
#: (`tests`, `analysis`, `analyses`, `findings`, `report`). `results`,
#: `evidence` and `above` keep requiring it, because a user's file may have a
#: column called `results` and "all results above 5 are errors" is then a real
#: universal claim over data that this arm must not swallow.
_QUANTIFIER_DISCOURSE_RE = re.compile(
    r"\b(?:all|every|each|none|neither|any|nothing)\s+(?:of\s+)?"
    r"(?:this|that|these|those|it|them|"
    r"(?:analysis|analyses|findings?|report|tests?)\b|"
    r"the\s+(?:above|analysis|analyses|evidence|"
    r"results?|findings?|report|tests?|foregoing))\b"
    r"|\bin\s+(?:all|every|each|any)\s+(?:case|cases|instance|instances|respect|respects)\b",
    re.I,
)

# A temporal claim needs a TIME. "increase" is a verb of quantity, and the most
# common sentence in applied statistics — "the odds of churn increase by 11.1%
# per additional ticket" — describes a dose-response gradient across a
# covariate, not change over time. Firing on the bare verb defaced correct
# regression prose twice in one paragraph of the live battery.
#
# So the lexicon is split: words that CARRY their own time reference always
# make a temporal claim, and bare change verbs only do so when the sentence
# supplies a time anchor.
_TEMPORAL_ANCHORED_RE = re.compile(
    r"\b(trend(?:s|ing)?|over\s+time|year[- ]over[- ]year|month[- ]over[- ]month)\b",
    re.I,
)

#: Bare change verbs. Each one still needs a TIME ANCHOR in the same sentence
#: before it makes a temporal claim, which is why this list can be broad: the
#: cost of a missing verb is a whole class of unchecked trend claims ("since
#: January, retention has RISEN steadily" certified at confidence 1.0), and the
#: cost of an extra one is nothing at all in a sentence that names no time.
_TEMPORAL_VERB_RE = re.compile(
    r"\b(increas(?:e|es|ed|ing)|decreas(?:e|es|ed|ing)|ros(?:e|en)|fell|falling|"
    r"grew|growing|declin(?:e|es|ed|ing)|risen|rising|rise[sn]?|"
    r"doubl(?:e|es|ed|ing)|tripl(?:e|es|ed|ing)|halv(?:e|es|ed|ing)|"
    r"drop(?:s|ped|ping)?|shrank|shrunk|shrink(?:s|ing)?|climb(?:s|ed|ing)?|"
    r"worsen(?:s|ed|ing)?|improv(?:e|es|ed|ing)|deteriorat(?:e|es|ed|ing)|"
    r"surg(?:e|es|ed|ing)|plummet(?:s|ed|ing)?|slow(?:s|ed|ing)?|"
    r"accelerat(?:e|es|ed|ing)|recover(?:s|ed|ing)?|reboun(?:d|ds|ded|ding))\b",
    re.I,
)

#: What makes a sentence about TIME. Matched against the sentence with any
#: column mention masked out, so a dataset that happens to have a column called
#: `tenure_months` does not turn every sentence naming it into a trend claim.
_TIME_ANCHOR_RE = re.compile(
    r"\b(?:over\s+time|year|years|month|months|quarter|quarters|week|weeks|"
    r"day|days|decade|decades|era|since|until|before|after|earlier|later|"
    r"previously|historically|annual(?:ly)?|monthly|quarterly|yearly|daily|"
    # A YEAR, not any four digits. `\d{4}` matched the `2957` inside a measured
    # r of 0.2957 and the `1196` of an honest sample size, so the sentence that
    # states the run's own headline result became a trend claim about a period
    # nobody mentioned.
    r"period|periods|q[1-4]|h[12]|fy\d{2,4}|(?<![\d.])(?:19|20)\d{2}(?![\d])|cohort\s+year|"
    r"baseline|follow[- ]up|longitudinal|time\s+series)\b",
    re.I,
)

# Backticked or quoted identifiers are how the harness names columns.
#
# The delimiters must MATCH, and the identifier may not start or end with a
# space. The old pattern accepted any opening quote with any closing quote, so
# in
#     it's `churn_q2.csv` with 3,600 rows
# the apostrophe of "it's" paired with the opening backtick and yielded the
# "identifier" `s `, judged CONTRADICTED ("no column named 's'") and rendered
# back to the user as  it'[UNSUPPORTED: s ]`churn_q2.csv`  — a gate marker
# spliced into the middle of a word, on a sentence that was entirely correct.
_IDENT_RE = re.compile(
    r"([`'\"])([A-Za-z_](?:[A-Za-z0-9_ ]{0,46}[A-Za-z0-9_])?)\1"
)


# ===========================================================================
# NEGATIVE EXISTENCE — "the data does not contain a <field>"
# ===========================================================================
#
# Read the ClaimKind.ABSENCE note first. What follows is deliberately NOT a
# semantic matcher: it reads the prose forms of "this is not here", finds the
# FIELD the clause is about, and hands the name to a judge that compares it to
# the profile. Nothing here knows what a field MEANS, and nothing here decides
# whether a missing name could have been derived from the names that are
# present — that is a different claim, and this repository has already measured
# its class and declined to build a detector for it.
_ABSENCE_TRIGGER_RE = re.compile(
    r"\b(?:"
    r"(?:does|do|did|is|are|was|were)\s+not\s+(?:appear\s+to\s+)?"
    r"(?:contain|have|include|carry|record|hold|provide|expose|track)"
    r"|there\s+(?:is|are|was|were)\s+no\b"
    r"|(?:lacks|lack|lacked|lacking)\b"
    r"|(?:has|have|had)\s+no\b"
    r"|(?:is|are|was|were)\s+(?:not\s+present|not\s+available|missing|absent)\b"
    # LAST, so the fuller forms above win the position. A bare "no" is a broad
    # trigger and is safe only because the containment rule below throws away
    # everything that is not a determiner and then a run of names: "no
    # customer_id field is present" keeps its name, "no significant difference
    # in the cost column" keeps nothing.
    r"|no\b"
    r")",
    re.I,
)

#: The clause has to be ABOUT A FIELD. Without this, "there is no evidence that
#: region drives cost" is an absence trigger followed by two real column names,
#: and the gate would refute a correct sentence with the user's own schema.
_FIELD_NOUN_RE = re.compile(r"\b(?:column|field|variable)s?\b", re.I)

_FILENAME_RE = re.compile(
    r"\b[\w./\\-]+\.(?:csv|tsv|json|jsonl|parquet|xlsx|xls|txt|md)\b", re.I
)

#: The ONLY words allowed between the negation and the run of names. Stripping
#: every stopword instead would eat the prose and then find a clean tail —
#: "there is no significant association between X and Y" reduces to "X and Y",
#: which is a field list that was never written.
_ABSENCE_DETERMINERS = frozenset({
    "a", "an", "the", "any", "no", "such", "single", "explicit", "separate",
    "dedicated", "distinct", "actual", "real", "specific", "valid", "proper",
    "direct", "usable", "its", "their", "our", "my", "your", "this", "that",
    "these", "those", "other", "second", "underlying",
})

#: Coordination INSIDE a field list — "a start_date or month column". These
#: interrupt the run of names without ending it; every other stopword does end
#: it. That is the whole of the containment rule, and it is what keeps
#: "there is no relationship between region and the cost column" out: the words
#: between the negation and the field noun are prose, not a list of names.
_ABSENCE_SEPARATORS = frozenset({"or", "and"})

#: Words that carry the negation or the grammar, never the field's name. A
#: token dropped here costs at most a missed detection; a token KEPT here
#: becomes half of a phantom field name, so the list errs long. The determiners
#: and separators above are part of it by construction rather than by a second
#: copy — two overlapping word lists is the drift this codebase keeps paying
#: for.
_ABSENCE_STOPWORDS = _ABSENCE_DETERMINERS | _ABSENCE_SEPARATORS | frozenset({
    "not", "there", "is", "are", "was", "were", "does", "do", "did", "has",
    "have", "had", "contain", "contains", "include", "includes", "including",
    "carry", "carries", "record", "records", "hold", "holds", "provide",
    "provides", "expose", "exposes", "track", "tracks", "lacks", "lack",
    "lacked", "lacking", "appear", "seem", "it", "to", "of", "in", "on",
    "for", "with", "from", "by", "but", "as", "at", "file", "files", "data",
    "dataset", "datasets", "export", "table", "tables", "present",
    "available", "missing", "absent", "given", "provided", "attached", "so",
    "because", "which", "what", "we", "i", "between", "against", "across",
    "within", "per", "each", "every", "both", "relationship", "association",
    "correlation", "difference", "effect", "evidence", "significant",
    "significance", "trend", "pattern", "value", "values", "row", "rows",
    "level", "levels", "than", "then",
})

def _absence_clause(text: str, start: int) -> tuple[int, int]:
    """The span the absence claim is made in: trigger to end of its clause.

    Stopping at the clause rather than the sentence keeps the consequence out
    of it — "... does not contain X, SO the monthly figure cannot be produced"
    — because the consequence is ordinary prose and every noun in it would
    become a candidate field.
    """
    end = len(text)
    for m in re.finditer(r"[.;:]\s|,\s+(?:so|and|which|because)\b|$", text[start:]):
        end = start + m.start()
        break
    return start, max(end, start)


def _absence_candidates(clause: str, after: int) -> list[tuple[str, int]]:
    """The field names an absence clause is about, with their offsets in it.

    CONTAINMENT IS THE WHOLE DESIGN. Candidates are read ONLY from the words
    between the negation and the field noun it governs, and that stretch has to
    be a determiner followed by a run of names. Anything else in it is prose,
    and the clause is not about a field at all.

    Without that rule "there is no relationship between region and the cost
    column" yields `region` and `cost` — two of the user's real columns — and
    the gate BLOCKS a correct sentence for denying columns it never denied.
    Measured on the working tree before this rule existed. A gate that cries
    wolf on true statements trains the reader to ignore it, which is the one
    failure mode worse than the one being fixed.
    """
    noun = _FIELD_NOUN_RE.search(clause, after)
    span = clause[after:noun.start()] if noun else clause[after:]
    words = [w for w in re.findall(r"[`'\"]?([A-Za-z_][A-Za-z0-9_]*)[`'\"]?", span)]
    while words and words[0].lower() in _ABSENCE_DETERMINERS:
        words.pop(0)
    found: list[tuple[str, int]] = []
    # A clean run of at most four tokens, coordination aside. One stray prose
    # word and the clause is not a field list.
    if words and len(words) <= 4 and not any(
        w.lower() in _ABSENCE_STOPWORDS and w.lower() not in _ABSENCE_SEPARATORS
        for w in words
    ):
        for phrase in re.split(r"\bor\b|\band\b", " ".join(words), flags=re.I):
            tokens = phrase.split()
            if tokens:
                name = " ".join(tokens[:3])
                found.append((name, max(clause.lower().find(name.lower(), after), after)))
    if noun:
        tail = re.match(
            r"\s*(?:named|called|labelled|labeled)\s+[`'\"]?([A-Za-z_][A-Za-z0-9_ ]*?)[`'\"]?\s*(?:[.,]|$)",
            clause[noun.end():],
        )
        if tail:
            found.append((tail.group(1).strip(), noun.end()))
    out: list[tuple[str, int]] = []
    seen: set[str] = set()
    for name, offset in found:
        key = name.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append((name.strip(), offset))
    return out


#: Harness vocabulary — tool names, file extensions and statistic names. An agent
#: naturally writes these in backticks ("Based on `rank_signals`..."), and
#: treating them as column claims made the gate flag a CORRECT answer. A gate
#: that cries wolf on true statements trains the reader to ignore it, which is
#: worse than no gate. These are never column references.
#: Statistics, libraries and result fields. These are genuinely a list — they
#: are not declared anywhere in this system, so there is nothing to read them
#: off. The TOOL NAMES are a different matter, and are derived below.
#: The third-party libraries the harness computes with. Not derivable from a
#: registry — they are dependencies, not product surface — and deliberately
#: short: a report naming the library it used is describing its method.
_LIBRARY_VOCABULARY = frozenset({"pandas", "numpy", "scipy"})

#: The test families the harness runs, under the names a report says them in.
#: `pearson_r`/`welch_f` are derived below from the verifier's own table; these
#: are the bare prose forms of the same tests, which no registry holds.
_TEST_PROSE_VOCABULARY = frozenset({"pearson", "spearman", "anova", "welch"})


def _statistic_key_vocabulary() -> set:
    """The statistic and count keys the harness's own results carry.

    DERIVED. This used to be `"p_value", "r", "f_stat", "n"` typed out beside
    the library names, which is the same list `verification_engine` owns and
    `adjudicate` owns — three copies of the product's statistic vocabulary, and
    a new measure added to either registry silently absent from the gate.
    """
    names: set = set()
    try:
        from app.engines.verification_engine import re_derivable_keys

        names.update(re_derivable_keys())
    except Exception:  # pragma: no cover - the gate must never fail to run
        logger.warning("statistic vocabulary: verifier unavailable", exc_info=True)
    try:
        from app.engines.adjudicate import EffectMeasure

        names.update(m.value for m in EffectMeasure)
    except Exception:  # pragma: no cover
        logger.warning("statistic vocabulary: effect measures unavailable", exc_info=True)
    return names


_STATISTICAL_VOCABULARY = _LIBRARY_VOCABULARY | _TEST_PROSE_VOCABULARY

@lru_cache(maxsize=1)
def _harness_vocabulary() -> frozenset:
    """Every name that refers to the HARNESS rather than to a data column.

    THE DEFECT, measured on alpha 02B. This was a hand-typed set of twenty
    names, and the loop has twenty-eight tools: `map_relationships`,
    `test_hypothesis`, `transform_data`, `inspect_rows`, `screen_leakage`,
    `record_hypothesis`, `train_model` and thirteen more were absent. A report
    that described its own method —

        "...using `map_relationships` to map all pairwise associations..."

    was filed UNCERTIFIED on ONE blocking verdict, "no column named
    'map_relationships' exists in the attached dataset". Naming the tool you
    used is exactly the transparency this harness asks for, and the gate
    refused the run for it.

    Read off `ACTION_SCHEMA` and the capability registry, because this
    codebase has now paid three times for the same shape — `OP_NAMES`,
    `OP_ARGUMENT_NAMES` and `_GROUNDING_TOOLS` are all derived for this
    reason. A list beside the thing it describes drifts the day a tool is
    added, and it drifts SILENTLY: the tool works, and one day a run is
    refused for mentioning it.

    Imported lazily — `agent_loop` imports THIS module, so a module-level
    import would be circular. Cached because the tool set cannot change
    within a process.
    """
    names = set(_STATISTICAL_VOCABULARY) | _statistic_key_vocabulary()
    try:
        from app.engines.agent_loop import ACTION_SCHEMA

        names.update(str(t).lower()
                     for t in ACTION_SCHEMA["properties"]["tool"]["enum"])
    except Exception:  # pragma: no cover - the gate must never fail to run
        logger.warning("harness vocabulary: tool enum unavailable", exc_info=True)
    try:
        from app.engines.capabilities import get_registry

        names.update(str(getattr(c, "id", "")).lower()
                     for c in get_registry().list())
    except Exception:  # pragma: no cover
        logger.warning("harness vocabulary: registry unavailable", exc_info=True)
    names.discard("")
    return frozenset(names)


# Words that NEGATE or HEDGE a claim in the clause before it. A causal verb
# inside "does not establish that X causes Y" is the correct scientific hedge,
# and flagging it punishes exactly the rigour the harness asks for. Likewise a
# rival explanation offered as "confounders MAY drive both" is enumerated, not
# asserted. Precision matters more than recall here: a verifier that cries wolf
# on a correct answer gets switched off, and then it protects nothing.
#: `nothing`, `none`, `neither`, `nowhere` and `nor` are here because the
#: module's own docstring says the gate must REWARD the writing they appear in.
#: "Nothing here establishes that tickets cause churn" is the limitation the
#: system rules ask for, and it was blocked as an unsupported causal assertion —
#: `"no "` is word-bounded to `no`, so not one of these negated anything.
_NEGATION_MARKERS = (
    "not", "n't", "cannot", "can not", "no ", "never", "without",
    "does not", "did not", "do not", "is not", "are not", "rather than",
    "instead of", "fails to", "unable to", "rule out", "ruled out",
    "nothing", "none", "neither", "nor", "nowhere", "stop short of",
    "stops short of", "falls short of", "precludes", "refrain",
)
_HEDGE_MARKERS = (
    "may", "might", "could", "would", "perhaps",
    # PREFIXES, so the adjective and the adverb are both hedges.
    #
    # MEASURED, alpha 12A: "offers the highest POTENTIAL impact on churn
    # reduction" was blocked while "potentially impact" would have passed —
    # the list held `potentially` and not `potential`, so the natural English
    # form was refused and the awkward one admitted. A correct, hedged
    # recommendation lost the run on one word.
    #
    # Same shape as the causal rewrite table missing `resulting in`: a
    # hand-written list of inflections is a list that is missing one.
    "potenti", "possib", "hypothes", "plausib", "suggest",
    "if ", "whether", "alternative", "rival", "candidate",
    "consistent with",
    "to prove", "to establish", "to determine", "requires", "would require",
)

#: How far back to look for a negation or hedge. One clause, roughly.
#: Markers that legitimately continue into a longer word; matched as prefixes.
_PREFIX_MARKERS = frozenset({"hypothes", "plausib", "suggest", "potenti", "possib"})

#: Result-block keys that would license a claim class. Never honoured from
#: parsed stdout: stdout is not a trust boundary, it contains user data.
_UNTRUSTED_RESULT_KEYS = frozenset({
    "design", "full_population", "time_points", "ranking", "ranked_features",
    "randomized", "interventional",
    # The ranking's candidate set and its two ends. `ranking` above is already
    # untrusted, so these cannot license anything on their own — they are here
    # because a forged pair of them would otherwise decide WHICH candidate the
    # order check accepts, which is the same authority by another route.
    "ranked_candidates", "ranked_top", "ranked_bottom",
})

#: Where `cross_check_measurement` stamps the list of keys it actually
#: re-derived, so the ledger can admit those and drop the passengers.
VERIFIED_KEYS_FIELD = "_labrynn_verified_keys"

#: The only keys the independent channel is ABLE to re-derive from the raw file:
#: the headline statistic, the row count and the p-value. Everything else in a
#: result block is a passenger by construction, so an unstamped block is
#: narrowed to these.
#:
#: READ OFF THE CHANNEL ITSELF. This used to be the same eleven strings retyped
#: here, with nothing checking the two agreed — and the copy is load-bearing:
#: it is what an unstamped block is narrowed to, so a statistic
#: `cross_check_measurement` learned to re-derive stayed ungroundable until
#: someone edited a frozenset in a module that does no re-deriving.
#:
#: Imported lazily and cached: `verification_engine` imports THIS module, so a
#: module-level import would be circular.
@lru_cache(maxsize=1)
def _cross_checkable_keys() -> frozenset:
    try:
        from app.engines.verification_engine import re_derivable_keys

        return re_derivable_keys()
    except Exception:  # pragma: no cover - the gate must never fail to run
        logger.warning("cross-checkable keys unavailable", exc_info=True)
        # Narrow rather than wide: admitting nothing is a missed grounding,
        # admitting everything launders a passenger figure.
        return frozenset()

#: Keys that NAME what was measured rather than assert a measurement. They carry
#: no figure to launder, and `add_test` needs them to record which columns the
#: test held together, so they survive the verified-keys filter.
#: PUBLIC, and the single definition. `verification_engine` kept its own copy
#: under the name `_NON_MEASUREMENT_KEYS` and the two had already drifted: that
#: one carried `alpha` and this one did not.
#:
#: The drift was not cosmetic. `_NON_MEASUREMENT_META` is built from this set
#: and gates `measured_numbers()` — the pool of legal operands for
#: `_is_derived_number`, which searches every PAIR of them under eight
#: operations. With `alpha` missing, 0.05 sat in that pool, and a constant that
#: small combines with almost anything to manufacture a match. `alpha` is a
#: parameter the run was given, never a figure it measured.
STRUCTURAL_RESULT_KEYS = frozenset({
    "status", "test", "feature", "target", "controls", "stratify_by",
    "statistic_name", "effect_measure", "model", "reason", "alpha",
})

#: The private spelling the rest of this module already uses.
_STRUCTURAL_RESULT_KEYS = STRUCTURAL_RESULT_KEYS

#: Meta keys that are bookkeeping rather than measurement. `measured_numbers`
#: must not read a derivation operand out of a column list or a design label.
_NON_MEASUREMENT_META = _STRUCTURAL_RESULT_KEYS | {
    "columns", "values", "measured_columns", "design", "ranking",
    "ranked_features", "full_population", "time_points",
    # Group LABELS, not measurements. A ranking by year would otherwise drop
    # 2019..2024 into the pool of legal derivation operands, where every PAIR
    # is searched under eight operations — the laundering this set exists to
    # stop, committed by the evidence added to stop a different one.
    "ranked_candidates", "ranked_top", "ranked_bottom",
}

_QUALIFIER_WINDOW = 90


@lru_cache(maxsize=512)
def _marker_re(marker: str) -> "re.Pattern[str]":
    """Word-boundary matcher for one marker.

    Prefix matching is used only where the marker legitimately continues into
    a longer word ("hypothes" -> hypothesised, "suggest" -> suggests).
    """
    core = re.escape(marker.strip())
    if marker.strip() in _PREFIX_MARKERS:
        return re.compile(r"\b" + core, re.I)
    return re.compile(r"\b" + core + r"\b", re.I)


def _marker_present(marker: str, clause: str) -> bool:
    return bool(_marker_re(marker).search(clause))


def _qualified_before(text: str, position: int) -> Optional[str]:
    """Return the negation/hedge governing `position`, if any.

    Looks back one clause rather than the whole sentence: a negation two
    sentences earlier does not govern this verb, and treating it as if it did
    would let a genuine causal assertion through.
    """
    start = max(0, position - _QUALIFIER_WINDOW)
    window = text[start:position].lower()
    # A clause boundary between the marker and the verb breaks the governance.
    clause = re.split(r"[.;:]\s|\bbut\b|\bhowever\b", window)[-1]
    # Markers must match as WORDS. Substring matching meant "Notably," contained
    # "not" and switched off the causal, superlative and universal gates in a
    # single adverb; "Nothing", "note" and "another" did the same. (The clause
    # split above also carried literal backspace bytes where \b was meant, so
    # "but"/"however" never actually broke governance either.)
    for marker in _NEGATION_MARKERS:
        if _marker_present(marker, clause):
            return f"negated by '{marker.strip()}'"
    for marker in _HEDGE_MARKERS:
        if _marker_present(marker, clause):
            return f"hedged by '{marker.strip()}'"
    return None


def _qualified_after(text: str, position: int) -> Optional[str]:
    """The negation/hedge in the REST of this clause, when the trigger is a NOUN.

    ENGLISH PUTS THE MODAL AFTER THE SUBJECT. `_qualified_before` reads
    "no trend can be inferred" and cannot read "trends cannot be assessed" --
    one grammar, two word orders, and only one of them was looked at. The
    judge's own docstring says it exists to stop the gate refusing "the
    limitation the system rules explicitly ask the model to state"; it stopped
    one spelling of it.

    MEASURED, FIELD_09, three live refusals of the acceptance ask:
        "...so temporal >>>trends<<< cannot be assessed."
        "...any temporal >>>trend<<< analysis would be purely descriptive."
    Both are the model declining to assert a trend, and both were filed as
    unsupported trend claims. The second-order cost is the real one: a gate
    that refuses caveats teaches the next turn to stop writing them, so an
    over-refusal on hedging language selects for overconfident answers.

    ONLY FOR A NOUN TRIGGER, which is why this is a separate function and not a
    widening of `_qualified_before`. A noun ("trend", "over time") is the
    SUBJECT -- it asserts nothing by itself and the clause's predicate decides
    whether it is claimed or declined. A change VERB ("rose", "fell") IS the
    assertion, and a later negation belongs to something else: "revenue rose
    steadily and did not fall in Q4" asserts the trend, and reading its `not`
    backwards onto `rose` would be the under-refusal this module exists to
    prevent. The callers enforce that distinction; this function does not know
    about it.

    `but` and `however` break governance exactly as they do looking back, and
    `position` is the END of the trigger so the trigger's own letters can never
    supply a marker.
    """
    window = text[position:position + _QUALIFIER_WINDOW].lower()
    clause = re.split(r"[.;:]\s|\bbut\b|\bhowever\b", window)[0]
    for marker in _NEGATION_MARKERS:
        if _marker_present(marker, clause):
            return f"negated by '{marker.strip()}'"
    for marker in _HEDGE_MARKERS:
        if _marker_present(marker, clause):
            return f"hedged by '{marker.strip()}'"
    return None


#: `1,200` is twelve hundred; `0,296` is not two hundred and ninety-six. A
#: thousands group never opens with a bare zero, and reading it as one blocked
#: an honest European-format correlation as unsupported.
_THOUSANDS_RE = re.compile(r"(?!0,)\d{1,3}(?:,\d{3})+")


def _normalize_number(token: str) -> Optional[str]:
    """One written figure -> its canonical decimal string, or None.

    `.` and `,` swap roles between locales, and reading them the American way
    everywhere both invented figures and blocked honest ones: `0,7%` became 7
    and grounded itself against an unrelated `columnCount = 7`, while an honest
    `r = 0,2957` was reported as unsupported. The rule used here is the one a
    reader applies — the LAST separator is the decimal point, unless the commas
    form complete three-digit groups, in which case they are thousands.
    """
    raw = (token or "").strip()
    # EVERY TYPESET DASH BECOMES THE ASCII ONE FIRST. `_SIGN_RE` lets them
    # into the TOKEN; `float()` accepts exactly one of them. Folded here, in
    # the one function that turns a written figure into a number, rather
    # than at each of the four places below that inspect a sign -- a second
    # copy of "which dashes are minus signs" is how the matcher starts
    # disagreeing with the extractor about what the text said.
    raw = raw.translate(_MINUS_TO_ASCII)
    # LaTeX spellings are removed BEFORE the `.`/`,` locale rules below, which
    # reason about separator positions and would read a leftover brace as part
    # of the number.
    raw = _LATEX_PERCENT.sub("%", raw)
    raw = _LATEX_THOUSANDS.sub(",", raw)
    raw = raw.rstrip("%").strip()
    # SUPERSCRIPTS BECOME THE ASCII SPELLING FIRST, so the one exponent rule
    # below reads both. Translating here rather than adding a second exponent
    # pattern: two patterns for one notation is two answers to one question,
    # and the second one drifts. Without this the superscript form matched as a
    # single token and then normalised to NOTHING — the figure did not become
    # two numbers any more, it disappeared, which grounds just as badly.
    if any(ch in raw for ch in _SUPERSCRIPT_DIGITS + _SUPERSCRIPT_SIGN):
        raw = raw.translate(str.maketrans(
            _SUPERSCRIPT_DIGITS + _SUPERSCRIPT_SIGN, "0123456789-+"))
        # `10⁻⁶` became `10-6`; the exponent rule wants `10^-6`.
        raw = re.sub(r"(?<=10)(?=[-+]?\d)", "^", raw, count=1)
    # `9.34 \times 10^{-46}` -> `9.34e-46`, so the rest of this function and
    # every caller see an ordinary number. Done here rather than by rewriting
    # the answer text, because the claim's SPAN has to keep pointing at what
    # the model actually wrote for `_quote_span` to mark the right words.
    sci = _SCI_NOTATION_RE.fullmatch(raw)
    exponent = _SCI_EXPONENT_RE.search(raw) if sci else None
    if sci and exponent:
        mantissa = raw[:exponent.start()]
        for token_ in ("\\times", "\\cdot", "\u00d7", "\u22c5", "*", "x", "X", "10", "^", "{"):
            mantissa = mantissa.replace(token_, " ")
        mantissa = mantissa.strip()
        raw = f"{mantissa or '1'}e{exponent.group(1)}"
    sign = ""
    if raw[:1] in ("+", "-") or raw[:1] in _UNICODE_MINUS:
        sign, raw = raw[0], raw[1:]
        if sign in _UNICODE_MINUS:
            sign = "-"
    if not raw:
        return None
    if "." in raw and "," in raw:
        raw = (raw.replace(".", "").replace(",", ".")
               if raw.rindex(",") > raw.rindex(".") else raw.replace(",", ""))
    elif "," in raw:
        raw = raw.replace(",", "") if _THOUSANDS_RE.fullmatch(raw) else raw.replace(",", ".")
    try:
        float(sign + raw)
    except ValueError:
        return None
    return sign + raw


def _to_float(token: str) -> Optional[float]:
    normalized = _normalize_number(token)
    return None if normalized is None else float(normalized)


def numbers_in_text(text: str) -> list[float]:
    """Every figure written in `text`, parsed. Public so other routes compare
    NUMBERS instead of inventing their own string matching."""
    return _numbers_in(text)


def number_is_present(value: float, pool: Iterable[float]) -> bool:
    """Is `value` one of these observed numbers, at the precision it is written?

    The gRPC audit route asked `str(claimed) in stdout`, which rejected every
    honest integer (`"1196.0"` is not in `"n = 1196"`) and accepted a forged
    `0.9412` against `"the index was 10.94125 units"`. One comparison, in one
    place, so the two routes cannot drift apart again.
    """
    return _is_grounded_number(f"{float(value):g}", pool)


def _hedged(claim: "Claim", label: str, qualifier: str) -> "ClaimVerdict":
    """A hedge lowers CONFIDENCE. It never licenses a claim class.

    `_judge_causal` was fixed to say so; the other three judges returned
    GROUNDED for a hedged claim, and a GROUNDED verdict is exactly what
    `certifiable` requires — so "it is plausible that plan_tier is the dominant
    driver of churn" did not merely slip past the ranking check, it POSITIVELY
    CERTIFIED, and a single conventional verb switched off three of the four
    checks this module exists to run.
    """
    return ClaimVerdict(
        claim, Verdict.UNVERIFIABLE,
        f"{label} is {qualifier}, but a hedge is not evidence: the run recorded nothing that "
        f"settles it either way",
        unresolved=True,
    )


def _sentence_containing(text: str, position: int) -> str:
    for m in _SENTENCE_RE.finditer(text or ""):
        if m.start() <= position < m.end():
            return m.group()
    return text or ""


def _numbers_in(text: str) -> list[float]:
    out: list[float] = []
    for m in _NUM_RE.finditer(text or ""):
        token, start = m.group(), m.start()
        # A '-' glued to a preceding digit is a RANGE separator, not a sign.
        # `extract_claims` has always known that; this function, which BUILDS
        # THE LEDGER, did not — so "range 2020-2024" put a -2024 into the
        # grounding pool and a claim of "-2024" grounded against a number
        # nobody wrote.
        if token[:1] in "+-" and start > 0 and (text[start - 1].isdigit()):
            token = token[1:]
        value = _to_float(token)
        if value is not None:
            out.append(value)
    return out


def _tolerance_for(token: str, normalized: str) -> float:
    """How close a recorded figure must sit to match this one AS WRITTEN.

    THIS IS ALSO WHY NOTATION DOES NOT DECIDE GROUNDING. The comparison in
    `_best_match` is `abs(candidate - value) <= tolerance` over floats — never
    a string test — so a claim of `1.5e3` grounds against a recorded `1500`
    and a claim of `1500` grounds against a recorded `1.5e3`. The two are the
    same number and the gate's question is whether the run MEASURED it, not
    whether the writer typed it the way the run printed it.

    The tolerance is HALF AN ULP OF THE FIGURE AS WRITTEN, which is the only
    rule that survives both directions: `1.5e3` is written to one decimal of
    mantissa at exponent 3, so it is checked to +/- 50 and a measured 1478
    grounds it, because 1478 IS 1.5e3 to the precision its author chose;
    `1500` is written to no decimals, so it is checked to +/- 0.5 and 1478
    does not. Tightening either one would refuse an honest figure reported at
    display precision; loosening it is how `p = 1e-30` once matched every
    correlation in the ledger.
    """
    lowered = normalized.lower()
    if "e" in lowered:
        # Half an ulp of the MANTISSA, scaled by the exponent. A fixed 0.5 made
        # `p = 1e-30` match every correlation ever recorded (it is within 0.5 of
        # all of them), and a flat relative epsilon refused an honest p-value
        # written at display precision — `5.771e-22` for a measured
        # 5.77138...e-22 — which is how every run reports one.
        mantissa, _, exponent = lowered.partition("e")
        decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
        return 0.5 * (10 ** -decimals) * (10 ** int(exponent))
    decimals = len(normalized.split(".")[1]) if "." in normalized else 0
    return 0.5 * (10 ** -decimals) if decimals else 0.5


def _number_candidates(
    token: str, normalized: str, pool: Iterable[float]
) -> list[tuple[float, float, int]]:
    """Every observed number this figure could be reporting, as triples of
    (the value IN THE FIGURE'S UNITS, the value AS RECORDED, the READING USED).

    The third element is 0 when the observation carries the figure as written
    and 1 when it only carries it after the percent/proportion swap below. It
    is the swap flag the ranking in `_best_match` needs, and it is returned
    from HERE rather than recomputed there because the swap rule has one owner:
    a second copy of "may this token be read the other way" is how a citation
    starts disagreeing with the verdict attached to it.

    Percentages are frequently reported as proportions and vice versa — but
    only a figure WRITTEN as one of those two is a candidate. Applying the
    swap to any token made a measured r of 0.029 ground the claim "the odds
    ratio is 3" (0.029 * 100 = 2.9, and a 0-decimal token carries a tolerance
    of 0.5), so a bare small integer matched almost anything in the pool.
    `$12\\%$` ends with "%" only after the escape is folded away; testing the
    RAW token meant an escaped percent lost the swap and could not be
    grounded by the proportion it was written from.

    The pair is kept rather than one number because the halves serve different
    purposes and only one of them is a measurement. The first is what to
    COMPARE against; the second is the only one that may be QUOTED, because
    `observed * 100.0` is the swap's own arithmetic — a recorded 0.2957697
    swaps to 29.576970000000003, and quoting THAT while telling a run its
    figure lost precision would publish IEEE-754 noise as a measurement, which
    is the exact act this comparison exists to catch.
    """
    decimals = len(normalized.split(".")[1]) if "." in normalized else 0
    swap = ("e" not in normalized.lower()
            and (token.rstrip().rstrip("$").endswith("%") or decimals >= 2))
    out: list[tuple[float, float, int]] = []
    for observed in pool:
        out.append((observed, observed, 0))
        if swap:
            out.append((observed * 100.0, observed, 1))
            out.append((observed / 100.0, observed, 1))
    return out


#: The figure is written in the units the observation recorded it in.
_READ_AS_WRITTEN = 0
#: The observation only carries the figure after the percent/proportion swap.
#: RANKED BELOW `_READ_AS_WRITTEN`, and that ordering is the whole fix:
#: MEASURED at `b19bea2`, a claimed `0.11` bound to a dataset profile because
#: the profile held the integer `11` (a column maximum) and 11/100 is 0.11
#: exactly, while the ranking that actually produced the figure held
#: 0.11484708 — a nearer reading of the claim, a worse arithmetic distance.
#: Distance alone picks the profile. Distance BENEATH the reading picks the
#: ranking, because a coincidence in another unit is not a closer record than
#: a rounding in this one.
_READ_BY_UNIT_SWAP = 1


def _best_match(
    token: str, normalized: str, pool: Iterable[float]
) -> Optional[tuple[int, float]]:
    """How well this pool carries the figure: `(reading, distance)`, or None.

    NEAREST WITHIN A READING, not nearest overall: a pool holding both 5.0 and
    4.9987 grounds "5" on either, and a caller asking WHICH one then has two
    contradictory answers — so the answer is ordered, and the order puts the
    reading first. A tuple sorts the way the ranking wants to read it: an exact
    hit as written beats a rounded hit as written beats anything that needed
    the unit swapped.

    None means the pool does not contain this figure under ANY reading at the
    precision it was written to. That is the same question `_is_grounded_number`
    asks and it is answered here once, so the resolver cannot accept an
    observation the judge rejected or reject one it accepted.
    """
    value = float(normalized)
    tolerance = _tolerance_for(token, normalized)
    best: Optional[tuple[int, float]] = None
    for candidate, _recorded, reading in _number_candidates(token, normalized, pool):
        distance = abs(candidate - value)
        if distance <= tolerance and (best is None or (reading, distance) < best):
            best = (reading, distance)
    return best


#: Words that carry a NEGATIVE direction for a bare magnitude beside them.
#: Deliberately small: each one has to be unambiguous about direction on its
#: own, because a wrong entry lets a positive figure ground against a negative
#: measurement.
_DOWNWARD_RE = re.compile(
    r"\b(lower|less|fewer|below|decreas(?:e|es|ed|ing)|reduc(?:e|es|ed|tion|ing)|"
    r"declin(?:e|es|ed|ing)|drop(?:s|ped|ping)?|fell|falls?|falling|"
    r"negative|worse|shorter|smaller|weaker)\b",
    re.I,
)


def _sentence_of(claim: "Claim") -> str:
    """The one sentence a claim sits in, out of the answer it came from.

    `Claim.context` is the WHOLE answer, so any rule that reads direction from
    it would let one "lower" anywhere license every figure in the text.
    """
    text = str(getattr(claim, "context", "") or "")
    start = int((getattr(claim, "span", (0, 0)) or (0, 0))[0])
    for m in _SENTENCE_RE.finditer(text):
        if m.start() <= start < m.end():
            return m.group()
    return text


def _is_grounded_number(token: str, pool: Iterable[float]) -> bool:
    """A figure is grounded if some observed number matches it at the precision
    the claim was written to. 0.296 matches a measured 0.2957; 0.3 does not
    require 0.300000."""
    normalized = _normalize_number(token)
    if normalized is None:
        return False
    return _best_match(token, normalized, pool) is not None


#: A word that could be the SUBJECT of a claim: a column, a level, a metric
#: name. Three characters minimum, for the reason `_printed_in` gives.
_SUBJECT_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,}")

#: Where an accepted observation sorts when the ranking cannot score it at all.
#: Below every reading, above nothing — it keeps an unscorable item in the
#: order rather than dropping it, because `matches` accepted it and the
#: resolver is not allowed to overrule the judge.
_UNRANKED = _READ_BY_UNIT_SWAP + 1


def _numeric_rank(claim: "Claim", token: str) -> Callable[["Evidence"], tuple[int, float, int]]:
    """The order a figure's accepted evidence is cited in.

    Four rungs, in the order a reader would check them by hand:

    1. **exact** — an observation records this figure as written, to the digit;
    2. **rounded** — an observation records it at more precision than the
       answer states, still in the units written;
    3. **semantic** — between observations that carry the figure equally well,
       the one whose text names what the CLAIM'S OWN SENTENCE is about;
    4. **same step / tool** — nothing above separates them, so the earlier
       record wins, which is the behaviour every unranked caller already has.

    Rungs 1 and 2 are one comparison, not two: `_best_match` returns
    `(reading, distance)` and an exact hit is a distance of zero, so the tuple
    orders them without a second threshold to calibrate. The READING comes
    first and that is the load-bearing decision — see `_READ_BY_UNIT_SWAP`.

    NOTHING HERE ADMITS EVIDENCE. `ref_of` applies this only to the items the
    judge's own predicate already accepted; an observation this function
    cannot score still sorts, at `_UNRANKED`, rather than being refused.
    """
    normalized = _normalize_number(token)
    subject = {w.lower() for w in _SUBJECT_WORD_RE.findall(_sentence_of(claim))}
    subject -= _ABSENCE_STOPWORDS

    def key(evidence: "Evidence") -> tuple[int, float, int]:
        match = (_best_match(token, normalized, _numbers_in(evidence.content))
                 if normalized is not None else None)
        reading, distance = match if match is not None else (_UNRANKED, 0.0)
        named = subject & {w.lower() for w in _SUBJECT_WORD_RE.findall(evidence.content)}
        return (reading, distance, -len(named))

    return key


def _provenance_of(
    verdict: "ClaimVerdict",
    ledger: "EvidenceLedger",
    reported_pool: list[float],
    measured_pool: list[float],
) -> Optional[Provenance]:
    """Whose figure this grounded verdict rests on. See `Provenance`.

    TWO POOLS FOR A FIGURE, THE CITED ITEM FOR EVERYTHING ELSE, and the split
    is not arbitrary. A figure is a value, so "does a source carry it" and
    "does a measurement carry it" are both askable and the answer to BOTH is
    what `REPRODUCED` means -- one `supporting_ref` names one observation and
    can never say that two kinds of evidence agree. A column name or a
    superlative has no second reading to compare, so there the cited
    observation is the whole answer.

    ASKED WITH `_is_grounded_number`, THE JUDGE'S OWN PREDICATE, over pools
    that partition the one the judge used. This is `ref_of`'s rule restated:
    a second, looser copy of "what carries this" is how a label starts
    disagreeing with the verdict it is attached to. It cannot invent support
    either -- the verdict is already GROUNDED before this is asked, and a
    figure neither pool carries (a derivation, or a magnitude the sentence
    signed in words) falls through to the cited item rather than being
    relabelled.

    None wherever it would be a guess: anything not GROUNDED, and a grounded
    claim whose judge cited nothing.
    """
    if verdict.verdict is not Verdict.GROUNDED:
        return None
    if verdict.claim.kind is ClaimKind.NUMERIC:
        in_reported = _is_grounded_number(verdict.claim.text, reported_pool)
        in_measured = _is_grounded_number(verdict.claim.text, measured_pool)
        if in_reported and in_measured:
            return Provenance.REPRODUCED
        if in_reported:
            return Provenance.REPORTED
        if in_measured:
            return Provenance.MEASURED
    cited = ledger.by_ref(verdict.supporting_ref)
    if cited is None:
        return None
    return Provenance.REPORTED if cited.kind in REPORTED_KINDS else Provenance.MEASURED


#: Below this RELATIVE difference two doubles are the same value as far as any
#: measurement goes: it is the arithmetic's own representation error, not a
#: digit anyone observed. Without it, an answer of "0.3" against a recorded
#: 0.1 + 0.2 = 0.30000000000000004 would be reported as having dropped
#: precision, which is a statement about IEEE-754 and not about the run.
_FLOAT_NOISE_REL = 1e-15

#: How far past its own written precision the harness will still look for the
#: observation a figure REPORTS. Six significant digits of agreement is far past
#: coincidence — the pool holds arbitrary sample values, and
#: `_is_grounded_number`'s own history (a measured 0.029 "grounding" a claimed
#: 3) is what a loose threshold here would reproduce. Anything further away is
#: simply a number the gate has already judged on its own terms.
#: How close two values must be before one can be called the record the other
#: REPORTS. Set at float-precision, not at "looks similar".
#:
#: MEASURED: at 1e-6 this window is 7.7 for a seven-digit figure, so the
#: unrelated id 7700003 sat inside the window of 7700000 and a run was told
#: "the value recorded is 7700003" about a different measurement. Six
#: significant digits of agreement between large numbers is coincidence; twelve
#: is the same double arriving by two routes. The distinction this constant has
#: to draw is "same measurement" against "near each other", and only a window
#: at the precision a double actually carries draws it.
_SAME_MEASUREMENT_REL = 1e-9
#:
#: CALIBRATED BETWEEN TWO MEASURED ENDPOINTS, not picked:
#:   3.4e-12 relative — the same double arriving by two routes (a proportion
#:                      recorded at 0.295769700001 against a figure written as
#:                      29.57697000000%), which MUST be recognised;
#:   3.9e-7  relative — an unrelated id 7700003 beside a figure of 7700000,
#:                      which must NOT be.
#: Anything in between separates them; 1e-9 sits ~300x above the first and
#: ~400x below the second, so neither endpoint is near the edge. Tightening to
#: float epsilon fails the first (accumulated arithmetic drifts well past
#: 2.2e-16); widening toward 1e-6 fails the second.


def _fuller_record(token: str, pool: Iterable[float]) -> Optional[float]:
    """The recorded observation this figure reports, when the RECORD carries
    digits the figure does not. None whenever there is nothing honest to say.

    MEASURED, DABstep 1871. The ledger held `-0.94810300000017`; the answer
    filed `-0.94810300000000`. The run computed the right number, rounded it,
    and then PADDED ZEROS back on — so the answer asserted fourteen decimals
    while only six of them were ever measured, and the padding made the loss
    invisible to a reader, who cannot tell a genuinely precise figure from one
    wearing precision it never had. The harness can tell, because it holds both
    sides: this function is that comparison, and it is between the ANSWER and
    the EVIDENCE, never against the objective's phrasing.

    TRAILING ZEROS ARE NOT COUNTED, deliberately. A figure written to fourteen
    decimals asserts fourteen decimals whether the last eight are zeros or not,
    so the act is measured the only way it can be measured — how far the written
    value sits from the recorded one, against the precision the writing claims.
    `_tolerance_for` already owns that rule for the grounding check; counting
    zeros would be a second, weaker copy of it that fires only when the padding
    happens to overshoot the point of divergence.

    UNIQUENESS IS REQUIRED, and it is what keeps this honest. "The observation
    this figure reports" means nothing when several are near enough to be it:
    against a pool holding 22.9 and a measured 23.4137, "about 23%" sits within
    the half-unit its own precision buys of BOTH, and naming the nearer one
    would publish a measurement the run never made. Grounding may ask "is ANY
    observation close enough" — it only needs one to exist. Naming one has to
    ask "is exactly ONE", and decline otherwise.
    """
    normalized = _normalize_number(token)
    if normalized is None:
        return None
    value = float(normalized)
    # Wide enough for both callers: a figure that matched at its own written
    # precision, and one that missed by less than a real difference.
    # THE FIGURE'S OWN CLAIMED PRECISION, and nothing wider.
    #
    # A relative window was used here to catch near-misses, and it named
    # unrelated numbers: `_SAME_MEASUREMENT_REL * 7_700_000` is 7.7, so an
    # unrelated id `7700003` sat inside the window of the figure `7700000` and
    # the run was told "the value recorded is 7700003" about a different
    # measurement. Any window wider than what the figure claims will do that,
    # because six significant digits of agreement between large numbers is
    # coincidence, not identity.
    #
    # The cost is real and accepted: a figure whose error EXCEEDS its claimed
    # precision now names nothing, and the run falls back to the existing
    # "appears in no recorded observation" reason. That is the honest outcome —
    # there is no record it reports, only one it is near — and a wrong name
    # costs a run steps and sends it to a value that was never its measurement.
    window = max(_tolerance_for(token, normalized), _SAME_MEASUREMENT_REL * abs(value))
    near = {
        recorded: candidate
        # IN THE FIGURE'S UNITS. `_number_candidates` also offers the
        # percent/proportion swap, which grounding wants (is ANY observation
        # this figure, in any reading?) and naming must not: telling a run that
        # wrote "29.6%" that its record is `0.2957` invites it to file a figure
        # a hundred times too small, in the one message meant to correct it.
        for candidate, recorded, _reading in _number_candidates(token, normalized, pool)
        if abs(candidate - value) <= window
    }
    if len(near) != 1:
        return None
    recorded, candidate = next(iter(near.items()))
    if abs(candidate - value) <= _FLOAT_NOISE_REL * max(abs(candidate), abs(value)):
        # The figure already carries every digit the record distinguishes.
        return None
    # IN THE FIGURE'S OWN UNITS, which is `candidate` — the recorded value after
    # whatever percent/proportion reading matched it.
    #
    # Returning the value AS RECORDED avoided quoting the swap's arithmetic, and
    # cost more than it saved: a run that wrote "29.6%" was told its record is
    # `0.2957697` and instructed to cite it as recorded, which files a figure a
    # hundred times too small — in the one message meant to correct it. On the
    # grounded half the sentence was simply false: 29.6% does not state
    # 0.2957697 to fewer digits, it is a different unit.
    #
    # The conversion can carry a last-place artefact (0.2957697 * 100 is
    # 29.576970000000003). That is immaterial beside naming a number in a unit
    # the run is not writing in, and it is the true product of the reading that
    # matched.
    return candidate


#: How many MEASURED numbers enter the pairwise derivation search.
#:
#: This was 60 numbers drawn from the whole grounding text, which on a realistic
#: ledger meant ~150 raw sample values and column means, 1.8k pairs, 14.4k
#: candidate expressions — and a measured **65-96% false-certification rate on
#: randomly fabricated figures**. The pool is now `measured_numbers()` (the
#: scalars a recorded test reported), and 12 caps what a single crafted result
#: block can widen it to. Both halves matter: a small pool of real measurements
#: is a derivation, a large pool of arbitrary values is a search.
_DERIVATION_POOL = 12


def _is_derived_number(token: str, pool: Iterable[float],
                       *, difference_only: bool = False) -> Optional[str]:
    """Is this figure an arithmetic DERIVATION of two recorded numbers?

    An agent that measures 0.6945 and 0.6941 and reports the difference
    "+0.0004", or measures 347 churners in 1200 rows and reports "28.92%", has
    fabricated nothing — but the literal string appears in no observation, and
    the gate blocked all three on one correct answer. Only the four operations
    a report actually performs are admitted (difference, ratio, percentage,
    complement percentage), and only over a bounded pool.

    Returns a human-readable derivation, or None.
    """
    normalized = _normalize_number(token)
    if normalized is None:
        return None
    value = float(normalized)
    tolerance = _tolerance_for(token, normalized)
    numbers = list(dict.fromkeys(pool))[:_DERIVATION_POOL]
    for i, a in enumerate(numbers):
        for b in numbers[i + 1:]:
            # `difference_only` IS A MEASURED RESTRICTION, NOT A TASTE. See
            # `EvidenceLedger.margin_pools`: over two sibling group means a
            # subtraction is the report ("leads by 3.83 units", which is what
            # the protocol asks for in those words) while `100 * a / b` piles
            # candidate values into the 90-130 band, and a bare integer claim
            # carries a half-unit tolerance that then catches them. Measured
            # cost of admitting the other six operations over cells: 3.00%
            # false certification against 1.12%. The cost of refusing them is
            # that "6.6% higher than the runner-up" is not a derivation off an
            # aggregate; that sentence is not the deliverable and nearly
            # tripling the rate to buy it is not a trade this gate makes.
            operations = (
                (f"{a:g} - {b:g}", a - b),
                (f"{b:g} - {a:g}", b - a),
            ) if difference_only else (
                (f"{a:g} - {b:g}", a - b),
                (f"{b:g} - {a:g}", b - a),
                (f"{a:g} / {b:g}", (a / b) if b else None),
                (f"{b:g} / {a:g}", (b / a) if a else None),
                (f"100 * {a:g} / {b:g}", (100.0 * a / b) if b else None),
                (f"100 * {b:g} / {a:g}", (100.0 * b / a) if a else None),
                (f"100 - 100 * {a:g} / {b:g}", (100.0 - 100.0 * a / b) if b else None),
                (f"100 - 100 * {b:g} / {a:g}", (100.0 - 100.0 * b / a) if a else None),
            )
            for expr, candidate in operations:
                if candidate is None:
                    continue
                if abs(candidate - value) <= tolerance:
                    # A "derivation" that just reproduces one of its own
                    # operands proves nothing: subtracting a recorded p-value of
                    # 1e-29 from x yields x, which would let any recorded figure
                    # ground its own NEGATION. Sign is meaning; refuse it.
                    if min(abs(abs(a) - abs(value)), abs(abs(b) - abs(value))) <= tolerance:
                        continue
                    return expr
    return None


def _inflections(token: str) -> set[str]:
    """A column-name token and the forms English writes it in.

    A column is `churned` and `support_tickets`; a person writes "churn" and
    "ticket volume". Without this the gate could not see that "Churn is
    governed by ticket volume" is a sentence about two of the user's own
    columns, so it produced no claim at all and the sentence certified beside
    an honest one. Deliberately only the two regular inflections that turn a
    column name into its prose form — this is not a stemmer, and a wrong guess
    costs at most one UNVERIFIABLE line.
    """
    forms = {token}
    if token.endswith("ed") and len(token) > 4:
        forms.add(token[:-2])
    if token.endswith("s") and not token.endswith("ss") and len(token) > 4:
        forms.add(token[:-1])
    else:
        forms.add(token + "s")
    return forms


def column_surface_forms(columns: Iterable[str]) -> list[tuple[str, str]]:
    """Ways a column can be NAMED in prose, longest first.

    A researcher writes "plan tier", not `plan_tier`, and "tenure" for
    tenure_months. Underscore/hyphen variants are exact renderings of the same
    identifier; a bare token is admitted only when it is long enough to be
    distinctive AND belongs to exactly one column, so "id" or "count" never
    stands in for a column.
    """
    columns = [str(c) for c in columns if c]
    forms: dict[str, str] = {}
    token_owner: dict[str, set[str]] = {}
    for column in columns:
        lowered = column.strip().lower()
        forms.setdefault(lowered, column)
        spaced = re.sub(r"[_\-]+", " ", lowered).strip()
        if spaced and spaced != lowered:
            forms.setdefault(spaced, column)
        # Some public datasets use concatenated labels (`yearsmarried`,
        # `dayofyear`) while analysts write the label with spaces. Admit only a
        # full-label surface form, never the trailing fragment as a standalone
        # alias, so "married" alone does not become a column claim.
        if " " not in spaced and lowered.isalpha():
            for prefix in sorted(_PROSE_WORDS, key=len, reverse=True):
                if len(prefix) < 4:
                    continue
                rest = lowered[len(prefix):]
                if lowered.startswith(prefix) and len(rest) >= 4:
                    forms.setdefault(f"{prefix} {rest}", column)
                    break
        for token in re.split(r"[_\-\s]+", lowered):
            # 4 characters, not 5: 'tier' is the distinctive half of plan_tier
            # and three of the audit's invisible sentences turn on it. A false
            # match costs one UNVERIFIABLE line, never a block, so recall is
            # the right side to err on here.
            if len(token) >= 4:
                for form in _inflections(token):
                    token_owner.setdefault(form, set()).add(column)
    for token, owners in token_owner.items():
        if len(owners) == 1:
            forms.setdefault(token, next(iter(owners)))
    return sorted(forms.items(), key=lambda kv: -len(kv[0]))


#: Everyday English words that are ALSO common column-name fragments. A word on
#: this list may not stand in for a column on the strength of being a sub-token
#: of one — it has to be written as a column reference (backticked or quoted).
#:
#: This is the phantom-column fix. `customer_id` contributed the bare alias
#: `customer`, so the ordinary English phrase "the odds of customer churn"
#: registered a column the sentence never mentions, every relational claim was
#: then judged against a column set no test covered, and the gate reported
#: UNVERIFIABLE — permanently, on correct work. The list only suppresses
#: DERIVED aliases: a dataset with a column literally named `customer` still
#: matches the word "customer" everywhere it appears.
_PROSE_WORDS = frozenset({
    "account", "accounts", "amount", "average", "case", "cases", "class",
    "code", "cost", "count", "customer", "customers", "data", "date", "days",
    "detail", "details", "event", "events", "file", "first", "flag", "full",
    "group", "groups", "high", "hour", "hours", "index", "info", "item",
    "items", "label", "last", "level", "levels", "line", "list", "low", "main",
    "mark", "mean", "member", "members", "month", "months", "name", "note",
    "number", "order", "part", "people", "period", "person", "plan", "price",
    "product", "quarter", "rate", "real", "record", "records", "result",
    "results", "row", "rows", "score", "size", "source", "status", "support",
    "term", "test", "text", "time", "total", "type", "unit", "user", "users",
    "value", "values", "week", "year", "years",
})


def _is_derived_alias(form: str, column: str) -> bool:
    """Is `form` a sub-token of the column rather than a spelling of its name?"""
    lowered = column.strip().lower()
    return form != lowered and form != re.sub(r"[_\-]+", " ", lowered).strip()


def columns_mentioned(sentence: str, forms: list[tuple[str, str]]) -> dict[str, tuple[int, int]]:
    """Columns named in this sentence -> the span of the first mention.

    Matches are consumed left-to-right longest-first, so "plan tier" never also
    counts as a separate bare "tier".

    A DERIVED alias (a sub-token of a longer column name) that is also an
    everyday English word only counts when it is written as a column reference —
    inside backticks or quotes. Ordinary prose using the noun is not a mention.
    """
    lowered = sentence.lower()
    taken: list[tuple[int, int]] = []
    found: dict[str, tuple[int, int]] = {}
    for form, column in forms:
        if column in found:
            continue
        quoted_only = form in _PROSE_WORDS and _is_derived_alias(form, column)
        for m in re.finditer(r"\b" + re.escape(form) + r"\b", lowered):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            if quoted_only and not _quoted_at(lowered, m.start(), m.end()):
                continue
            taken.append(m.span())
            found[column] = m.span()
            break
    return found


def _quoted_at(text: str, start: int, end: int) -> bool:
    """Is the span wrapped in matching backticks/quotes — i.e. written as code?"""
    if start == 0 or end >= len(text):
        return False
    return text[start - 1] == text[end] and text[start - 1] in "`'\""


#: A sentence. The `(?<=\d)\.(?=\d)` arm is load-bearing: without it
#: "We measured r = 0.296 for support_tickets against churned." is THREE
#: sentences, the relational claim lands in the fragment "296 for
#: support_tickets against churned" and the licence check never sees the verb
#: that licensed it.
_SENTENCE_RE = re.compile(r"(?:[^.!?\n]|(?<=\d)\.(?=\d))+(?:[.!?]+|\n|$)")

#: Suffixes that make a bare digit a magnitude claim: `5x`, `3-fold`, `7 times`.
_MULTIPLIER_SUFFIX_RE = re.compile(r"\s*(?:x\b|×|-\s*fold\b|\s+times\b|\s+fold\b)", re.I)

#: Words that name a STATISTIC. A single digit in a sentence containing one is
#: the value of that statistic ("the odds ratio is 3"), not prose ("3 groups").
_STATISTIC_NOUN_RE = re.compile(
    r"\b(?:r|p|n|auc|roc|odds\s+ratio|hazard\s+ratio|risk\s+ratio|correlation|"
    r"coefficients?|effect\s+sizes?|lift|means?|medians?|averages?|ratios?|"
    r"rates?|proportions?|shares?|percentages?|percentage\s+points?|"
    r"p[-\s]?values?|statistics?|estimates?|accuracy|precision|recall|f1|"
    r"rmse|mae|r2|variance|std|standard\s+deviation|quartiles?|percentiles?|"
    r"sample\s+sizes?|rows?|columns?|observations?|records?|counts?|"
    r"cardinality|levels?|categories|classes)\b",
    re.I,
)


def _single_digit_is_a_measurement(text: str, token: str, start: int, end: int) -> bool:
    """Is this one-digit figure written as a measurement?"""
    if token.endswith("%"):
        return True
    if _MULTIPLIER_SUFFIX_RE.match(text[end:end + 8]):
        return True
    for s, body in ((m.start(), m.group()) for m in _SENTENCE_RE.finditer(text)):
        if s <= start < s + len(body):
            return bool(_STATISTIC_NOUN_RE.search(body))
    return bool(_STATISTIC_NOUN_RE.search(text))


def extract_claims(text: str, ledger: Optional["EvidenceLedger"] = None) -> list[Claim]:
    """Decompose text into atomic checkable claims. Deterministic, no model.

    With a ledger supplied the extractor also sees RELATIONAL claims: sentences
    asserting something about two or more of the dataset's own columns. Without
    one it behaves exactly as before, so every existing caller is unaffected.
    """
    if not text:
        return []
    claims: list[Claim] = []
    thresholds = [m.span() for m in _THRESHOLD_RE.finditer(text)]
    thresholds += [m.span() for m in _SPEC_RE.finditer(text)]

    def inside_threshold(pos: int) -> bool:
        return any(a <= pos < b for a, b in thresholds)

    for m in _NUM_RE.finditer(text):
        token = m.group()
        start, end = m.span()
        # A '-' glued to a preceding digit is a RANGE separator, not a sign:
        # "95% CI 0.84-1.02" is two figures, and reading the second as -1.02
        # invented a negative number that appears nowhere and blocked it. Same
        # for "2020-2024" and "12-18 months".
        if token[0] in "+-" and start > 0 and text[start - 1].isdigit():
            token = token[1:]
            start += 1
        digits = token.rstrip("%").lstrip("+-").replace(".", "").replace(",", "")
        if inside_threshold(start):
            continue
        # A single digit is prose ("2 groups") far more often than a statistic,
        # so it is skipped — but skipping it unconditionally made EVERY
        # single-digit figure invisible to the gate: `9%`, `5x`, `7 times`, and
        # a bare `The odds ratio is 3.` all reported numeric-claims=[] and
        # blocking=0 on a ledger that contained none of them. It is admitted
        # when the writing marks it as a measurement — a percent or multiplier
        # suffix, or a sentence that names the statistic it is the value of.
        if len(digits) <= 1 and not _single_digit_is_a_measurement(text, token, start, end):
            continue
        # A NUMERIC CLAIM IS A CLAIM ABOUT A NUMBER. A token this module's own
        # normaliser cannot read as one is not a figure the writer stated; it is
        # a RECORD — a comma-joined row of a table the answer quoted.
        #
        # `_is_grounded_number` compares floats, and `_to_float` is
        # `_normalize_number` — so such a token can never match any pool, for
        # any evidence. Its verdict was UNGROUNDED, and BLOCKING, before the
        # ledger was looked at. MEASURED over the 245 recorded (answer, ledger)
        # pairs in `workspace/`: 48 distinct such tokens, 87 claims, in 26 runs,
        # 87 of 87 blocking and 0 of 87 ever grounded. Every one is a table row
        # (`0,1,2023,2023,2023`, `138236,1277,21`, `2380,2380,14`), and 3 of the
        # 26 runs are MODEL-written answers that pasted a profile, not harness
        # reports — the defect is not about who wrote the text.
        #
        # This is the rule `_NUM_RE`'s own comment already states for `-006,`
        # and `07` — "a number that was never a number" — written once, where
        # the module decides what a number is, instead of as a fifth lookbehind.
        # A figure that IS readable in any locale this file supports (European
        # `0,2957`, LaTeX `1{,}200`, superscript exponents, `1.234,56`) still
        # normalises and is still extracted, still judged, still blocks.
        if _normalize_number(token) is None:
            continue
        claims.append(Claim(ClaimKind.NUMERIC, token, (start, end), f"figure {token}", text))

    # ABSENCE FIRST, because it owns the spans it covers. An identifier inside
    # "does not contain `x`" is not a claim that `x` exists — judging it as one
    # refutes the sentence by restating it, which is how a TRUE refusal used to
    # be reported CONTRADICTED and a false one certified.
    absence_spans: list[tuple[int, int]] = []
    for m in _ABSENCE_TRIGGER_RE.finditer(text):
        span = _absence_clause(text, m.start())
        clause = text[span[0]:span[1]]
        candidates = _absence_candidates(clause, m.end() - span[0])
        if not candidates:
            continue
        absence_spans.append(span)
        # The detail runs from the START OF THE SENTENCE, not of the clause: the
        # judge needs the FILE the claim is about, and English puts it before
        # the verb — "<file> does not contain <field>". A bare field name has
        # lost the only thing that says which profile settles it.
        stop = text.rfind(". ", 0, span[0])
        detail = text[(stop + 2) if stop >= 0 else 0:span[1]]
        for name, offset in candidates:
            at = span[0] + offset
            claims.append(Claim(
                ClaimKind.ABSENCE, name, (at, at + len(name)), detail, text,
            ))

    for m in _IDENT_RE.finditer(text):
        if any(a <= m.start(2) < b for a, b in absence_spans):
            continue
        claims.append(Claim(ClaimKind.ENTITY, m.group(2), m.span(2), f"identifier {m.group(2)!r}", text))

    for regex, kind in (
        (_CAUSAL_RE, ClaimKind.CAUSAL),
        (_SUPERLATIVE_RE, ClaimKind.SUPERLATIVE),
        (_TEMPORAL_ANCHORED_RE, ClaimKind.TEMPORAL),
    ):
        for m in regex.finditer(text):
            if kind is ClaimKind.SUPERLATIVE and "_" in m.group():
                continue
            if kind is ClaimKind.SUPERLATIVE and m.group().lower() in _NOT_SUPERLATIVE:
                continue
            if kind is ClaimKind.SUPERLATIVE and _METHOD_PHRASE_RE.match(text, m.start()):
                continue
            if kind is ClaimKind.CAUSAL and not _is_causal_assertion(text, m):
                continue
            claims.append(Claim(kind, m.group(), m.span(), f"{kind.value} language: {m.group()!r}", text))

    forms = column_surface_forms(ledger.known_columns_original()) if ledger is not None else []
    sentences = [(m.start(), m.group()) for m in _SENTENCE_RE.finditer(text)]

    def sentence_at(pos: int) -> tuple[int, str]:
        for start, body in sentences:
            if start <= pos < start + len(body):
                return start, body
        return 0, text

    rate_spans = [m.span() for m in _RATE_EXPRESSION_RE.finditer(text)]
    rate_spans += [m.span() for m in _QUANTIFIER_DISCOURSE_RE.finditer(text)]
    for m in _UNIVERSAL_RE.finditer(text):
        if any(a <= m.start() < b for a, b in rate_spans):
            continue  # "for every additional ticket" — a rate, not a quantifier
        _, sentence = sentence_at(m.start())
        if not _is_about_the_data(sentence, forms, ledger):
            continue
        claims.append(Claim(
            ClaimKind.UNIVERSAL, m.group(), m.span(),
            f"universal language: {m.group()!r}", text,
        ))

    # A bare change verb ("increase", "fell") is a TEMPORAL claim only in a
    # sentence that refers to time. Column mentions are masked out first, so
    # `tenure_months` does not supply the word "months" as a time anchor.
    verb_spans: list[tuple[int, int]] = []
    for m in _TEMPORAL_VERB_RE.finditer(text):
        _, sentence = sentence_at(m.start())
        if not _TIME_ANCHOR_RE.search(_mask_columns(sentence, forms)):
            continue
        # A CHANGE VERB IN RATE PROSE IS AN EFFECT DIRECTION, NOT A TREND.
        #
        # "Each extra year is associated with a 0.043-point INCREASE" is how a
        # regression coefficient is written in English: it quantifies over
        # INCREMENTS of a covariate. The covariate is often measured in time
        # units -- age in years, tenure in months -- so it supplies a time
        # anchor while making no claim about change over time at all.
        #
        # MEASURED, BLADE `panda_nuts`: exactly that sentence produced an
        # UNGROUNDED temporal claim, and the run was filed UNCERTIFIED. The same
        # prose already has an exemption for universal quantifiers
        # (`_RATE_EXPRESSION_RE`, whose comment records "for every additional
        # support ticket, the odds rise 11.1%" being flagged) -- the constant is
        # reused rather than a second one written, because this is one shape.
        if _RATE_EXPRESSION_RE.search(_mask_columns(sentence, forms)):
            continue
        verb_spans.append(m.span())
        claims.append(Claim(
            ClaimKind.TEMPORAL, m.group(), m.span(),
            f"temporal language: {m.group()!r}", text,
        ))

    # STRUCTURAL temporal claim: a sentence that puts one of the user's own
    # columns in a TIME FRAME asserts something about change over time,
    # whatever verb it chose. `crept up`, `ticked higher`, `spiked`, `eroded`,
    # `tapered off`, `held steady` are all absent from `_TEMPORAL_VERB_RE`, and
    # each is one word away from the next writer's replacement — the verb list
    # is the wrong place to look. The time frame is not.
    if forms:
        # A FIGURE THIS RUN RECORDED IS NOT A PERIOD ANYBODY MENTIONED.
        #
        # `_TIME_ANCHOR_RE` already carries this rule, in its own comment, for
        # this exact reason: "A YEAR, not any four digits. `\d{4}` matched the
        # `2957` inside a measured r of 0.2957 and the `1196` of an honest
        # sample size, so the sentence that states the run's own headline
        # result became a trend claim about a period nobody mentioned." The
        # rule is about the LEDGER. It was implemented as a SHAPE guard, which
        # stops 2957 and 1196 and cannot stop 2023, because 2023 is shaped like
        # a year whatever it is a measurement of.
        #
        # MEASURED, `dab-batch-1681`, ONE SPAN. Characters 1016-1020 of the
        # answer carry BOTH verdicts at once:
        #     numeric  '2023'  GROUNDED    "matches a recorded observation"
        #     temporal '2023'  UNGROUNDED  "the evidence covers no time point(s)"
        # The same four characters are a figure this run measured and a trend
        # it never measured, and the blocking half decides the page. The
        # sentence they sit in is one row of the run's own recorded profile,
        # `year,numeric,2023|2023|2023|2023|2023,[],0,1,2023,2023,2023`, and
        # `_SENTENCE_RE` splits on newlines so a table row IS a sentence. 18 of
        # 45 partial-report run-units in the corpus are condemned on this and
        # nothing else.
        #
        # THE POOL IS THE NUMERIC JUDGE'S OWN, not a second copy: the guard
        # fires exactly where `_judge_numeric` would call the same token
        # GROUNDED, so the two halves of the contradiction can never disagree
        # about which token is a measurement.
        #
        # IT SCOPES ITSELF. `_normalize_number` reads none of the other arms of
        # `_TIME_NOUN_RE` — `quarters`, `march`, `q3`, `over time` — so they can
        # never be skipped, and the next anchor in the same sentence is still
        # taken. What is given up is a trend claim carrying NO change verb
        # whose only time frame is a year the run itself recorded as a number.
        # The change-verb path is untouched, and a year the run did NOT record
        # still creates a claim and still blocks.
        recorded = ledger.numbers() if ledger is not None else []
        for sentence_start, sentence in sentences:
            masked = _mask_columns(sentence, forms)
            if _RATE_EXPRESSION_RE.search(masked):
                continue  # "per additional month" is a gradient, not a trend
            anchor = next((m for m in _TIME_NOUN_RE.finditer(masked)
                           if not _is_grounded_number(m.group(), recorded)), None)
            if not anchor:
                continue
            span = (sentence_start + anchor.start(), sentence_start + anchor.end())
            if any(a <= span[0] < b for a, b in verb_spans):
                continue
            if any(c.kind is ClaimKind.TEMPORAL and
                   sentence_start <= c.span[0] < sentence_start + len(sentence)
                   for c in claims):
                continue
            if not columns_mentioned(sentence, forms):
                continue  # a time frame around nothing in the data
            claims.append(Claim(
                ClaimKind.TEMPORAL, text[span[0]:span[1]], span,
                f"temporal frame: {anchor.group()!r}", text,
            ))

    claims.extend(_relational_claims(text, ledger))
    claims.extend(_unchecked_assertions(text, claims, ledger, sentences))
    return sorted(claims, key=lambda c: c.span[0])


#: A TIME FRAME, for the structural temporal net only. Stricter than
#: `_TIME_ANCHOR_RE`, which is right for confirming a change VERB and wrong for
#: creating a claim on its own: its `baseline`, `after` and `before` arms are
#: ordinary statistical English ("higher baseline rates", "after controlling
#: for tenure") and firing on them blocked a correct Simpson's-paradox
#: paragraph. A frame needs a temporal NOUN.
_TIME_NOUN_RE = re.compile(
    r"\b(?:years?|months?|quarters?|weeks?|days?|decades?|periods?|"
    r"january|february|march|april|june|july|august|september|october|"
    r"november|december|q[1-4]|h[12]|fy\d{2,4}|"
    r"(?<![\d.])(?:19|20)\d{2}(?![\d])|over\s+time|time\s+series|"
    r"longitudinal|trends?|"
    # `monthly`, `quarterly`, `yearly`, `daily` and `annually` are NOT here.
    #
    # MEASURED, alpha 09B: one blocking verdict, 'monthly', on
    # "the largest total lost MONTHLY RECURRING REVENUE" — where the word is
    # part of a money unit and asserts nothing about change over time. The
    # run was filed uncertified for naming MRR.
    #
    # This detector's own comment says a frame needs a temporal NOUN, and
    # these are adjectives: they modify the noun beside them, and beside a
    # money noun they name a unit. They REMAIN in `_TIME_ANCHOR_RE`, so a
    # real trend claim is still caught by the change-verb path — "churn rose
    # monthly" fires on `rose`, anchored by `monthly`. What is given up is a
    # trend claim carrying no change verb AND no other time noun, which is a
    # narrower loss than refusing every sentence that says MRR.
    r"historically|previously)\b",
    re.I,
)

#: Sentences that ASK or OFFER rather than assert. A speech act, not a claim
#: about the data — and the only exemption the assertion net needs, because
#: everything else that names a column and says nothing checkable IS an
#: unchecked claim about the user's data.
_NOT_AN_ASSERTION_RE = re.compile(
    r"\?\s*$"
    r"|\b(?:i\s+can|i\s+could|i'?ll|i\s+will|let\s+me|let'?s|shall\s+i|"
    r"would\s+you|do\s+you\s+want|if\s+you\s+(?:want|like|prefer)|"
    r"next\s+step|shall\s+we)\b",
    re.I,
)


#: "There are three plan tiers: starter, growth and enterprise." asserts that
#: things EXIST, which is what the entity check already judges, so the
#: assertion net has nothing to add and would only refuse certification on a
#: correct sentence. Anchored: it is about how the sentence OPENS.
_EXISTENTIAL_RE = re.compile(r"(?:there\s+(?:are|is|were|was)|these\s+are|it\s+is)\b", re.I)


def _unchecked_assertions(
    text: str,
    claims: list[Claim],
    ledger: Optional["EvidenceLedger"],
    sentences: list[tuple[int, str]],
) -> list[Claim]:
    """Sentences about the data that no other check saw at all.

    This is the coverage hole, made into a verdict. A declarative sentence
    naming one of the user's columns or one of its recorded values, from which
    the extractor drew NO claim of any kind, is prose the gate has not read —
    and text containing one is not text whose claims all traced to evidence.
    It is UNVERIFIABLE, never blocking: the honest report is "I could not check
    this", which is a different answer from "this is wrong" and from "there is
    nothing there".
    """
    if ledger is None:
        return []
    forms = column_surface_forms(ledger.known_columns_original())
    if not forms:
        return []
    values = {v for vs in ledger.known_values().values() for v in vs if len(v) >= 4}
    out: list[Claim] = []
    for start, sentence in sentences:
        stripped = sentence.strip()
        if not stripped or _NOT_AN_ASSERTION_RE.search(stripped):
            continue
        if _EXISTENTIAL_RE.match(stripped):
            continue
        if any(start <= c.span[0] < start + len(sentence) for c in claims):
            continue
        named = sorted(columns_mentioned(sentence, forms))
        if not named:
            lowered = sentence.lower()
            named = sorted(v for v in values if re.search(r"\b" + re.escape(v) + r"\b", lowered))
        if not named:
            continue
        out.append(Claim(
            ClaimKind.ASSERTION, sentence.strip(),
            (start, start + len(sentence.rstrip())),
            "unchecked assertion about " + ", ".join(named), text,
        ))
    return out


def _mask_columns(sentence: str, forms: list[tuple[str, str]]) -> str:
    """Blank out every column mention, so words inside a column NAME cannot be
    read as ordinary prose."""
    if not forms:
        return sentence
    out = sentence
    for span in columns_mentioned(sentence, forms).values():
        out = out[: span[0]] + " " * (span[1] - span[0]) + out[span[1]:]
    return out


def _is_about_the_data(sentence: str, forms: list[tuple[str, str]], ledger: Optional["EvidenceLedger"]) -> bool:
    """Does this sentence assert something about the run's own data?

    A universal quantifier in a sentence that names no column, no recorded
    value and no population is doing discourse work — an instruction, a
    definition, a methodological remark — and has no population to be checked
    against.
    """
    if _POPULATION_NOUNS_RE.search(sentence):
        return True
    if forms and columns_mentioned(sentence, forms):
        return True
    if ledger is None:
        return False
    lowered = sentence.lower()
    for values in ledger.known_values().values():
        if any(v and len(v) >= 4 and v in lowered for v in values):
            return True
    return False


def _relational_claims(text: str, ledger: Optional["EvidenceLedger"]) -> list[Claim]:
    """One claim per sentence that asserts something about >= 2 dataset columns.

    This is the structural answer to "the gate sees 13% of the text". Research
    prose carries its checkable content in the RELATIONSHIPS it asserts between
    the user's own columns, and those sentences contain no figure and no trigger
    word. Naming two columns in one sentence is the structure; no keyword list
    is involved, and the columns come from the profile, never from a literal.
    """
    if ledger is None:
        return []
    forms = column_surface_forms(ledger.known_columns_original())
    if len(forms) < 2:
        return []
    out: list[Claim] = []
    for sentence_match in _SENTENCE_RE.finditer(text):
        sentence = sentence_match.group()
        if not sentence.strip():
            continue
        mentions = columns_mentioned(sentence, forms)
        if len(mentions) < 2:
            continue
        if _DESCRIPTIVE_RE.search(sentence):
            continue  # names the columns, asserts nothing joint about them
        # A ranked aggregate sentence ("X has the highest mean Y") names the
        # grouping column and the measured column, but the check it needs is a
        # ranking check, not a correlational relationship check. Without this,
        # the superlative verdict can ground the ranking while this relational
        # pass still marks the same sentence unverifiable for not being an
        # association. Let the superlative/ranking judge own that shape.
        if _SUPERLATIVE_RE.search(sentence):
            continue
        offset = sentence_match.start()
        first = min(span[0] for span in mentions.values()) + offset
        last = max(span[1] for span in mentions.values()) + offset
        named = sorted(mentions)
        out.append(Claim(
            ClaimKind.RELATIONAL,
            text[first:last],
            (first, last),
            "joint claim over " + ", ".join(named),
            text,
        ))
    return out


# ======================================================================
# THE GATE
# ======================================================================
def _printed_by_the_harness(name: str, ledger: "EvidenceLedger") -> bool:
    """Did the harness itself write this word in evidence it produced?

    MEASURED, alpha 13B. `multivariate.analyse` sets ``out["verdict"] =
    "confounded"``; the report quoted it -- "Statistical testing yields a
    verdict of 'confounded'" -- and the gate blocked the run with "no column
    named 'confounded' exists in the attached dataset". The model had invented
    nothing. It repeated the engine.

    DERIVED, not enumerated, and deliberately so: the alternative is a list of
    statistics words beside the engines that emit them, which drifts silently
    the day an engine emits a verdict nobody typed into the list. This is the
    same rule `_judge_numeric` has always used for figures.

    `grounding_text()` is the right slice: it is what the HARNESS produced and
    it excludes the model's own sandbox stdout, so a script cannot print a
    column name into existence and then cite it.
    """
    return _printed_in(name, ledger.grounding_text())


def _printed_in(name: str, text: str) -> bool:
    """The same question asked of ONE piece of text.

    Split out for the claim-to-evidence edge: `_printed_by_the_harness` asks
    whether ANY grounding evidence carries the word, and `supporting_ref` has
    to ask WHICH. A second regex for the second question is how a citation
    starts pointing somewhere the verdict does not.

    The first draft of the binding asked `SANDBOX_STDOUT`, which is exactly
    backwards -- `grounding_text()` EXCLUDES stdout, because the model wrote
    the script -- so the citation pointed at the one place this predicate
    refuses to look, and the 6 verdicts of this kind in the suite came back
    unbound instead of wrong. Caught by the coverage tally, not by a test,
    which is why the tally is in the ledger.
    """
    if len(name) < 3:
        # Too short to be evidence of anything; `n` and `r` are already carried
        # by `_STATISTICAL_VOCABULARY`, and a two-letter token matches far too
        # much prose to mean the harness "said" it.
        return False
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])",
                     text, re.I) is not None


def text_carries(text: str, value: str) -> bool:
    """Does THIS ONE piece of text carry `value`? The declared-binding predicate.

    A cite says *this figure, from this observation, answers this slot*. Two
    of those three are checkable here and the third is not checkable by
    anything today; this answers the middle one, and it answers it with the
    JUDGE'S OWN TESTS rather than a third copy of "does the text say it".

    Numeric first, through `_is_grounded_number` over the numbers in this
    item's content: that is the same predicate, at the same written precision,
    that `check()` applies to an extracted figure -- so a declared binding and
    an extracted claim cannot disagree about whether an observation carries
    8666.42. Non-numeric falls to `_printed_in`, which is the predicate
    `supporting_ref` already uses to decide WHICH observation carries a word.

    SCOPED TO ONE TEXT, and that is the whole difference from the gate. The
    gate asks whether ANY grounding evidence carries the figure; a cite names
    ONE observation, so this asks that one. A figure the run measured at step 3
    does not make a cite to step 8 true, and the failure this exists to catch
    is exactly a figure attached to the wrong thing.

    It takes TEXT and not an `Evidence`, because the caller asks it twice about
    two different things -- does the cited observation carry this value, and
    does the ANSWER. A second function for the second question is how a
    citation starts meaning something slightly different from the prose it is
    attached to.

    It does not filter on `can_ground` either, because it cannot see the
    kind. A cite pointing at a non-grounding observation is a real finding and
    the caller reports it as its own note; answering False here would render
    "you cited something that grounds nothing" as "that observation does not
    contain your number", which are different facts with different fixes.

    AND IT SEES WHAT `_IDENT_RE` CANNOT. That pattern caps an identifier at 48
    characters, so a 64-char sha256 in an answer is not extracted, the gate
    reports `claims_checked=0, safe=True`, and an attestation passes BY BEING
    INVISIBLE -- worse than a refusal, because it looks like a pass. A
    declared `value` is never extracted from prose: it arrives as its own
    field and is checked at whatever length it is. `_printed_in` has no upper
    bound.
    """
    token = str(value or "").strip()
    if not token:
        return False
    if _normalize_number(token) is not None:
        return _is_grounded_number(token, _numbers_in(text))
    return _printed_in(token, text)


class AntiHallucinationEngine:
    """Checks claims against recorded evidence. Never asks a model to self-assess."""

    @classmethod
    def check(
        cls,
        text: str,
        ledger: EvidenceLedger,
        *,
        allow_causal: bool = False,
    ) -> GateResult:
        """Verify every extracted claim in `text` against `ledger`.

        `allow_causal` exists only for callers that genuinely hold interventional
        evidence; it still requires the ledger to prove it. VERIFIED 2026-09-17:
        NO caller in this repository passes it. Executed, on a ledger holding
        every grounding kind: `allow_causal=False` gives the causal claim
        UNGROUNDED (blocking, certifiable False); `allow_causal=True` gives it
        UNVERIFIABLE, which does not block and is not `unresolved`, so a text
        asserting causation CERTIFIES on the strength of one grounded figure
        beside it. The parameter is a live hole with no user; it is recorded
        rather than removed because removing it is SCULPTOR's call, not a
        correctness fix.
        """
        verdicts = [
            cls._judge(claim, ledger, allow_causal=allow_causal)
            for claim in extract_claims(text, ledger)
        ]
        # PROVENANCE IS STAMPED ONCE, HERE, AFTER EVERY JUDGE HAS RUN. Nine
        # judges construct verdicts and a tenth will; a field each of them
        # sets is a field that disagrees with itself by the third one, which
        # is the defect shape this file names in `_is_interventional` and in
        # `_number_candidates`. This is the only place that holds both the
        # ledger and every verdict.
        #
        # A run that read NO source pays nothing: `reports_anything` is a
        # scan of the items, the reported pool is empty, and the measured pool
        # is `numbers()` itself -- the same cached list the judge used, not a
        # recomputation of it, and identical to it because the two pools
        # partition the groundable items. That is every run in the stored
        # corpus (255 runs, zero external-source steps).
        reported_pool = ledger.numbers_from(REPORTED_KINDS) if ledger.reports_anything() else []
        measured_pool = (ledger.numbers_from(GROUNDING_KINDS - REPORTED_KINDS)
                         if reported_pool else ledger.numbers())
        stamped = []
        for v in verdicts:
            provenance = _provenance_of(v, ledger, reported_pool, measured_pool)
            stamped.append(replace(v, provenance=provenance) if provenance else v)
        verdicts = stamped
        return GateResult(
            safe=not any(v.blocks for v in verdicts),
            verdicts=verdicts,
            original=text or "",
        )

    # -- per-kind judgement -------------------------------------------
    @classmethod
    def _judge(cls, claim: Claim, ledger: EvidenceLedger, *, allow_causal: bool) -> ClaimVerdict:
        handler = {
            ClaimKind.NUMERIC: cls._judge_numeric,
            ClaimKind.ENTITY: cls._judge_entity,
            ClaimKind.ABSENCE: cls._judge_absence,
            ClaimKind.CAUSAL: cls._judge_causal,
            ClaimKind.SUPERLATIVE: cls._judge_superlative,
            ClaimKind.UNIVERSAL: cls._judge_universal,
            ClaimKind.TEMPORAL: cls._judge_temporal,
            ClaimKind.RELATIONAL: cls._judge_relational,
            ClaimKind.ASSERTION: cls._judge_assertion,
        }[claim.kind]
        if claim.kind is ClaimKind.CAUSAL:
            return handler(claim, ledger, allow_causal)  # type: ignore[call-arg]
        return handler(claim, ledger)  # type: ignore[call-arg]

    @staticmethod
    def _judge_numeric(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        # WHICH recorded observation is this figure reporting, and does the
        # record carry digits the figure dropped? Asked only where it can be
        # answered honestly — `_fuller_record` declines whenever more than one
        # observation is near enough for "the" to mean anything.
        record = _fuller_record(claim.text, ledger.numbers())
        if _is_grounded_number(claim.text, ledger.numbers()):
            # THE EDGE. The judge has just established that SOME recorded
            # observation carries this figure; asking which one, with the same
            # predicate, is the difference between "traced" as a count and
            # "traced" as a citation. See `EvidenceLedger.ref_of`.
            ref = ledger.ref_of(
                lambda e: e.can_ground and _is_grounded_number(claim.text, _numbers_in(e.content)),
                rank=_numeric_rank(claim, claim.text))
            if ref is None:
                # THE LAST CLAUSE OF THE RULE, AND THE ONLY PART OF IT THAT
                # CHANGES A VERDICT. "Matches a recorded observation" is a
                # sentence about ONE observation. If the resolver cannot name
                # one, the sentence is not true, and a GROUNDED verdict that
                # cannot say WHERE is the citation defect wearing the old
                # clothes — a reader who follows it finds nothing at all.
                #
                # UNVERIFIABLE + `unresolved`, deliberately, not UNGROUNDED.
                # The run has not been caught fabricating; it has been caught
                # unable to say where a figure came from, and those are
                # different things to tell someone. So it does NOT block —
                # `blocks` is unchanged and an answer carrying 248 traced
                # figures loses none of them — and it DOES deny certification,
                # which is precisely "all checkable claims traced to recorded
                # evidence" ceasing to be claimable about a figure nothing
                # traces.
                #
                # UNREACHABLE ON TODAY'S LEDGER, and that is stated rather than
                # hidden: `numbers()` is `_numbers_in` over the concatenated
                # content of exactly the items this predicate walks, so a pool
                # match implies an item match. It is a guard on the INVARIANT,
                # not a fix for a live case — and the invariant is one this
                # file has already seen broken in the other direction, by
                # `learn_columns`, which teaches the ledger names that live in
                # no item. The first pool that outgrows its items refuses here
                # instead of citing at random.
                return ClaimVerdict(
                    claim, Verdict.UNVERIFIABLE,
                    f"{claim.text} is carried by this run's recorded figures taken together "
                    "but by no single recorded observation, so there is nothing to cite for "
                    "it and nothing a reader could check",
                    unresolved=True,
                )
            if record is not None:
                # ROUNDING IS CORRECT WRITING and stays GROUNDED: "about 23%"
                # for a measured 23.4137 is a fine thing to say, and refusing it
                # would force every answer to carry fifteen digits. What the
                # verdict adds is the precision the run PAID to establish and
                # the answer dropped, which a reader holding only the answer
                # cannot get back. It travels BESIDE the text, in the verdict —
                # see `annotated`, where splicing harness words into a correct
                # answer is what this module already decided never to do again.
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    f"matches a recorded observation, recorded as {record!r} — the answer "
                    "states it to fewer digits",
                    supporting_ref=ref,
                )
            return ClaimVerdict(claim, Verdict.GROUNDED, "matches a recorded observation",
                                supporting_ref=ref)
        # THE SENTENCE MAY CARRY THE SIGN THAT THE FIGURE DOES NOT.
        #
        # "Adults show 0.180-point LOWER efficiency" is how a coefficient of
        # -0.179586 is reported in English. The magnitude is written bare and the
        # direction is a word, so the figure 0.180 does not match the measured
        # -0.179586 and a correct sentence was UNGROUNDED. Measured on BLADE
        # `panda_nuts`; forcing the model to write "-0.180 lower" instead would
        # be doubly negative and worse English.
        #
        # KEYED ON THE CLAIM'S OWN SENTENCE, never the whole answer: an answer
        # that says "lower" anywhere would otherwise let every positive figure in
        # it ground against a negative measurement, which is a sign check that
        # has stopped checking signs.
        #
        # DIRECTIONAL, so it cannot forgive a contradiction. Only the NEGATIVE of
        # the claim is tried, and only when the sentence says the effect went
        # down -- so "0.180 lower" grounds against -0.1796 and says nothing about
        # +0.1796, which would be the sentence claiming the opposite of the
        # measurement.
        if _DOWNWARD_RE.search(_sentence_of(claim)):
            negated = _normalize_number(claim.text)
            if negated is not None and not negated.startswith("-"):
                if _is_grounded_number("-" + negated, ledger.numbers()):
                    return ClaimVerdict(
                        claim, Verdict.GROUNDED,
                        "matches a recorded observation of the opposite sign, and "
                        "the sentence states the direction in words",
                        supporting_ref=ledger.ref_of(
                            lambda e: e.can_ground
                            and _is_grounded_number("-" + negated, _numbers_in(e.content)),
                            # THE TOKEN THE PREDICATE MATCHED, not the one the
                            # answer wrote. The sentence carries the sign, so
                            # the evidence records the negative; ranking on the
                            # bare magnitude would score every observation at
                            # `_UNRANKED` and quietly fall back to position.
                            rank=_numeric_rank(claim, "-" + negated)),
                    )
        # MEASURED numbers only. Deriving from the whole grounding text let a
        # fabricated figure be assembled out of raw CSV cell values; see
        # `measured_numbers`.
        derivation = _is_derived_number(claim.text, ledger.measured_numbers())
        if not derivation:
            # THE MARGIN BETWEEN TWO GROUPS OF ONE RECORDED AGGREGATE, which is
            # the deliverable "which group leads, and by how much" asks for and
            # the one figure this gate could not certify. Each ranking's cells
            # are their own pool and only a SUBTRACTION is searched; both halves
            # are measured, in `EvidenceLedger.margin_pools`.
            for cells in ledger.margin_pools():
                derivation = _is_derived_number(claim.text, cells,
                                                difference_only=True)
                if derivation:
                    break
        if derivation:
            # A derivation whose two operands come from ONE observation names
            # it. One spanning two observations names neither and stays
            # unbound -- `supporting_ref` is one address, and half a derivation
            # is a citation that does not reproduce. Counted in §6.
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                f"derived from recorded observations ({derivation})",
                # THE RANKING ITEM ANSWERS FOR ITS OWN CELLS, or a margin
                # derived from one aggregate names no observation at all: its
                # operands are in `margin_pools` and in no single item's
                # `_measured_scalars`, and an uncited derivation is the half of
                # this verdict a reader cannot reproduce.
                supporting_ref=ledger.ref_of(
                    lambda e: bool(_is_derived_number(claim.text, _measured_scalars(e)))
                    or bool(_is_derived_number(claim.text,
                                               ledger.margin_operands(e),
                                               difference_only=True))),
            )
        if record is not None:
            # ALREADY BLOCKING, and BELOW the derivation check so it cannot take
            # a verdict away from it. A figure whose digits disagree with the
            # measurement fails `_is_grounded_number` at the precision it was
            # written to, so it was UNGROUNDED before this branch existed — but
            # a correctly DERIVED figure also fails that check and is grounded by
            # the two lines above, and a near-miss window of 1e-6 relative is
            # wider than the half-unit an integer carries: net revenue 1234568
            # (= 2000000 - 765432) sits 1.0 from an unrelated recorded id
            # 1234567, so judging precision first would refuse a correct answer
            # and tell it to write the id instead.
            #
            # What survives to here was measured and then mis-transcribed. It
            # used to be told its figure "appears in no recorded observation",
            # which is false and unactionable — the run measured it, and the
            # edit is to write the digits it holds, not to go and measure again.
            return ClaimVerdict(
                claim, Verdict.UNGROUNDED,
                f"{claim.text} states digits this run never measured: the value recorded is "
                f"{record!r}, and the two part company before the last digit written here. "
                "Cite it as recorded, or write only the digits that survive rounding.",
            )
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text} appears in no recorded observation for this run, and is not a "
            "difference, ratio or percentage of two of them",
        )

    @staticmethod
    def _judge_absence(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        """"The data does not carry X" — checked against the run's own profile.

        THREE OUTCOMES, AND NONE OF THEM IS GROUNDED. A profile records what IS
        there. It can REFUTE an absence and it can never ESTABLISH one, because
        the name is the writer's own choice: any string nobody has is missing
        from every profile, so a GROUNDED verdict here would be vacuously
        satisfiable and would let an answer manufacture certification for any
        refusal it cared to write. That is the exact defect being fixed —
        "cannot be answered" was the one claim this engine accepted with no
        evidence behind it, and it was the claim that ends the conversation.

          * the profile HAS it        -> CONTRADICTED, blocking. The run is
            holding the refutation of its own answer.
          * the claim names a file no profile was taken of, or the run
            profiled nothing at all -> UNVERIFIABLE and UNRESOLVED. An absence
            nobody looked for may not certify; "not in the file I read" is not
            a fact about the file I did not read.
          * profiled, and the name is genuinely not among the columns ->
            UNVERIFIABLE, not blocking, not unresolved. THE HONEST REFUSAL, and
            it pays nothing: it does not block, and the grounded sentences
            beside it still certify the text.

        WHAT IT DELIBERATELY DOES NOT DO. It does not consult observed LEVELS —
        a value of a column is not a column, and refuting "there is no <level>
        column" with the level would be a false positive on a true sentence. It
        does not accept a sub-token alias (`tier` for `plan_tier`) as the same
        name, because blocking is the expensive direction. And it says nothing
        about whether a missing name could have been DERIVED from the names
        that are present; that is semantics, and no comparison of names to
        names can reach it.
        """
        name = claim.text.strip().lower()
        by_file = ledger.columns_by_file()
        for source, columns in by_file.items():
            if name in {str(c).strip().lower() for c in columns}:
                return ClaimVerdict(
                    claim, Verdict.CONTRADICTED,
                    f"this answer reports that {claim.text!r} is not in the data, and this "
                    f"run's own recorded profile of {source} lists it",
                )
            for form, column in column_surface_forms(columns):
                if name == form.lower() and not _is_derived_alias(form, column):
                    return ClaimVerdict(
                        claim, Verdict.CONTRADICTED,
                        f"this answer reports that {claim.text!r} is not in the data, and this "
                        f"run's own recorded profile of {source} lists it as {column!r}",
                    )
        profiled = ledger.profiled_files()
        if not profiled:
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                f"nothing establishes that {claim.text!r} is absent: this run recorded no "
                "dataset profile, so it never looked",
                unresolved=True,
            )
        # The LAST filename in the sentence: the clause sits at its end, so the
        # nearest name before it is the one the claim is about.
        mentioned = list(_FILENAME_RE.finditer(claim.detail or ""))
        named = mentioned[-1] if mentioned else None
        if named:
            target = named.group().replace("\\", "/").rsplit("/", 1)[-1].lower()
            if target not in profiled:
                return ClaimVerdict(
                    claim, Verdict.UNVERIFIABLE,
                    f"this answer reports that {named.group()} does not carry {claim.text!r}, "
                    f"and this run recorded no profile of {named.group()} — the absence is "
                    "asserted about a file that was never read into a profile",
                    unresolved=True,
                )
        seen = sorted({str(c) for cols in by_file.values() for c in cols})
        # THE DECIDED CASE, REPORTED AS DECIDED. Every branch above has been
        # ruled out: something was profiled, and any file the sentence named is
        # one of the files profiled. A profile ENUMERATES its file's columns —
        # that is what `columnCount` counts — so over the evidence this run
        # holds, the question "is this name there" is answered, and answering
        # it is the whole job. What the old UNVERIFIABLE said instead was "it
        # only fails to find one", on a run that had looked at every column it
        # had. MEASURED: 57 of 57 corpus runs carrying an absence claim had
        # EVERY absence verdict UNVERIFIABLE, and 13 of them certified nothing
        # while nothing blocked.
        #
        # THE REASON THAT VERDICT WAS REFUSED IS STILL RIGHT, AND IT IS NOW
        # ENFORCED WHERE IT BELONGS. Grounding an absence would let any text
        # mint a badge by naming a column nobody has; `_NON_CERTIFYING_KINDS`
        # refuses that at the certification door, the way F2 refused the
        # withdrawn claim, so this verdict can be honest without being
        # spendable. It still does not block, it still certifies nothing, and
        # `certifiable` cannot move because of it.
        #
        # AND IT CLAIMS ONLY WHAT IT CHECKED. The reason names the files it
        # read, because a run that profiled two of three files has decided the
        # question over two — the third is the UNVERIFIABLE branch above
        # whenever the sentence names it, and is outside this run's evidence
        # whenever it does not.
        return ClaimVerdict(
            claim, Verdict.GROUNDED,
            f"{claim.text!r} is not among the {len(seen)} column(s) of the "
            f"{len(by_file)} profile(s) this run recorded "
            f"({', '.join(seen[:12])}) — nothing this run read carries it",
            supporting_ref=ledger.ref_of(lambda e: bool(e.meta.get("columns"))),
        )

    @staticmethod
    def _judge_entity(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        known = ledger.known_columns()
        if not known:
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                "no dataset profile recorded, so identifiers cannot be checked",
            )
        name = claim.text.strip().lower()

        def declares(column: str) -> Callable[[Evidence], bool]:
            want = column.strip().lower()
            return lambda e: any(
                str(c).strip().lower() == want for c in (e.meta.get("columns") or []))

        if name in known:
            return ClaimVerdict(claim, Verdict.GROUNDED, "column exists in the attached dataset",
                                supporting_ref=ledger.ref_of(declares(name)))
        forms = column_surface_forms(ledger.known_columns_original())
        for form, column in forms:
            if name == form.lower():
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    f"names column '{column}' in prose form",
                    supporting_ref=ledger.ref_of(declares(column)),
                )
        # A LEVEL of a categorical column is a real entity in the data. Blocking
        # 'enterprise' as "no column named 'enterprise' exists" is a false
        # positive on a correct answer, and it was 1 of the 10 the gate produced
        # on its first real run.
        for column, values in ledger.known_values().items():
            if name in values:
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    f"an observed value of column '{column}' in the attached dataset",
                    supporting_ref=ledger.ref_of(lambda e: any(
                        str(k).strip().lower() == column
                        and name in {str(v).strip().lower() for v in (samples or [])}
                        for k, samples in (e.meta.get("values") or {}).items())),
                )
        if name in _harness_vocabulary():
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                "names a harness tool or statistic, not a data column",
            )
        # A word the HARNESS ITSELF printed. See `_printed_by_the_harness` —
        # MEASURED on alpha 13B, where the model quoted this codebase's own
        # `verdict: "confounded"` back at it and the run was refused for it.
        if _printed_by_the_harness(name, ledger):
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                "appears in the harness's own recorded output, so it is not a "
                "column the report invented",
                supporting_ref=ledger.ref_of(
                    lambda e: e.can_ground and _printed_in(name, e.content)),
            )
        # A filename is a real reference to something on disk, not a column claim.
        if "." in name and name.rsplit(".", 1)[-1] in (
            "py", "csv", "tsv", "json", "jsonl", "parquet", "md", "txt"
        ):
            return ClaimVerdict(claim, Verdict.UNVERIFIABLE, "looks like a filename, not a column")
        # A quoted phrase is not necessarily an identifier; only flag it when it
        # looks like one and the dataset genuinely lacks it.
        if re.fullmatch(r"[a-z_][a-z0-9_]*", name):
            return ClaimVerdict(
                claim, Verdict.CONTRADICTED,
                f"no column named {claim.text!r} exists in the attached dataset",
            )
        return ClaimVerdict(claim, Verdict.UNVERIFIABLE, "quoted phrase is not an identifier")

    @staticmethod
    def _judge_causal(claim: Claim, ledger: EvidenceLedger, allow_causal: bool) -> ClaimVerdict:
        """The check this product most needs.

        Labrynn's tests are pearson and ANOVA — both correlational. No p-value,
        however small, licenses "X causes Y". Unless the ledger records
        interventional evidence, causal language is unsupported by construction.
        """
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            # "does not establish that X causes Y" asserts NO causal finding, so
            # there is nothing left to support. Negation is the only qualifier
            # that removes the claim.
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                f"causal wording is {qualifier}, so it asserts no causal finding",
                withdrawn=True,
            )
        if qualifier:
            # A HEDGE is not evidence. "The analysis suggests that raising ticket
            # volume causes churn to rise" was certified GROUNDED because
            # "suggest" is a hedge marker — so a single conventional verb
            # (suggests / may / could / indicates) switched off the check this
            # module calls the one Labrynn most needs. Hedging changes the
            # CONFIDENCE of a causal claim, never its KIND: it stays a causal
            # assertion with no interventional evidence behind it. UNVERIFIABLE
            # surfaces it without defacing correct rival-explanation prose.
            if ledger.has_interventional_evidence():
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    "interventional evidence is recorded for this run",
                    supporting_ref=ledger.ref_of(_is_interventional),
                )
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                f"causal wording is {qualifier}, but a hedge is not evidence: this run recorded "
                "only observational tests, so the causal direction remains unverified",
            )
        if ledger.has_interventional_evidence():
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                "interventional evidence is recorded for this run",
                supporting_ref=ledger.ref_of(_is_interventional),
            )
        if allow_causal:
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                "caller asserted causal licence, but no interventional evidence is recorded",
            )
        if _EXPLANATORY_CONNECTIVE_RE.fullmatch(claim.text.strip()):
            # "because" and "due to" are conjunctions, not causal verbs. In
            # "the crude estimate is confounded BECAUSE starter accounts log
            # fewer tickets" they introduce the mechanism behind a measured
            # artefact — the paragraph the harness exists to reward — and
            # blocking them stamped confidence 0.0 on a correct Simpson's
            # paradox write-up. They stay visible as UNVERIFIABLE; the
            # assertive causal verbs (causes, drives, leads to, produces,
            # triggers, is responsible for) still block.
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                f"{claim.text!r} introduces an explanation rather than asserting a causal verb; "
                "this run recorded only observational tests, so the mechanism it offers is not "
                "established by the evidence",
            )
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"causal language ({claim.text!r}) is not supported by correlational evidence. "
            f"{_causal_rewrite(claim.text)} "
            "Or record an interventional design, which would earn the causal reading.",
        )

    @staticmethod
    def _judge_superlative(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        """A superlative asserts a ranking, so the ledger must contain THIS one.

        The presence check this replaces was a run-wide `any()`: one recorded
        ranking licensed every superlative in the answer, about anything.
        Measured, both halves false with the run entirely honest:

          aggregate by country          -> "Merchant B has the highest fee"
                                           GROUNDED. Two unrelated dimensions.
          aggregate by merchant, C top  -> "Merchant A has the highest fee"
                                           GROUNDED. A is the MINIMUM of the
                                           table that grounded it.

        `_judge_temporal` above already carries the first clause — `time_points`
        licenses the CLASS, never the CLAIM, so a trend sentence must name a
        column the run knows. A ranking is the same shape and the stamp's own
        `columns` field was sitting unread.

        The order check runs only where the stamp knows the order (see
        `_ranking_labels`) and only where the sentence NAMES a candidate: "the
        highest fee is in Germany" names none, and a ranking by merchant is
        still the right evidence for it.
        """
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"superlative is {qualifier}",
                                withdrawn=True)
        if qualifier:
            return _hedged(claim, "superlative", qualifier)
        rankings = [
            e for e in ledger.items
            if e.meta.get("ranking") or e.meta.get("ranked_features")
        ]
        if not rankings:
            return ClaimVerdict(
                claim, Verdict.UNGROUNDED,
                f"{claim.text!r} asserts a ranking, but no ranking over candidates was "
                "recorded; only the tested candidate can be described, not its rank among "
                "untested ones",
            )
        sentence = _sentence_containing(claim.context or "", claim.span[0])
        about: list[tuple[Evidence, list[str]]] = []
        subjects: list[str] = []
        for e in rankings:
            candidates = [
                str(c) for c in
                (e.meta.get("ranked_candidates") or e.meta.get("ranked_features") or [])
            ]
            columns = [str(c) for c in (e.meta.get("columns") or [])]
            subjects.extend(columns or candidates)
            if not candidates and not columns:
                # A producer that recorded a ranking and not what it ranked.
                # Admitted rather than refused: the subject check is a
                # tightening on what this judge could ask before, and turning
                # missing metadata into a refusal would make every future
                # `ranking` producer silently blocking until it opted in.
                about.append((e, []))
                continue
            named = list(columns_mentioned(sentence, column_surface_forms(candidates)))
            if named or columns_mentioned(sentence, column_surface_forms(columns)):
                about.append((e, named))
        if not about:
            return ClaimVerdict(
                claim, Verdict.UNGROUNDED,
                f"{claim.text!r} ranks something this run never ranked; the recorded ordering "
                "covers " + ", ".join(sorted(set(subjects))[:6]) + ", and a ranking over one "
                "set of candidates says nothing about another",
            )
        # The ones that recorded an ORDER are asked first: a ranking too wide
        # to preview records candidates and no order, and taken first it would
        # ground a sentence a narrower ranking in the same run contradicts.
        about.sort(key=lambda pair: not (pair[0].meta.get("ranked_top")
                                         or pair[0].meta.get("ranked_bottom")))
        wants_low = bool(_LOW_SUPERLATIVE_RE.match(claim.text.strip()))
        wants_high = bool(_HIGH_SUPERLATIVE_RE.match(claim.text.strip()))
        contradicted: tuple[list[str], list[str]] | None = None
        for e, named in about:
            top = [str(x) for x in (e.meta.get("ranked_top") or [])]
            bottom = [str(x) for x in (e.meta.get("ranked_bottom") or [])]
            if not named or not (top or bottom):
                return ClaimVerdict(
                    claim, Verdict.GROUNDED, "a ranking over candidates is recorded",
                    supporting_ref=ledger.ref_for(e),
                )
            # An unrecognised superlative ("the foremost merchant") enforces
            # only that the named candidate is AT an end of the order, not
            # which end: guessing the direction off a word the morphology
            # detector caught but this pair of patterns did not would refuse
            # true sentences, and refusing true sentences is the failure this
            # module's own docstring exists to prevent.
            #
            # THAT REASONING IS RIGHT AND ITS CONSEQUENCE WAS UNSTATED. With
            # neither direction known `wanted` is BOTH ends, so naming the
            # group at the WRONG end satisfied it and the claim CERTIFIED --
            # at confidence 1.0, with the disproof sitting in the ledger.
            # MEASURED (`scripts/benchmarks/field07`, phrasing `foremost`,
            # both domains, 2 of 2): a sentence calling a group "the foremost"
            # certified TRUE on a ranking that puts that group at the MINIMUM,
            # reasoned as "the recorded ranking puts it at that end of it".
            # A user reads that as the best one.
            #
            # SO IT IS `withdrawn`, WHICH IS THE THIRD OPTION THIS FIELD
            # EXISTS FOR, not a default to `top`. Defaulting would refuse
            # every true sentence about a minimum, which is the cost the
            # paragraph above correctly defends. `withdrawn` keeps the text
            # SAFE -- nothing is refused, no blocking verdict -- and only
            # declines to let THIS claim be the figure that certifies, which
            # is what its own docstring says it is for: "This one only
            # declines to BE the traced figure." A limitation stated beside
            # three traced figures still certifies on those.
            unknown_direction = not (wants_low or wants_high)
            wanted = (bottom if wants_low else top) if not unknown_direction else top + bottom
            if any(n in wanted for n in named):
                if unknown_direction:
                    return ClaimVerdict(
                        claim, Verdict.GROUNDED,
                        "the recorded ranking puts " + ", ".join(named)
                        + " at an end of it, but this superlative does not say WHICH "
                          "end, so the order cannot tell the sentence from its "
                          "opposite; recorded, and it certifies nothing",
                        supporting_ref=ledger.ref_for(e),
                        withdrawn=True,
                    )
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    "the recorded ranking puts " + ", ".join(named) + " at that end of it",
                    supporting_ref=ledger.ref_for(e),
                )
            contradicted = (named, wanted)
        named, wanted = contradicted or ([], [])
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text!r} names " + ", ".join(named) + ", but the recorded ranking puts "
            + ", ".join(wanted) + " there; a measured order that disagrees with the sentence "
            "is not evidence for it",
        )

    @staticmethod
    def _judge_universal(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"quantifier is {qualifier}",
                                withdrawn=True)
        if qualifier:
            return _hedged(claim, "quantifier", qualifier)
        if ledger.population_is_complete():
            return ClaimVerdict(claim, Verdict.GROUNDED, "evidence covers the full population",
                                supporting_ref=ledger.ref_of(
                                    lambda e: bool(e.meta.get("full_population"))))
        # A QUANTIFIER OVER WHAT THE PROFILE COUNTED IS A RESTATEMENT, NOT AN
        # EXTRAPOLATION -- and `withdrawn` is the verdict that already exists
        # for exactly that. See `_CENSUSED_QUANTIFIER_RE` for the measured case
        # and for why the pattern is anchored at the quantifier.
        #
        # WHY `withdrawn` AND NOT A PLAIN GROUNDED. This arm proves the CLASS
        # (the harness did enumerate every row) and not the SENTENCE: "all
        # values are MISSING" would reach it too, and certifying that off a
        # profile recording `nullCount 0` would be a lie with a citation on it.
        # `withdrawn` is the third option this field exists for -- nothing is
        # refused, no blocking verdict, and this claim declines to be the
        # figure that certifies. The profile is the traced figure; the sentence
        # restating it is not. A run still certifies on the figures beside it,
        # which is the whole point: the table ships.
        # Matched against the WHOLE answer and intersected with the claim's own
        # span, so no sentence offset has to be recovered -- the pattern spans
        # at most a quantifier, a determiner, a numeral and one noun, and the
        # span test is what decides which quantifier it is about.
        censused = next(
            (m for m in _CENSUSED_QUANTIFIER_RE.finditer(claim.context or "")
             if m.start() <= claim.span[0] < m.end()), None)
        if censused is not None:
            ref = ledger.censused_file_ref()
            if ref:
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    f"{censused.group().strip()!r} quantifies over what the dataset profile "
                    "counted, and a profile reads every row of its file -- so this restates "
                    "an enumeration the harness performed rather than extrapolating past it; "
                    "recorded, and it certifies nothing on its own",
                    supporting_ref=ref,
                    withdrawn=True,
                )
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text!r} quantifies over the whole population, but the evidence is a "
            f"sample. {_universal_rewrite(claim.text)}",
        )

    @staticmethod
    def _judge_temporal(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        # This was the only judge that skipped the qualifier check, so
        # "no trend over time can be inferred" — the limitation the system rules
        # explicitly ask the model to state — was flagged as an unsupported
        # temporal claim, while a hedged causal claim passed. Exactly backwards:
        # a gate that refuses correct writing is a gate that gets switched off.
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        # A NOUN TRIGGER IS A SUBJECT, SO ITS PREDICATE FOLLOWS IT. Consulted
        # only where the trigger is an anchored temporal NOUN PHRASE -- the
        # `_TEMPORAL_ANCHORED_RE` forms, `trend`/`trends`/`over time`/
        # `year-over-year` -- and never for a bare change verb, which is itself
        # the assertion. See `_qualified_after`.
        if qualifier is None and _TEMPORAL_ANCHORED_RE.fullmatch(claim.text.strip()):
            qualifier = _qualified_after(claim.context or "", claim.span[1])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"temporal claim is {qualifier}",
                                withdrawn=True)
        if qualifier:
            return _hedged(claim, "temporal claim", qualifier)
        points = ledger.time_points()
        if points >= 2:
            # `time_points` licenses the CLASS, not the CLAIM. It says the run
            # covers several periods; it says nothing about the SUBJECT of this
            # sentence, so "revenue rose steadily across the four quarters" was
            # GROUNDED on a file with no revenue column in it. When the ledger
            # knows the column universe, a trend claim must at least be about
            # something in it.
            # MEASURED columns, not merely known ones. A name the harness only
            # SAW -- carried past a provenance refusal so the entity gate does
            # not deny a column it just read off disk -- must not also license a
            # claim class. See `measured_columns_original`.
            known = ledger.measured_columns_original()
            sentence = _sentence_containing(claim.context or "", claim.span[0])
            if known and not columns_mentioned(sentence, column_surface_forms(known)):
                return ClaimVerdict(
                    claim, Verdict.UNGROUNDED,
                    f"{claim.text!r} describes change over time in something this run never "
                    f"measured; the {points} recorded time points cover "
                    + ", ".join(known[:6]) + ", and a trend claim about anything else has no "
                    "evidence behind it",
                )
            return ClaimVerdict(claim, Verdict.GROUNDED, f"{points} time points recorded",
                                supporting_ref=ledger.ref_of(
                                    lambda e: int(e.meta.get("time_points", 0) or 0) == points))
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text!r} describes change over time, but the evidence covers "
            f"{points or 'no'} time point(s); a single snapshot cannot show a trend",
        )

    @staticmethod
    def _judge_relational(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        """A joint claim needs a test that held those columns together.

        A bivariate Pearson over (tickets, churn) does not support "the sign
        reverses inside each tier": that sentence names three columns and the
        test held two. This verdict is UNVERIFIABLE, never blocking — the point
        is to make research prose VISIBLE to the gate, and blocking a sentence
        for out-reaching a test would be the cry-wolf failure the numeric gate
        already made. Once a multivariate test with controls is recorded, the
        same sentence grounds.
        """
        named = {c.strip().lower() for c in claim.detail.replace("joint claim over ", "").split(",")}
        measured = ledger.measured_column_sets()
        for columns in measured:
            if named <= columns:
                # The test held these columns together — so it licenses a
                # statement of ASSOCIATION between them, and nothing else. The
                # same two columns and the same r also underwrite "churn is
                # governed by ticket volume", "ticket volume is what decides
                # whether a customer stays" and "support tickets shape the
                # churn outcome", none of which a correlation supports.
                #
                # Which verb was used cannot be checked with a list of the
                # forbidden ones — that list is a synonym-selection prompt, and
                # the gate got weaker as the writer got better. It CAN be
                # checked against the small, closed vocabulary of what a
                # correlational test actually licenses, which is ours to
                # enumerate and does not grow when someone reaches for a
                # thesaurus.
                if _ASSOCIATION_RE.search(_sentence_containing(claim.context or "", claim.span[0])):
                    return ClaimVerdict(
                        claim, Verdict.GROUNDED,
                        "a recorded test held these columns together: " + ", ".join(sorted(columns)),
                        supporting_ref=ledger.ref_of(lambda e: named <= {
                            str(c).strip().lower()
                            for c in (e.meta.get("measured_columns") or [])}),
                    )
                # A HEDGE here is the writer declining to assert ("confounders
                # MAY drive both ticket volume and churn" is a rival
                # explanation, which is the writing this module exists to
                # reward). It stays surfaced but does not deny certification.
                # The four CLASS judges are strict about hedges — a hedge never
                # licenses a class — and between them they cover every hedged
                # overclaim in both evaluation sets.
                hedge = _qualified_before(claim.context or "", claim.span[0])
                return ClaimVerdict(
                    claim, Verdict.UNVERIFIABLE,
                    "a recorded test held " + ", ".join(sorted(columns)) + " together, but it "
                    "measured their ASSOCIATION, and this sentence asserts something else about "
                    "them. State the association, or record the design that licenses the stronger "
                    "reading",
                    unresolved=not hedge,
                )
        if not measured:
            return ClaimVerdict(
                claim, Verdict.UNVERIFIABLE,
                "this sentence asserts a joint relationship over "
                + ", ".join(sorted(named))
                + ", and no test in this run measured two or more columns together",
                unresolved=True,
            )
        best = max(measured, key=lambda cols: len(named & cols))
        return ClaimVerdict(
            claim, Verdict.UNVERIFIABLE,
            "this sentence asserts a joint relationship over "
            + ", ".join(sorted(named))
            + ", but the closest recorded test held only "
            + ", ".join(sorted(named & best) or ["none of them"])
            + " together; run it with the remaining column(s) as controls or as a stratifier",
            unresolved=True,
        )

    @staticmethod
    def _judge_assertion(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        """A sentence about the data that no other check could read.

        Never blocking — "I could not check this" is not "this is wrong". It
        denies CERTIFICATION, which is the only honest thing to do with a
        summary that would otherwise read "All N checkable claim(s) traced to
        recorded evidence" over a sentence nothing in this module ever looked
        at.
        """
        return ClaimVerdict(
            claim, Verdict.UNVERIFIABLE,
            "this sentence asserts something about "
            + claim.detail.replace("unchecked assertion about ", "")
            + " that no recorded observation settles: no figure to trace, no identifier to "
            "resolve, and no test that measured what it claims",
            unresolved=True,
        )

    # -- convenience ---------------------------------------------------
    @classmethod
    def ledger_for_run(
        cls,
        *,
        dataset_profile: Optional[dict[str, Any]] = None,
        stdout: Optional[str] = None,
        test_result: Optional[dict[str, Any]] = None,
        ranked_features: Optional[list[Any]] = None,
        vouched: bool = False,
    ) -> EvidenceLedger:
        """Build a ledger from the artefacts a Labrynn run already produces.

        `vouched=True` means the CALLER computed `test_result` itself and stands
        behind every figure in it. Anything else is treated as a result block
        parsed out of model-authored stdout, and only the keys some check
        re-derived (`VERIFIED_KEYS_FIELD`) are admitted.
        """
        ledger = EvidenceLedger()
        if dataset_profile:
            ledger.add_profile(dataset_profile)
        if stdout:
            ledger.add_stdout(stdout)
        if test_result:
            # DENY BY DEFAULT on this entry point. `add_test` vouches for a
            # whole dict when no `verified_keys` are supplied, which is correct
            # for the harness's own computations — it computed them. This
            # method is the PUBLIC door, and what comes through it is a result
            # block parsed out of model-authored stdout; an unstamped one had
            # every figure in it admitted:
            #     unstamped add_test -> safe=True cert=True conf=1.0
            #     measured pool: [1200.0, 0.2957, 0.0031, 1196.0, 31.4, 0.9412]
            # Both current callers happen to stamp first. "Correct by accident
            # of the caller" is the shape every laundering route in this file
            # has had, so vouching is now something a caller SAYS.
            stamped = isinstance(test_result.get(VERIFIED_KEYS_FIELD), (list, tuple, set))
            ledger.add_test(
                test_result,
                verified_keys=None if (stamped or vouched) else [],
            )
        if ranked_features:
            ledger.add(Evidence(
                kind=EvidenceKind.STATISTICAL_TEST,
                content=" ".join(str(f) for f in ranked_features),
                ref_id="signal_ranking",
                meta={"ranking": True, "ranked_features": list(ranked_features)},
            ))
        return ledger
