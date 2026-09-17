"""A MAP of one dataset — what moves with what, what survives conditioning,
and (only where the data can say) which came first.

Why this exists
---------------
Of the 26 loop tools, ``rank_signals`` ranks features against ONE target,
``test_hypothesis`` tests ONE pair and ``test_precedence`` tests ONE pair on a
clock. Nothing mapped the file. A user who uploads a dataset and asks "what
relates to what" or "what would change if X changed" had no tool to be answered
with, so the question was answered from the model's priors or not at all.

Three layers, each honest about what it is
------------------------------------------
1. ASSOCIATION — every usable pair through
   :func:`multivariate.association_strength`, the one primitive in this
   codebase that puts numeric x numeric, numeric x categorical and categorical
   x categorical on a single 0..1 scale. This is the CHEAP layer and the LEAST
   informative one, and every edge says so. ``n`` is carried per pair, because
   a strength of 0.8 on 12 rows is not a strong association; such a pair is
   listed in ``underpowered`` with its ``n`` and is never ranked as strong.

2. DIRECT vs INDIRECT — the layer that separates a relationship map from a
   correlation matrix. A and B may move together ONLY because C moves both.
   For each strong pair the columns measured to associate with BOTH sides
   (:func:`multivariate.confounder_candidates`) are held fixed and
   :func:`multivariate.analyse` is asked whether the association survives. A
   pair that VANISHES under conditioning is the single most valuable thing this
   module reports, because it is exactly the entry a correlation matrix gets
   wrong. ``survives`` is a THREE-state field: True, False, and None for "not
   conditioned" — an unconditioned pair and a surviving pair must not look
   alike.

3. DIRECTION — association is symmetric, "drives" is not. There are exactly two
   honest sources of direction here and no others:
     TIME  ``dataset_nature.describe_quietly`` says whether the file has a clock
           and whether the ordering is clean; ``leadlag.analyse`` says whether X
           precedes Y on it. Precedence is not cause and the wording never
           promotes it. This layer runs ONLY when a file was named: a DataFrame
           handed over in memory carries no clock, and ``direction_basis.reason``
           says so rather than leaving the absence to be read as "no direction
           found".
     THE USER  a person may assert a direction the data cannot show.
           ``pipeline_graph.Relationship`` already models exactly that, with
           ``claim`` (what the user said) and ``verdict`` (what the harness
           measured) in SEPARATE fields, and that vocabulary is reused verbatim
           rather than re-invented here. The user owns the ORIENTATION of their
           own claim, so it is kept exactly as written; the measured verdict is
           re-read onto that orientation (see ``_AS_WRITTEN_BACKWARDS``) instead
           of the arrow being swung round to the measurement. Reading a verdict
           measured a->b out of slots the user filled b->a is how "lead precedes
           follow" becomes ``{"source": "follow", "verdict": "predicts"}`` with
           harness evidence stamped on it — a measurement that was never taken.
   ``direction_source`` is therefore ``"time"``, ``"user"`` or ``None``.
   Association strength NEVER sets it, however large it is.

The rule that governs every string this module emits
----------------------------------------------------
OBSERVATIONAL DATA CANNOT ESTABLISH CAUSATION. "X drives Y" is not emitted from
an association, at any strength, under any amount of adjustment. What is
emitted: X and Y move together at strength s on n rows; that association
survives / vanishes when Z is held fixed; on ordered rows X precedes Y. Every
edge carries ``not_causal_reason`` — built in :meth:`Edge.to_dict` from the
edge's own layer rather than stored, so it is not a field a producer can forget
to fill and the caveat cannot drift away from the layer it describes. A number
without its meaning is a lie; an edge without its epistemic status is the same
lie with an arrow on it. (A consumer can of course drop any key; what this
module can do about THAT is keep the payload inside the consumer's channel, and
that is what ``MAX_RETURN_CHARS`` below is for.)

A ceiling worth naming
----------------------
Layer 1 is CONTEMPORANEOUS: `association_strength` compares the two columns row
by row. A pair whose whole relationship is a lag -- y_t moves with x_{t-1} and
not with x_t -- scores ~0 here and never reaches the direction layer, so this
map can miss it entirely. That is a real hole, not a rounding error, and the
fix is a lagged screen on temporal files rather than anything in this module's
wording. ponytail: contemporaneous screen only; add a lagged pass over
`leadlag.cross_correlation` if pure lead-lag pairs turn up missing in practice.

Cost
----
Pairs are O(columns^2): 60 columns is 1,770 pairs and the conditioning layer is
a regression per pair on top of that. Both layers are capped, and what the cap
excluded is NAMED in ``budget`` rather than silently dropped. A truncated map
presented as complete is the failure this module exists to avoid — which is why
the SIZE of the return is capped too (``MAX_RETURN_CHARS``): the caller slices
the serialised payload to a fixed length, and a slice cannot count what it cut.
Names dropped to fit are counted in ``budget.payload_trimmed`` and said in
``summary``, which is the one part of the payload no slice can reach.
"""
from __future__ import annotations

