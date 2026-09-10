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
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Optional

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
    MODEL_GENERATED = "model_generated"    # an LLM said it — NEVER grounding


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
})

#: Evidence classes that support a CAUSAL claim. Deliberately empty of every
#: correlational source. Labrynn runs pearson and ANOVA; neither licenses "X
#: causes Y", and no amount of significance changes that.
CAUSAL_KINDS: frozenset[EvidenceKind] = frozenset()


#: The delimiters a sandbox script prints its structured result between.
_RESULT_BLOCK_RE = re.compile(r"<<<LABRYNN_RESULT>>>(.*?)<<<END>>>", re.DOTALL)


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
               else _CROSS_CHECKABLE_KEYS)
    return json.dumps({
        k: v for k, v in parsed.items()
        if k in allowed or k in _STRUCTURAL_RESULT_KEYS
    })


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
        self._number_cache: Optional[list[float]] = None
        self._text_cache: Optional[str] = None

    def add(self, evidence: Evidence) -> None:
        if evidence.kind is EvidenceKind.RESULT_BLOCK:
            evidence = _narrowed_to_result_block(evidence)
        self._items.append(evidence)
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
        values: dict[str, list[str]] = {}
        for column in profile.get("columns", []):
            name = str(column.get("name") or "")
            samples = [str(v) for v in (column.get("sampleValues") or []) if str(v) != "null"]
            if name and samples:
                values[name] = samples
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

    def grounding_text(self) -> str:
        """Concatenated content of every evidence item that may ground a claim."""
        if self._text_cache is None:
            self._text_cache = "\n".join(e.content for e in self._items if e.can_ground)
        return self._text_cache

    def numbers(self) -> list[float]:
        if self._number_cache is None:
            self._number_cache = _numbers_in(self.grounding_text())
        return self._number_cache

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

        for e in self._items:
            if e.kind in (EvidenceKind.STATISTICAL_TEST, EvidenceKind.MODEL_METRIC):
                for key, value in (e.meta or {}).items():
                    if key in _NON_MEASUREMENT_META or str(key).startswith("_"):
                        continue
                    scalars(value)
            elif e.kind is EvidenceKind.DATASET_PROFILE:
                # The profiler's own counts are measurements; its sample values
                # are the data, and the data is not a finding.
                scalars((e.meta or {}).get("rowCount"))
        return list(dict.fromkeys(out))

    def known_columns(self) -> set[str]:
        cols: set[str] = set()
        for e in self._items:
            for c in e.meta.get("columns", []) or []:
                cols.add(str(c).lower())
        return cols

    def known_columns_original(self) -> list[str]:
        """Column names as the file spells them — needed to build the prose
        surface forms ("plan_tier" -> "plan tier"), which lower-casing loses."""
        out: list[str] = []
        for e in self._items:
            for c in e.meta.get("columns", []) or []:
                if str(c) not in out:
                    out.append(str(c))
        return out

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
        return any(
            e.kind in CAUSAL_KINDS
            or str(e.meta.get("design", "")).lower() in ("interventional", "randomized", "experimental")
            for e in self._items
        )

    def time_points(self) -> int:
        """How many distinct periods the evidence covers. A trend needs >= 2."""
        return max((int(e.meta.get("time_points", 0) or 0) for e in self._items), default=0)

    def population_is_complete(self) -> bool:
        """True if some evidence covers the whole population, licensing 'all'/'none'."""
        return any(bool(e.meta.get("full_population")) for e in self._items)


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
    SUPERLATIVE = "superlative"
    CAUSAL = "causal"
    UNIVERSAL = "universal"
    TEMPORAL = "temporal"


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
        """
        return (
            self.safe
            and any(v.verdict is Verdict.GROUNDED for v in self.verdicts)
            and not any(v.unresolved for v in self.verdicts)
        )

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
            return f"All {len(self.verdicts)} checkable claim(s) traced to recorded evidence."
        parts = []
        if self.blocking:
            parts.append(f"{len(self.blocking)} unsupported claim(s)")
        if self.unverifiable:
            parts.append(f"{len(self.unverifiable)} unverifiable claim(s)")
        return "; ".join(parts) or "no checkable claims found"

    def to_dict(self) -> dict[str, Any]:
        return {
            "safe": self.safe,
            # What a trust badge must read. `safe` alone is true for text with
            # nothing checkable in it.
            "certifiable": self.certifiable,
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
_NUM_RE = re.compile(
    r"[-+]?\d{1,3}(?:\.\d{3})+,\d+"
    r"|[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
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
    r"\bp\s*[<>]=?\s*\d[\d.]*(?:[eE][-+]?\d+)?"
    r"|\b(?:alpha|significance\s+level)\s*[=:]?\s*\d[\d.]*(?:[eE][-+]?\d+)?",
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

#: `-est` words that are not superlatives. Short list, and it only ever costs
#: recall on a word that is not a ranking claim in the first place.
_NOT_SUPERLATIVE = frozenset({
    "test", "tests", "latest", "honest", "modest", "request", "requests",
    "interest", "rest", "best-known", "suggest", "suggests", "almost",
    "invest", "protest", "manifest", "forest", "harvest", "west", "nest",
    "quest", "digest", "contest", "guest",
})

_UNIVERSAL_RE = re.compile(
    r"\b(all|every|each\s+and\s+every|none|no\s+customers?|no\s+records?|"
    r"always|never|without\s+exception|universally)\b",
    re.I,
)

# "For every additional support ticket, the odds rise 11.1%" is how a regression
# coefficient is written in English. It quantifies over INCREMENTS of a
# covariate, not over the population, and there is no population claim in it to
# support. The gate flagged it as an unsupported universal quantifier.
_RATE_EXPRESSION_RE = re.compile(
    r"\b(?:for|per|with)\s+(?:every|each)\b"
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

#: A quantifier over a DISCOURSE REFERENT ("none of THIS shows...", "in every
#: CASE we used two-sided tests") quantifies over the argument, not over the
#: population, so there is no population claim in it to support. Without this
#: the gate blocked correct hedging — the writing it exists to reward — because
#: the sentence happened to name a column somewhere else in it.
_QUANTIFIER_DISCOURSE_RE = re.compile(
    r"\b(?:all|every|each|none|neither|any|nothing)\s+(?:of\s+)?"
    r"(?:this|that|these|those|it|them|the\s+(?:above|analysis|analyses|evidence|"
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

#: Harness vocabulary — tool names, file extensions and statistic names. An agent
#: naturally writes these in backticks ("Based on `rank_signals`..."), and
#: treating them as column claims made the gate flag a CORRECT answer. A gate
#: that cries wolf on true statements trains the reader to ignore it, which is
#: worse than no gate. These are never column references.
_HARNESS_VOCABULARY = frozenset({
    "list_files", "read_file", "write_file", "edit_file", "run_python",
    "profile_dataset", "rank_signals", "sandbox_execute_python", "finish",
    "dataset_profile", "investigation_rank_signals",
    "investigation_parse_result_block",
    "pearson", "spearman", "anova", "welch", "pandas", "numpy", "scipy",
    "p_value", "r", "f_stat", "n",
})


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
    "may", "might", "could", "would", "possibly", "perhaps", "potentially",
    "hypothes", "if ", "whether", "alternative", "rival", "candidate",
    "plausib", "suggest", "consistent with", "plausible", "plausibly",
    "to prove", "to establish", "to determine", "requires", "would require",
)

#: How far back to look for a negation or hedge. One clause, roughly.
#: Markers that legitimately continue into a longer word; matched as prefixes.
_PREFIX_MARKERS = frozenset({"hypothes", "plausib", "suggest"})

#: Result-block keys that would license a claim class. Never honoured from
#: parsed stdout: stdout is not a trust boundary, it contains user data.
_UNTRUSTED_RESULT_KEYS = frozenset({
    "design", "full_population", "time_points", "ranking", "ranked_features",
    "randomized", "interventional",
})

#: Where `cross_check_measurement` stamps the list of keys it actually
#: re-derived, so the ledger can admit those and drop the passengers.
VERIFIED_KEYS_FIELD = "_labrynn_verified_keys"

#: The only keys the independent channel is ABLE to re-derive from the raw file
#: (see `verification_engine.cross_check_measurement`): the headline statistic,
#: the row count and the p-value. Everything else in a result block is a
#: passenger by construction, so an unstamped block is narrowed to these.
_CROSS_CHECKABLE_KEYS = frozenset({
    "r", "pearson_r", "welch_f", "f_stat",
    "n", "rows", "n_used", "sample_size",
    "p_value", "p", "recommended_p",
})

#: Keys that NAME what was measured rather than assert a measurement. They carry
#: no figure to launder, and `add_test` needs them to record which columns the
#: test held together, so they survive the verified-keys filter.
_STRUCTURAL_RESULT_KEYS = frozenset({
    "status", "test", "feature", "target", "controls", "stratify_by",
    "statistic_name", "effect_measure", "model", "reason",
})

#: Meta keys that are bookkeeping rather than measurement. `measured_numbers`
#: must not read a derivation operand out of a column list or a design label.
_NON_MEASUREMENT_META = _STRUCTURAL_RESULT_KEYS | {
    "columns", "values", "measured_columns", "design", "ranking",
    "ranked_features", "full_population", "time_points",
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
    raw = (token or "").strip().rstrip("%").strip()
    sign = ""
    if raw[:1] in ("+", "-"):
        sign, raw = raw[0], raw[1:]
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
    """How close a recorded figure must sit to match this one AS WRITTEN."""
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


def _is_grounded_number(token: str, pool: Iterable[float]) -> bool:
    """A figure is grounded if some observed number matches it at the precision
    the claim was written to. 0.296 matches a measured 0.2957; 0.3 does not
    require 0.300000."""
    normalized = _normalize_number(token)
    if normalized is None:
        return False
    value = float(normalized)
    decimals = len(normalized.split(".")[1]) if "." in normalized else 0
    tolerance = _tolerance_for(token, normalized)
    # Percentages are frequently reported as proportions and vice versa — but
    # only a figure WRITTEN as one of those two is a candidate. Applying the
    # swap to any token made a measured r of 0.029 ground the claim "the odds
    # ratio is 3" (0.029 * 100 = 2.9, and a 0-decimal token carries a tolerance
    # of 0.5), so a bare small integer matched almost anything in the pool.
    swap = ("e" not in normalized.lower()
            and (token.rstrip().endswith("%") or decimals >= 2))
    for observed in pool:
        if abs(observed - value) <= tolerance:
            return True
        if swap and abs(observed * 100.0 - value) <= tolerance:
            return True
        if swap and abs(observed / 100.0 - value) <= tolerance:
            return True
    return False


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


def _is_derived_number(token: str, pool: Iterable[float]) -> Optional[str]:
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
            for expr, candidate in (
                (f"{a:g} - {b:g}", a - b),
                (f"{b:g} - {a:g}", b - a),
                (f"{a:g} / {b:g}", (a / b) if b else None),
                (f"{b:g} / {a:g}", (b / a) if a else None),
                (f"100 * {a:g} / {b:g}", (100.0 * a / b) if b else None),
                (f"100 * {b:g} / {a:g}", (100.0 * b / a) if a else None),
                (f"100 - 100 * {a:g} / {b:g}", (100.0 - 100.0 * a / b) if b else None),
                (f"100 - 100 * {b:g} / {a:g}", (100.0 - 100.0 * b / a) if a else None),
            ):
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
        claims.append(Claim(ClaimKind.NUMERIC, token, (start, end), f"figure {token}", text))

    for m in _IDENT_RE.finditer(text):
        claims.append(Claim(ClaimKind.ENTITY, m.group(2), m.span(2), f"identifier {m.group(2)!r}", text))

    for regex, kind in (
        (_CAUSAL_RE, ClaimKind.CAUSAL),
        (_SUPERLATIVE_RE, ClaimKind.SUPERLATIVE),
        (_TEMPORAL_ANCHORED_RE, ClaimKind.TEMPORAL),
    ):
        for m in regex.finditer(text):
            if kind is ClaimKind.SUPERLATIVE and m.group().lower() in _NOT_SUPERLATIVE:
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
        for sentence_start, sentence in sentences:
            masked = _mask_columns(sentence, forms)
            if _RATE_EXPRESSION_RE.search(masked):
                continue  # "per additional month" is a gradient, not a trend
            anchor = _TIME_NOUN_RE.search(masked)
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
    r"longitudinal|trends?|annually|monthly|quarterly|yearly|daily|"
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
        evidence; it still requires the ledger to prove it.
        """
        verdicts = [
            cls._judge(claim, ledger, allow_causal=allow_causal)
            for claim in extract_claims(text, ledger)
        ]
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
        if _is_grounded_number(claim.text, ledger.numbers()):
            return ClaimVerdict(claim, Verdict.GROUNDED, "matches a recorded observation")
        # MEASURED numbers only. Deriving from the whole grounding text let a
        # fabricated figure be assembled out of raw CSV cell values; see
        # `measured_numbers`.
        derivation = _is_derived_number(claim.text, ledger.measured_numbers())
        if derivation:
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                f"derived from recorded observations ({derivation})",
            )
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text} appears in no recorded observation for this run, and is not a "
            "difference, ratio or percentage of two of them",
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
        if name in known:
            return ClaimVerdict(claim, Verdict.GROUNDED, "column exists in the attached dataset")
        # A LEVEL of a categorical column is a real entity in the data. Blocking
        # 'enterprise' as "no column named 'enterprise' exists" is a false
        # positive on a correct answer, and it was 1 of the 10 the gate produced
        # on its first real run.
        for column, values in ledger.known_values().items():
            if name in values:
                return ClaimVerdict(
                    claim, Verdict.GROUNDED,
                    f"an observed value of column '{column}' in the attached dataset",
                )
        if name in _HARNESS_VOCABULARY:
            return ClaimVerdict(
                claim, Verdict.GROUNDED,
                "names a harness tool or statistic, not a data column",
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
            f"causal language ({claim.text!r}) is not supported by correlational evidence; "
            "state the association instead, or record an interventional design",
        )

    @staticmethod
    def _judge_superlative(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        """A superlative asserts a ranking, so the ledger must contain one."""
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"superlative is {qualifier}")
        if qualifier:
            return _hedged(claim, "superlative", qualifier)
        ranked = any(
            e.meta.get("ranking") or e.meta.get("ranked_features")
            for e in ledger.items
        )
        if ranked:
            return ClaimVerdict(claim, Verdict.GROUNDED, "a ranking over candidates is recorded")
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text!r} asserts a ranking, but no ranking over candidates was recorded; "
            "only the tested candidate can be described, not its rank among untested ones",
        )

    @staticmethod
    def _judge_universal(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"quantifier is {qualifier}")
        if qualifier:
            return _hedged(claim, "quantifier", qualifier)
        if ledger.population_is_complete():
            return ClaimVerdict(claim, Verdict.GROUNDED, "evidence covers the full population")
        return ClaimVerdict(
            claim, Verdict.UNGROUNDED,
            f"{claim.text!r} quantifies over the whole population, but the evidence is a sample",
        )

    @staticmethod
    def _judge_temporal(claim: Claim, ledger: EvidenceLedger) -> ClaimVerdict:
        # This was the only judge that skipped the qualifier check, so
        # "no trend over time can be inferred" — the limitation the system rules
        # explicitly ask the model to state — was flagged as an unsupported
        # temporal claim, while a hedged causal claim passed. Exactly backwards:
        # a gate that refuses correct writing is a gate that gets switched off.
        qualifier = _qualified_before(claim.context or "", claim.span[0])
        if qualifier and qualifier.startswith("negated"):
            return ClaimVerdict(claim, Verdict.GROUNDED, f"temporal claim is {qualifier}")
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
            known = ledger.known_columns_original()
            sentence = _sentence_containing(claim.context or "", claim.span[0])
            if known and not columns_mentioned(sentence, column_surface_forms(known)):
                return ClaimVerdict(
                    claim, Verdict.UNGROUNDED,
                    f"{claim.text!r} describes change over time in something this run never "
                    f"measured; the {points} recorded time points cover "
                    + ", ".join(known[:6]) + ", and a trend claim about anything else has no "
                    "evidence behind it",
                )
            return ClaimVerdict(claim, Verdict.GROUNDED, f"{points} time points recorded")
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