import itertools
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence, Union

import pandas as pd

from app.engines import multivariate
from app.engines.pipeline_graph import UNTESTED, VERDICTS, Relationship

logger = logging.getLogger("labrynn.relationships")

#: Rows a pair needs before its strength is ranked at all. Below this the pair
#: is REPORTED with its n, in `underpowered`, and never enters the map: at 12
#: rows an |r| of 0.6 is an ordinary draw from independent noise, and ranking it
#: beside a 0.6 measured on 4,000 rows is the presentation error that makes a
#: map of a small file read like a map of a large one.
MIN_PAIR_ROWS = 30

#: Strength below which a pair is not worth an edge. This is what keeps a file
#: of independent columns producing an EMPTY map instead of a ranked list of
#: noise -- the ranking itself cannot do it, because a ranking of noise still
#: has a top.
MIN_STRENGTH = 0.25

#: Pairs scored in layer 1, and pairs conditioned in layer 2. Layer 2 is far
#: more expensive (a model fit per pair, plus a confounder search per pair), so
#: it is capped much harder. These are DECLARED caps, not extrapolated ones:
#: model_engine's pilot-fit estimator measures a real sklearn fit and scales it,
#: which needs an estimator and a training matrix; here the cost per pair swings
#: with the number of levels in whatever columns a user uploaded, so the only
#: thing worth promising is the number of pairs, and reporting exactly which
#: ones were left out.
MAX_PAIRS = 400
MAX_CONDITIONED = 25

#: The return is capped in BYTES as well as in pairs. `agent_loop` json.dumps's
#: this whole dict and slices the resulting STRING to `MAX_OBSERVATION_CHARS`,
#: so an over-long payload reaches the model with its tail keys simply gone --
#: `budget` first among them, the very key that says what was left out -- and a
#: body that no longer parses. That is "a truncated map presented as complete"
#: arriving through the consumer instead of through the pair cap. A slice cannot
#: count what it cut, so the trimming is done HERE, where it can be. This number
#: is a second copy of `agent_loop.MAX_OBSERVATION_CHARS` and cannot be imported
#: without pulling the whole loop into every consumer of this module, so
#: `test_relationships` reads that constant and fails if the two drift.
MAX_RETURN_CHARS = 6_000

#: Head kept of each by-name list once the payload has to be trimmed. These
#: lists are one entry per PAIR (with a ~200-character reason each) and are the
#: only unbounded things in the return: 200 columns is 19,900 pairs. The first
#: few show what KIND of thing was dropped; `budget.payload_trimmed` says how
#: many, because a shortened list that does not say it was shortened is the
#: same lie as a truncated map.
_LIST_HEAD = 10

#: A verdict is measured for the ordered pair (a, b). Read out of slots a user
#: filled in the other order it means its mirror image, so a claim written
#: b -> a carries the MIRRORED verdict, never the raw one. Every other verdict
#: in `pipeline_graph.VERDICTS` is symmetric (bidirectional, contemporaneous,
#: no_relationship, ...) and survives the swap unchanged.
_AS_WRITTEN_BACKWARDS = {"predicts": "reflects", "reflects": "predicts"}

#: Conditioning verdicts (`multivariate.check_sign_reversal`) mapped onto
#: survives True / False / None. Read from that function's own vocabulary rather
#: than re-deriving one; `test_relationships` fails if a verdict it can return
#: is missing from here.
VANISHES = {"confounded", "reversal"}
SURVIVES = {"stable", "attenuated", "amplified"}
UNDETERMINED = {"inconclusive", "not_identified"}

_NOT_CAUSAL_BASE = (
    "These rows were observed, not assigned. No arrangement of them can establish "
    "causation, so this edge says only that the columns move together"
)


@dataclass
class Edge:
    """One pair, everything measured about it, and its epistemic status.

    `strength` is symmetric by construction, which is why `direction` is a
    separate field that is usually None. There is deliberately no "influence" or
    "effect" field: this module has nothing that could fill one.
    """

    a: str
    b: str
    strength: float
    n: int
    #: True = the association survived conditioning; False = it vanished (the
    #: informative case); None = IT WAS NOT CONDITIONED. Three states, because
    #: "not measured" and "measured and fine" are different facts.
    survives: Optional[bool] = None
    conditioned_on: list[str] = field(default_factory=list)
    conditioning_detail: str = ""
    #: "<a> precedes <b>" style arrow, or None when nothing licensed one.
    direction: Optional[str] = None
    #: "time" | "user" | None. NEVER set from association strength.
    direction_source: Optional[str] = None
    #: `pipeline_graph.Relationship.as_dict()` -- the user's `claim` and the
    #: harness's `verdict` in separate slots, by that module's rules.
    relationship: Optional[dict[str, Any]] = None
    direction_detail: str = ""

    @property
    def not_causal_reason(self) -> str:
        """Built from this edge's own layers, so it cannot contradict them."""
        parts = [_NOT_CAUSAL_BASE]
        if self.survives is False:
            parts.append(
                f"and in fact they stop moving together once "
                f"[{', '.join(self.conditioned_on)}] is held fixed"
            )
        elif self.survives is True:
            parts.append(
                f"and keep doing so with [{', '.join(self.conditioned_on)}] held fixed -- "
                "which rules out those columns as the shared explanation and no others"
            )
        else:
            parts.append(
                "and nothing here has held a third column fixed, so a column outside "
                "this pair may account for all of it"
            )
        sentence = " ".join(parts) + "."
        if self.direction_source == "time":
            sentence += (
                " Temporal precedence is ordering, not cause: a variable that consistently "
                "comes first may still be an effect of something earlier than both."
            )
        elif self.direction_source == "user":
            sentence += (
                " The direction on this edge is the USER's assertion, carried as a claim; "
                "nothing here has measured it."
            )
        return sentence

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # Not optional, not defaultable, and not the caller's to forget.
        d["not_causal_reason"] = self.not_causal_reason
        return d


# ======================================================================
# LAYER 1 -- ASSOCIATION
# ======================================================================
def _usable_columns(df: pd.DataFrame) -> tuple[list[str], list[dict[str, str]]]:
    """Columns worth pairing, and WHY each of the others was left out."""
    keep: list[str] = []
    dropped: list[dict[str, str]] = []
    for column in df.columns:
        series = df[column]
        present = int(series.notna().sum())
        if present == 0:
            dropped.append({"column": str(column), "reason": "no value in any row"})
        elif int(series.nunique(dropna=True)) < 2:
            dropped.append({"column": str(column),
                            "reason": "one value in every row, so it cannot vary with anything"})
        elif multivariate.is_identifier_like(series, len(df)):
            dropped.append({"column": str(column),
                            "reason": (f"{int(series.nunique(dropna=True))} distinct values in "
                                       f"{len(df)} rows -- an identifier associates with "
                                       "everything and explains nothing")})
        else:
            keep.append(str(column))
    return keep, dropped


def _score_pairs(
    df: pd.DataFrame, columns: Sequence[str], max_pairs: int,
) -> tuple[list[dict[str, Any]], list[list[str]]]:
    """Every pair's strength and n, up to the cap. Returns (scored, skipped)."""
    scored: list[dict[str, Any]] = []
    skipped: list[list[str]] = []
    for a, b in itertools.combinations(columns, 2):
        if len(scored) >= max_pairs:
            skipped.append([a, b])
            continue
        n = int(len(df[[a, b]].dropna()))
        reason = ""
        if n >= 10 and not (
            multivariate._is_numeric_column(df[a]) or multivariate._is_numeric_column(df[b])
        ):
            pair = df[[a, b]].dropna()
            a_levels = int(pair[a].nunique(dropna=True))
            b_levels = int(pair[b].nunique(dropna=True))
            cells = a_levels * b_levels
            if cells > multivariate.MAX_CATEGORICAL_ASSOCIATION_CELLS:
                reason = (
                    f"categorical grid would need {cells} cells "
                    f"({a_levels} x {b_levels}), above the "
                    f"{multivariate.MAX_CATEGORICAL_ASSOCIATION_CELLS} safety cap; "
                    "this pair was left unmeasured instead of allocating a huge table."
                )
        strength = multivariate.association_strength(df, a, b)
        scored.append({"a": a, "b": b, "n": n, "strength": strength,
                       "unscored_reason": reason})
    return scored, skipped


# ======================================================================
# LAYER 2 -- DIRECT vs INDIRECT
# ======================================================================
def _condition(
    df: pd.DataFrame, a: str, b: str, *, controls_limit: int,
) -> tuple[Optional[bool], list[str], str]:
    """Does the a-b association survive holding the shared columns fixed?

    The controls are MEASURED, not named by a model: `confounder_candidates`
    returns the columns that associate with both sides, which is the operational
    definition of something that could produce this pair without either of them
    touching the other.

    `multivariate.analyse` needs a modellable target (continuous or two-level),
    and which of the pair that is has nothing to do with direction -- so when
    the first orientation is refused the other is tried. Nothing about the
    orientation that fits is reported as direction; see `_direction`.
    """
    candidates = multivariate.confounder_candidates(df, a, b, limit=controls_limit)
    controls = [c["column"] for c in candidates]
    if not controls:
        return None, [], (
            f"NOT CONDITIONED: no other column in this file is associated with both "
            f"'{a}' and '{b}', so there was nothing to hold fixed. A column that is not "
            "in the file can still account for this pair."
        )
    last = ""
    for feature, target in ((a, b), (b, a)):
        result = multivariate.analyse(df, feature, target, controls)
        if result.get("status") != "ok":
            last = str(result.get("reason") or "")
            continue
        reversal = result.get("reversal") or {}
        verdict = str(reversal.get("verdict") or "inconclusive")
        detail = str(reversal.get("detail") or "")
        if verdict in VANISHES:
            return False, controls, (
                f"VANISHES: with [{', '.join(controls)}] held fixed the association between "
                f"'{a}' and '{b}' no longer stands ({verdict}). {detail} A correlation matrix "
                "would still show this pair as a finding."
            )
        if verdict in SURVIVES:
            return True, controls, (
                f"SURVIVES: '{a}' and '{b}' still move together with [{', '.join(controls)}] "
                f"held fixed ({verdict}). {detail}"
            )
        return None, controls, (
            f"NOT ESTABLISHED: conditioning on [{', '.join(controls)}] returned "
            f"'{verdict}', which is neither survival nor collapse. {detail}"
        )
    return None, controls, (
        f"NOT CONDITIONED: neither '{a}' nor '{b}' can serve as the modelled side of an "
        f"adjusted fit, so the association could not be conditioned on "
        f"[{', '.join(controls)}]. {last}"
    )


# ======================================================================
# LAYER 3 -- DIRECTION
# ======================================================================
def _direction(
    df: pd.DataFrame, a: str, b: str, nature: Any,
) -> tuple[Optional[str], Optional[str], str, str]:
    """Direction from the CLOCK, or nothing. Returns (arrow, source, verdict, detail).

    `nature.order_for([a, b])` is the one place that decides whether these rows
    have a usable axis for THIS pair -- a column under test cannot also be the
    axis -- so no second ordering rule is written here. `leadlag.analyse`'s
    verdicts are lowercased straight into `pipeline_graph.VERDICTS`; the two
    vocabularies are deliberately the same one.
    """
    if nature is None:
        return None, None, UNTESTED, (
            "NO DIRECTION: these rows were handed over in memory, not as a file, so no "
            "clock was detected and nothing here can order them."
        )
    order_column, why = nature.order_for([a, b])
    if not order_column:
        return None, None, UNTESTED, f"NO DIRECTION: {why}"

    from app.engines import leadlag

    result = leadlag.analyse(df, a, b, order_by=order_column)
    raw = str(result.get("direction") or "").lower()
    verdict = raw if raw in VERDICTS else UNTESTED
    summary = str(result.get("summary") or result.get("reason") or "")
    ordering_note = f" Ordering completeness: {nature.order_completeness_reason}"
    if verdict == "predicts":
        return f"{a} precedes {b}", "time", verdict, (
            f"ON ORDERED ROWS ('{order_column}'), '{a}' precedes '{b}'. {summary} "
            "Precedence is timing, not cause." + ordering_note
        )
    if verdict == "reflects":
        return f"{b} precedes {a}", "time", verdict, (
            f"ON ORDERED ROWS ('{order_column}'), '{b}' precedes '{a}'. {summary} "
            "Precedence is timing, not cause." + ordering_note
        )
    return None, None, verdict, (
        f"NO DIRECTION: the rows are ordered by '{order_column}' but the timing test "
        f"returned '{verdict}'. {summary}" + ordering_note
    )


def _claim_for(claims: Sequence[Mapping[str, Any]], a: str, b: str) -> Optional[Mapping[str, Any]]:
    """The user's assertion about this pair, in either order, or None."""
    for claim in claims:
        source, target = str(claim.get("source", "")), str(claim.get("target", ""))
        if {source, target} == {a, b}:
            return claim
    return None


# ======================================================================
# PUBLIC API
# ======================================================================
def map_relationships(
    source: Union[str, Path, "pd.DataFrame"],
    *,
    claims: Iterable[Mapping[str, Any]] = (),
    min_strength: float = MIN_STRENGTH,
    min_rows: int = MIN_PAIR_ROWS,
    max_pairs: int = MAX_PAIRS,
    max_conditioned: int = MAX_CONDITIONED,
    max_chars: int = MAX_RETURN_CHARS,
) -> dict[str, Any]:
    """Map this dataset. JSON-serialisable throughout.

    ``claims`` are the USER's assertions, ``{"source": col, "target": col,
    "claim": "drives"}``. They are carried as claims and never become verdicts.

    Returns ``{status, rows, columns_used, columns_skipped, map, underpowered,
    unscored, budget, direction_basis, layers, summary}``. ``map`` holds only
    the pairs that cleared ``min_rows`` and ``min_strength``; a file of
    independent columns therefore returns an EMPTY map, which is the correct
    answer and not a failure.

    ``max_chars`` bounds the SERIALISED return (see ``MAX_RETURN_CHARS``); pass
    ``0`` for the untrimmed payload, which is right for a caller that stores the
    result instead of pasting it into a fixed-length observation.
    """
    claims = [dict(c) for c in claims]
    nature = None
    if not isinstance(source, pd.DataFrame):
        from app.engines.dataset_nature import describe_quietly

        nature = describe_quietly(source)
    try:
        df = multivariate._read_frame(source)
    except Exception as e:
        return {"status": "error", "test": "relationships",
                "reason": f"Dataset could not be read: {e}"}

    columns, dropped = _usable_columns(df)
    if len(columns) < 2:
        return {
            "status": "error", "test": "relationships", "rows": int(len(df)),
            "columns_used": columns, "columns_skipped": dropped,
            "reason": (f"{len(columns)} of {len(df.columns)} columns can vary and be paired, "
                       "so there is no pair to map."),
        }

    scored, skipped_scoring = _score_pairs(df, columns, max_pairs)
    underpowered = [
        {**p, "strength": p["strength"],
         "reason": (f"{p['n']} rows is below the {min_rows} this module needs before it will "
                    "rank a strength; a strong-looking association on few rows is an ordinary "
                    "draw from independent noise.")}
        for p in scored if p["strength"] is not None and p["n"] < min_rows
    ]
    unscored = [
        {"a": p["a"], "b": p["b"], "n": p["n"],
         "reason": p.get("unscored_reason") or (
             "no strength is computable for this pair (too few rows carry both values, "
             "or one of them does not vary among them).")}
        for p in scored if p["strength"] is None
    ]
    strong = sorted(
        (p for p in scored
         if p["strength"] is not None and p["n"] >= min_rows and p["strength"] >= min_strength),
        key=lambda p: -float(p["strength"]),
    )

    edges: list[Edge] = []
    skipped_conditioning: list[list[str]] = []
    for index, pair in enumerate(strong):
        a, b = pair["a"], pair["b"]
        edge = Edge(a=a, b=b, strength=round(float(pair["strength"]), 4), n=int(pair["n"]))
        if index < max_conditioned:
            edge.survives, edge.conditioned_on, edge.conditioning_detail = _condition(
                df, a, b, controls_limit=3)
        else:
            skipped_conditioning.append([a, b])
            edge.conditioning_detail = (
                f"NOT CONDITIONED: this pair ranked {index + 1} of {len(strong)} by strength and "
                f"the conditioning budget is {max_conditioned} pairs. Its association may be "
                "entirely due to a third column; nothing here has checked."
            )

        arrow, direction_source, verdict, detail = _direction(df, a, b, nature)
        edge.direction, edge.direction_source, edge.direction_detail = arrow, direction_source, detail
        claim = _claim_for(claims, a, b)
        if claim or arrow:
            # Two facts, two fields, by pipeline_graph's rule: `claim` is what the
            # user said and `verdict` is what was measured. When the user asserted
            # a direction and nothing measured one, the arrow is THEIRS and is
            # labelled as theirs -- it is not promoted to a finding.
            #
            # The ORIENTATION of the claim is the user's too, and is kept as they
            # wrote it -- but `verdict` was measured for the pair (a, b), so in a
            # claim written (b, a) it has to be read backwards as well. Leaving it
            # raw is how a clock that measured "lead precedes follow" comes out as
            # {"source": "follow", "target": "lead", "verdict": "predicts"} with
            # `evidence.capability = map_relationships` attached: a measurement in
            # the exact opposite direction to the one taken, and `is_predictive()`
            # then licenses a model built backwards off it. The truth sitting in
            # `note` does not help -- as_dict consumers read the slots.
            source = str(claim["source"]) if claim else a
            target = str(claim["target"]) if claim else b
            as_written = (verdict if (source, target) == (a, b)
                          else _AS_WRITTEN_BACKWARDS.get(verdict, verdict))
            rel = Relationship(
                source=source,
                target=target,
                claim=str(claim.get("claim", "drives")) if claim else "relates",
                verdict=as_written,
                evidence=({"capability": "map_relationships", "strength": edge.strength,
                           "n": edge.n} if as_written != UNTESTED else None),
                note=detail,
            )
            edge.relationship = rel.as_dict()
            if claim and not arrow:
                edge.direction = f"{rel.source} {rel.claim} {rel.target} (asserted by the user)"
                edge.direction_source = "user"
        edges.append(edge)

    vanished = [e for e in edges if e.survives is False]
    bound = bool(skipped_scoring or skipped_conditioning)
    out = {
        "status": "ok",
        "test": "relationships",
        "rows": int(len(df)),
        "columns_used": columns,
        "columns_skipped": dropped,
        "map": [e.to_dict() for e in edges],
        "underpowered": underpowered,
        "unscored": unscored,
        "direction_basis": {
            "ordering": getattr(nature, "ordering", None),
            "order_column": getattr(nature, "order_column", None),
            "reason": (nature.order_reason if nature is not None else
                       "No file was named, so no clock was detected and no edge can carry a "
                       "direction measured from time."),
        },
        "budget": {
            "pairs_possible": len(columns) * (len(columns) - 1) // 2,
            "pairs_scored": len(scored),
            "max_pairs": max_pairs,
            "max_conditioned": max_conditioned,
            "bound": bound,
            "skipped_scoring": skipped_scoring,
            "skipped_conditioning": skipped_conditioning,
            #: Filled by `_fit_to_channel`. Always present, and empty means
            #: "nothing was dropped to fit" -- a missing key would be
            #: indistinguishable from an older payload that could not say.
            "payload_trimmed": [],
            "note": (
                (f"THE BUDGET BOUND THIS MAP. {len(skipped_scoring)} pair(s) were never scored "
                 f"and {len(skipped_conditioning)} scored pair(s) were never conditioned; both "
                 "lists are above, by name. This map is incomplete and the missing pairs are "
                 "not evidence of absence.")
                if bound else
                "Every pair was scored and every strong pair was conditioned; nothing was skipped."
            ),
        },
        "layers": {
            "association": "every usable pair, symmetric, the cheapest and least informative layer",
            "conditioned": "strong pairs re-measured with the columns associated with both held fixed",
            "direction": "from the clock or from the user, never from association strength",
        },
        "summary": _summary(edges, vanished, len(scored), underpowered, columns, bound),
    }
    return _fit_to_channel(out, max_chars) if max_chars else out


def _summary(
    edges: Sequence[Edge],
    vanished: Sequence[Edge],
    examined: int,
    underpowered: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    bound: bool,
) -> str:
    """One paragraph, and it must survive being read alone.

    An empty map is a RESULT and gets a sentence of its own; returning the
    ranking of whatever was closest to the threshold would be a list of noise
    with a top.

    `examined` is how many pairs were actually SCORED, not how many exist. The
    two differ exactly when the budget bound the run, and reporting the possible
    count as the examined one turns "35 pairs were never looked at" into "35
    pairs showed nothing" -- absence rendered as a measurement, in the one
    sentence the caller puts first.
    """
    pairs = len(columns) * (len(columns) - 1) // 2
    tail = (" The budget bound this map -- see `budget` for what was left out." if bound else "")
    if not edges:
        counted = (f"{examined} pairs examined" if examined >= pairs
                   else f"{examined} of {pairs} pairs examined")
        return (
            f"No pair of the {len(columns)} usable columns moves together strongly enough to "
            f"map ({counted}"
            + (f"; {len(underpowered)} had too few rows to rank" if underpowered else "")
            + "). "
            + ("That is a finding: on these rows the columns look independent of one another."
               if examined >= pairs else
               f"That is NOT a finding of independence: {pairs - examined} pair(s) were never "
               "scored, so they are unmeasured rather than absent -- `budget.skipped_scoring` "
               "names them.")
        ) + tail
    head = (
        f"{len(edges)} of {examined} pairs move together strongly enough to map"
        f"{'' if not underpowered else f', with {len(underpowered)} more excluded for too few rows'}. "
    )
    if vanished:
        names = "; ".join(f"{e.a}/{e.b} (via {', '.join(e.conditioned_on)})" for e in vanished[:3])
        head += (
            f"{len(vanished)} of them VANISH once the columns associated with both sides are held "
            f"fixed -- {names} -- so those move together only through a third column. "
        )
    directed = [e for e in edges if e.direction_source]
    head += (
        f"{len(directed)} edge(s) carry a direction, and only from a clock or a user's assertion; "
        "no arrow on this map was drawn from association strength. These rows were observed, so "
        "none of this establishes causation."
    )
    return head + tail


# ======================================================================
# THE CHANNEL
# ======================================================================
def _trim(items: Sequence[Any], label: str, dropped: list[str]) -> list[Any]:
    """Head of a by-name list, with the tail COUNTED rather than lost."""
    if len(items) <= _LIST_HEAD:
        return list(items)
    dropped.append(f"{len(items) - _LIST_HEAD} of {len(items)} {label} entries")
    return list(items[:_LIST_HEAD])


def _fit_to_channel(out: dict[str, Any], limit: int) -> dict[str, Any]:
    """Make the return fit the caller's observation channel, and say what that cost.

    The caller (`agent_loop`) builds `summary + "\\n\\n" + json.dumps(out,
    indent=2)` and slices THAT to `MAX_OBSERVATION_CHARS`, so the size measured
    here is the size of that same string -- a compact `json.dumps` would measure
    something the model never sees and let a 40% larger payload through.

    Order of loss is cheapest-first: the by-name lists (one entry per pair, all
    of them the same kind of fact) before any edge, and edges from the WEAKEST
    end, because `map` is sorted strongest-first. `summary` is never trimmed: it
    leads the observation, so it is the part that survives a slice, which is
    exactly why the count of what was dropped is appended to it.
    """
    # Room for the sentence and the list this function is about to add. It is
    # subtracted only ONCE TRIMMING IS UNAVOIDABLE: a payload that already fits
    # is returned whole, because losing an edge to make room for a note about
    # losing an edge is a worse trade than not writing the note.
    reserve = 700

    def size() -> int:
        return len(out["summary"]) + 2 + len(json.dumps(out, indent=2, default=str))

    if size() <= limit:
        return out
    dropped: list[str] = []
    budget = out["budget"]
    budget["skipped_scoring"] = _trim(budget["skipped_scoring"], "budget.skipped_scoring", dropped)
    budget["skipped_conditioning"] = _trim(
        budget["skipped_conditioning"], "budget.skipped_conditioning", dropped)
    out["underpowered"] = _trim(out["underpowered"], "underpowered", dropped)
    out["unscored"] = _trim(out["unscored"], "unscored", dropped)
    edges = len(out["map"])
    while out["map"] and size() > limit - reserve:
        out["map"] = out["map"][:-max(1, len(out["map"]) // 8)]
    if len(out["map"]) < edges:
        dropped.append(f"{edges - len(out['map'])} of {edges} edges, the weakest by strength")
    if not dropped:
        return out
    budget["payload_trimmed"] = dropped
    out["summary"] += (
        f" This map did not fit the caller's {limit}-character observation channel, so it was "
        f"trimmed here, where the loss can be counted, rather than cut mid-JSON there, where it "
        f"cannot: {'; '.join(dropped)} are NOT named in it. The counts are exact and the entries "
        "are missing from the payload, not from the run. To see them: map fewer columns at a "
        "time, or call `map_relationships(..., max_chars=0)` from code, which does not trim."
    )
    return out
