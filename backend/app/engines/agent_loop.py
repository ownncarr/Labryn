"""The agentic loop — the model chooses the next action.

What this changes
-----------------
Labrynn's LangGraph pipeline is a fixed six-node sequence: profile, hypothesise,
plan, execute, observe, next-actions. It is deterministic, auditable, and the
model chooses nothing in it. That determinism is the moat for *verification*,
but it is also a ceiling: the harness can only ever ask the questions its
templates can express.

This module adds the other half — the Claude Code shape. The model sees the
objective, the workspace, and a tool list; it picks a tool; the harness runs it
for real and hands back the real result; the model picks again. It can read a
file it wrote, run a script, see the traceback, fix the line, and re-run.

The division of labour, and why it is not a contradiction
---------------------------------------------------------
    The model proposes.  The harness disposes.

The model gets full latitude over WHAT to investigate and WHAT code to write.
It gets none over what is true:

  * every observation it sees is the real output of real execution — the loop
    never summarises, paraphrases or invents a tool result;
  * code runs in ExecutionSandbox under real RAM and wall-clock limits;
  * file access is confined to the project workspace by path resolution;
  * the final answer is checked by AntiHallucinationEngine against a ledger of
    what was actually observed, and unsupported claims are reported as such.

So a smarter model makes Labrynn better at asking; it cannot make Labrynn
looser about answering. That is the moat surviving contact with autonomy.

No LLM configured
-----------------
There is no model to make choices, so there is no loop. `run()` returns
`stopped_reason="no_model"` immediately and the caller falls back to the
deterministic graph, which needs no model at all. This module NEVER fabricates
a plan to look busy.

`no_model` means EXACTLY that, and nothing else. It used to also cover a budget
refusal, an open circuit breaker and a schema failure — four facts that need
four different user actions, reported as one, so a user whose second run was
refused by the budget was told to go and configure a provider they already had.
See STOP_REASONS and `classify_stop`.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger, Evidence, EvidenceKind
from app.engines.capabilities import (
    CapabilityError,
    CapabilityRegistry,
    register_builtins,
)
from app.engines.llm import LEDGER, Budget, LabrynnLLM, PromptPlan, estimate_tokens
from app.engines import affordances as _affordances
from app.engines import consent
from app.engines import subagent as _subagent
from app.engines.handoff import build as build_handoff
from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.agent_loop")

# A step is one model decision plus its execution. The cap is a runaway guard;
# the loop normally ends because the model called finish().
MAX_STEPS = 24
MAX_OBSERVATION_CHARS = 6_000

#: The default token ceiling for one run. Named rather than written inline in
#: `AgentLoop.__init__` because `StartAgentRunRequest.maxTokens` is its default
#: too: the API and the loop must not be able to disagree about what an
#: unspecified budget is. It used to be a literal in the constructor with no
#: field anywhere that could raise it, so a user whose run died at
#: `budget_exhausted` had no action available to them at all.
DEFAULT_MAX_TOKENS = 200_000

#: MEASURED on an alpha run of 28 professional tasks against the live backend:
#: 16 model calls bought 5 completed steps — 3.2 calls per step.
#:
#: The ceiling was `max_steps + 4`, which assumes ~1 call per step. It is not
#: one: a structured-output repair, a strategy step-down, a gate refusal and an
#: adjudication bounce each spend a CALL inside the same step. With that
#: constant every one of the 28 runs stopped at `budget_exhausted` after 5-6 of
#: the 10 steps it had been asked for, filed `runStatus=failed`, and threw away
#: measurements it had already made. Deriving the ceiling from the measurement
#: is what makes `max_steps` mean what its name says.
MEASURED_CALLS_PER_STEP = 3.2

#: Calls the finish turn needs on top of the steps: the finish action itself,
#: and one revision after a gate refusal. Not a safety margin — a margin is a
#: guess, and a guess is what `+4` was.
FINISH_CALLS = 2

#: Output tokens to reserve for an answer before this run has measured any of
#: its own. Used for exactly one call (the first), after which the reserve is
#: computed from this run's own mean output per call. A floor, never an
#: estimate presented as a measurement — `_headroom` reports which it used.
_ANSWER_FLOOR_TOKENS = 1_500

#: How much BIGGER the next prompt is than the one just sent. HISTORY grows by
#: one observation every turn and an observation is capped at
#: MAX_OBSERVATION_CHARS, so this is that cap put through the same estimator the
#: client charges with — derived from the cap, not a second guess at it.
#:
#: Measured without it: the reserve ran ~336 tokens short of the next call's
#: INPUT alone on every turn of a 10-turn run (4,707 reserved vs 5,045 spent,
#: 5,271 vs 5,607, …), because it reserved the size of the PREVIOUS prompt. That
#: shortfall is also what let the "last step" notice be stepped over — see the
#: notice window in `run`.
_OBSERVATION_GROWTH_TOKENS = estimate_tokens("x" * MAX_OBSERVATION_CHARS)

#: One instruction, one copy. `STOP_REASONS['budget_partial']` and the partial
#: write-up both have to tell the user how to get the conclusion; two
#: independently written sentences is how they come to disagree.
_RERUN_HIGHER_BUDGET = (
    "re-run with a higher maxTokens to let the agent take these measurements to an answer"
)

#: How much of the run the harness quotes back when it has to write the answer
#: itself. The LAST measuring steps, because those are the ones the run was
#: converging on; the earlier ones are still in `result.steps` and the note
#: says how many were left out rather than pretending there were none.
_PARTIAL_STEPS_KEPT = 4
_PARTIAL_STEP_CHARS = 1_500


def _whole_lines(text: str, cap: int) -> str:
    """`text` truncated to at most `cap` chars, ON A LINE BOUNDARY.

    Never mid-line, because these are quoted MEASUREMENTS: half of `-5.804` is
    `-5.8`, which is a number the evidence ledger does not contain, and the
    finish gate would then report the harness's own write-up as an unsupported
    claim.
    """
    text = (text or "").rstrip()
    if len(text) <= cap:
        return text
    kept: list[str] = []
    used = 0
    for line in text.splitlines():
        if used + len(line) + 1 > cap:
            break
        kept.append(line)
        used += len(line) + 1
    kept.append("  … (truncated; the full observation is on this run's step)")
    return "\n".join(kept)


def _undelimited(observation: str) -> str:
    """A step's observation as the harness may QUOTE it in its own write-up.

    Most tool observations are `json.dumps(...)`, and a JSON KEY is a
    double-quoted identifier — which is precisely the shape `extract_claims`
    reads as "this text claims a column of that name exists". Pasted verbatim,
    one `profile_dataset` observation produced 100 CONTRADICTED verdicts on the
    harness's OWN transcript ("no column named 'fileName' exists in the attached
    dataset", the same for fileSize, rowCount, columnCount, name, …), so the
    rescue write-up came back safe=False, certifiable=False, confidence=0.0,
    "100 unsupported claim(s)" — and `_finding_from_loop` filed the run the
    whole partial path exists to rescue at zero confidence.

    Dropping the delimiters is all that is needed: a transcript asserts nothing,
    the FIGURES are untouched — they are the ones the ledger recorded — and no
    word in it is left dressed as an identifier claim.

    ponytail: delimiters only. A prose claim-extractor run over a machine
    transcript still finds things that are not claims — a sample value reads as
    an unresolved assertion, so the write-up is `safe` but not `certifiable`,
    and a superlative word inside an absolute filePath reads as a ranking. The
    upgrade, if that noise ever matters, is for the gate to be TOLD this text is
    a quotation rather than for this function to keep filtering characters.
    """
    return (observation or "").replace('"', "").replace("'", "")

#: How many times `finish` may be refused by the gate before the run stops and
#: is reported UNCERTIFIED.
#:
#: Three, not eight. Each refusal costs a full step out of `MAX_STEPS` (24) and
#: the refusal names the exact spans and the exact tools that would support
#: them, so the fix is one action: measure it, or drop the sentence. A model
#: that has had three of those and still cannot produce a supportable answer is
#: not converging, and every further attempt is spending the same budget the
#: run needs to actually go and measure something. The bound exists because an
#: agent that cannot satisfy a gate must not loop forever — it must stop and
#: SAY SO, which is what "uncertified" is.
MAX_GATE_REFUSALS = 3

#: Statistical procedures the model can reach through `run_python`, which runs
#: OUTSIDE `test_hypothesis` and therefore outside the multiplicity denominator.
#: SYSTEM_RULES actively invites free exploration with run_python, so silence
#: about these tests would let a run report a Benjamini-Hochberg correction over
#: 2 p-values while 30 were actually computed — an FDR claim that is not merely
#: incomplete but wrong in the optimistic direction.
#:
#: This detects CALL SITES in the submitted source, which is a LOWER BOUND: one
#: `.corr()` on a frame is k(k-1)/2 tests and a call inside a loop is many. The
#: harness cannot see how many times a line ran, so it reports the bound as a
#: bound and never as a count.
_UNCOUNTED_TEST_CALL_RE = re.compile(
    r"\b(?:pearsonr|spearmanr|kendalltau|f_oneway|ttest_(?:ind|rel|1samp)|"
    r"mannwhitneyu|kruskal|chi2_contingency|fisher_exact|wilcoxon|ranksums|"
    r"linregress|shapiro|levene|bartlett|anderson|ks_2samp|binomtest|"
    r"ttest_ind_from_stats)\s*\(|\.corr(?:with)?\s*\(|\bOLS\s*\(|\blogit\s*\(",
    re.I,
)

#: Tools whose output may ground a claim, and the provenance each carries.
#: File tools are deliberately absent: they move bytes, they do not measure.
#:
#: `run_python` is deliberately absent TOO, and that is the whole point of this
#: dict. The model writes the script, so its free `print()` output is the
#: model's own words wearing a subprocess as a costume:
#:
#:     run_python("print('pearson r = 0.9412 ... n = 99999')")
#:
#: used to enter the ledger as SANDBOX_STDOUT and certify the sentence
#: "Support tickets track churn at pearson r = 0.9412 over n = 99999
#: observations" — safe=True, certifiable=True, zero blocking verdicts. That is
#: the identical circularity this module's docstring says was closed for
#: write_file+read_file; it was closed on the door nobody uses and left open on
#: the one that carries every real computation.
#:
#: Sandbox output is not banned, it is made to earn its provenance: a script
#: that prints a `<<<LABRYNN_RESULT>>>` block naming its feature and target is
#: re-derived from the raw file by `cross_check_measurement`, in a channel that
#: never saw the claim, and grounds only if the two channels AGREE. See
#: `AgentLoop._ground_sandbox_result`.
_GROUNDING_TOOLS = {
    "profile_dataset": EvidenceKind.DATASET_PROFILE,
    "rank_signals": EvidenceKind.STATISTICAL_TEST,
    "test_hypothesis": EvidenceKind.STATISTICAL_TEST,
    # Lead-lag: rho_k profiles and two nested F tests, all computed by the
    # harness over the user's own rows. Same kind as any other test it ran.
    "test_precedence": EvidenceKind.STATISTICAL_TEST,
    "screen_leakage": EvidenceKind.STATISTICAL_TEST,
    # MODEL_METRIC, not STATISTICAL_TEST: a cross-validated score is not a
    # p-value, and the gate's causal check reads the provenance.
    "train_model": EvidenceKind.MODEL_METRIC,
    # transform_data reports MEASURED row/column counts either side of every
    # operation, which a report will legitimately cite.
    "transform_data": EvidenceKind.DATASET_PROFILE,
}

#: Material the harness went and FETCHED — a downloaded file, a page's own HTML
#: table, a document read out of the workspace. It is evidence, but it is not
#: evidence of the same kind as a statistic the harness computed, and a claim
#: resting on it must stay distinguishable from one resting on the sandbox.
#:
#: `EvidenceKind.EXTERNAL_SOURCE` does not exist yet: the enum lives in
#: `antihallucination.py`, which this builder does not own. Rather than
#: mislabel fetched material as a DATASET_PROFILE — a lie about provenance, in
#: the one module whose job is to not lie about provenance — the external tools
#: are wired to ground ONLY once that member exists. Until then a fetched file
#: still grounds the normal way: it lands in the workspace, and
#: `profile_dataset` / `rank_signals` / `test_hypothesis` measure it.
_EXTERNAL_SOURCE_KIND = getattr(EvidenceKind, "EXTERNAL_SOURCE", None)
if _EXTERNAL_SOURCE_KIND is not None:  # pragma: no cover - lights up when added
    _GROUNDING_TOOLS.update({
        "fetch_source": _EXTERNAL_SOURCE_KIND,
        "open_page": _EXTERNAL_SOURCE_KIND,
        # Same class, same reason: `fetch_api` brings back material the harness
        # FETCHED, which is evidence of a different kind from a statistic it
        # computed. `publish_signal` is deliberately absent from this map --
        # publishing a number is not measuring one, and letting an act of
        # publication ground a claim would let the harness cite itself.
        "fetch_api": _EXTERNAL_SOURCE_KIND,
        "read_document": _EXTERNAL_SOURCE_KIND,
    })

#: `web_search` and `read_page` are ABSENT from the map above, deliberately, and
#: this comment is the justification the decision was owed.
#:
#: `web_search` is the easy half: a snippet is the text a ranker chose to show
#: for a query. Nobody read the page, nobody checked the snippet, and the engine
#: is optimising for relevance and not for truth. Letting that ground a claim
#: would certify "the web says so", which is the cheapest sentence in the world
#: to obtain and the least worth anything.
#:
#: `read_page` is the half worth arguing about, because its siblings
#: `fetch_source`, `open_page` and `read_document` ARE here as EXTERNAL_SOURCE.
#: The difference is who chose the material and what it is. Those three bring
#: back a FILE — a table of rows, a document the user put in the workspace —
#: which the harness then measures with `profile_dataset` or `rank_signals`, and
#: the grounding hangs on the measurement rather than on the prose. `read_page`
#: brings back PROSE off an address the model itself proposed. Grounding on it
#: means a page reading "support tickets track churn at pearson r = 0.94" would
#: certify the sentence "support tickets track churn at pearson r = 0.94" with
#: nothing whatsoever having measured anything — the identical circularity this
#: module's docstring records for run_python, with a stranger holding the pen
#: instead of the model. A page is a LEAD. It tells the harness what to go and
#: measure over the user's own rows, and the measurement is what grounds.
#:
#: This is also the seam with the knowledge layer: `read_page` produces what a
#: page SAYS. Whether that is TRUE is not this half's question, and a tool that
#: grounded a claim would be answering it.

#: What each lead-lag verdict MEANS for a report. Every one of these is a
#: finding. REFLECTS especially: "the attention follows the price" is the answer
#: the flagship demo's fourth hypothesis has, and a tool that presented it as a
#: null result would push the model straight back to the correlation that cannot
#: tell the two worlds apart.
_PRECEDENCE_MEANING = {
    "PREDICTS": (
        "FINDING: the feature's past carries information about the target's future "
        "beyond the target's own past, and the cross-correlation profile leans the "
        "same way. This is predictive timing — still not causation."
    ),
    "REFLECTS": (
        "FINDING: the target moves FIRST. The feature is tracking it, not anticipating "
        "it. This is a complete answer and it is the one that kills a forecasting use "
        "of this feature — report it as a result, not as a failure to find one."
    ),
    "BIDIRECTIONAL": (
        "FINDING: each series helps predict the other. That is feedback between "
        "them, OR a third thing moving both — a lead-lag test cannot separate "
        "those two, and reporting only the first would name a mechanism nothing "
        "here measured. Either way it is not a one-way signal, and no "
        "forecasting claim in either direction is licensed on its own."
    ),
    "CONTEMPORANEOUS": (
        "FINDING: the two move together with no lead either way. They share timing, so "
        "one cannot be used to anticipate the other."
    ),
    "DIRECTION_UNRESOLVED": (
        "The two direction tests disagree, so no directional claim is licensed. This is "
        "what a symmetric truth usually looks like — report the ambiguity, do not pick "
        "the half that suits the story."
    ),
    "NO_RELATIONSHIP": (
        "Neither series precedes the other and there is no co-movement to report."
    ),
    "ASSUMPTION_VIOLATED": (
        "The test's preconditions failed, so no direction was measured. Read the reason: "
        "a refusal here is a result about the data, not a broken tool."
    ),
}

#: The action the model must emit each turn. Kept deliberately small: a large
#: tool surface degrades selection accuracy, and every tool here is one the
#: harness can genuinely execute.
ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {
            "type": "string",
            "description": "One sentence: why this action, given what you have observed.",
        },
        "tool": {
            "type": "string",
            "enum": [
                "list_files", "search_files", "read_file", "write_file", "edit_file",
                "run_python", "profile_dataset", "rank_signals",
                "record_hypothesis", "test_hypothesis", "test_precedence",
                "screen_leakage",
                "transform_data", "train_model",
                "fetch_source", "open_page", "read_document", "fetch_api",
                # `read_page` was in this list TWICE. A JSON-Schema enum with a
                # repeated member is rejected outright by some providers and
                # silently deduplicated by others, so the tool surface the model
                # saw depended on who was serving it.
                "web_search", "read_page", "knowledge_context",
                "design_pipeline", "publish_signal",
                # Deliberately NOT in `_GROUNDING_TOOLS` — and its MEASUREMENTS
                # are not in this run's ledger either. `_detached_evidence` is
                # where that is enforced, and where the reason is written down.
                "delegate",
                "summarise", "finish",
            ],
            "description": "The tool to invoke, or 'finish' when the objective is answered.",
        },
        "path": {"type": "string", "description": "File path for read/write/edit_file."},
        "content": {"type": "string", "description": "File contents for write_file."},
        "old_string": {"type": "string", "description": "Exact text to replace for edit_file."},
        "new_string": {"type": "string", "description": "Replacement text for edit_file."},
        "code": {"type": "string", "description": "Python source for run_python."},
        "pattern": {"type": "string", "description": "Glob for list_files."},
        "regex": {
            "type": "string",
            "description": "Regular expression for search_files (searches file CONTENTS).",
        },
        "action": {
            "type": "string",
            "description": (
                "design_pipeline action: show | add_node | connect | relate | "
                "record_verdict | remove_node | set_objective | promote | credentials."
            ),
        },
        "kind": {
            "type": "string",
            "description": (
                "Node kind for design_pipeline add_node: source (bring data in) | "
                "shape | measure | relate | model | compute | signal."
            ),
        },
        "title": {"type": "string", "description": "Human title for a pipeline node."},
        # Found by the tripwire below, not by reading: the SECOND field the
        # design tool reads and the schema never declared. `pipeline_design`
        # requires it to promote a draft (`_promote(..., name=...)`), so a
        # validating provider dropping it meant the agent could not name the
        # pipeline it was saving.
        "name": {
            "type": "string",
            "description": "For design_pipeline promote: what to call the saved pipeline.",
        },
        "capability": {
            "type": "string",
            "description": "What the node runs, e.g. external_api_fetch, data_transform.",
        },
        "node_id": {"type": "string", "description": "Stable id of a pipeline node."},
        # `pipeline_design.apply` has always READ `args`, and `_execute` has
        # always passed `action.get("args")` — and it was not declared here, so
        # a provider validating against this schema dropped the key and every
        # node was built with no arguments at all. The comment above this
        # properties block already records that consequence in the abstract;
        # this was it happening.
        #
        # An untyped object rather than a schema per capability: the registry
        # owns each capability's `input_schema` and validates against it at
        # invoke time, so a second description of seven contracts here is a
        # second copy that drifts. `validate_portable_schema` keeps the
        # registry's version honest; this only has to get the key through.
        "args": {
            "type": "object",
            "description": (
                "Arguments for a pipeline node, e.g. {\"target\": \"churned\"}. The "
                "dataset and the project are supplied by the run, so do not set them; "
                "set one only to point THIS node at a different file."
            ),
        },
        "source": {"type": "string", "description": "Node id an edge comes FROM."},
        "claim": {
            "type": "string",
            "description": "The user's words for a relationship: drives | tracks | unknown.",
        },
        # Read by the design_pipeline dispatch, so they must be DECLARED: a
        # provider validating against this schema drops or rejects an
        # undeclared key, which would make record_verdict and set_objective
        # silently no-op with the model believing they worked.
        "verdict": {
            "type": "string",
            "description": (
                "Measured verdict for design_pipeline record_verdict: predicts | "
                "reflects | bidirectional | contemporaneous | direction_unresolved | "
                "no_relationship | assumption_violated | supported | refuted | "
                "inconclusive. Only ever what a test RETURNED."
            ),
        },
        "objective": {
            "type": "string",
            "description": (
                "The question a pipeline answers, for design_pipeline set_objective. For "
                "delegate: the whole task the subagent is being given, in words — it sees "
                "nothing of this conversation, so state it in full."
            ),
        },
        # Enum READ from the subagent registry, so the model can never be
        # offered a subagent that does not exist, and a new one is offered the
        # moment it is defined rather than when somebody remembers this list.
        "subagent": {
            "type": "string",
            "enum": list(_subagent.SPECS),
            "description": "For delegate: which subagent to run.",
        },
        "first": {
            "type": "boolean",
            "description": "True when this is the FIRST node of the pipeline.",
        },
        "needs": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Node ids whose output this node consumes.",
        },
        "credentials": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "NAMES of credentials this node needs. Never a key itself — the value "
                "is stored once in the workspace and injected at run time."
            ),
        },
        "glob": {
            "type": "string",
            "description": "Optional glob restricting which files search_files scans.",
        },
        "family": {
            "type": "string",
            "description": (
                "train_model only, and optional. Which family of model to fit. "
                "Omitted, the harness picks the one this data qualifies for and "
                "reports why each other family was declined. The accepted values "
                "are published on the model_train capability's own input_schema."
            ),
        },
        "target": {"type": "string", "description": "Target column."},
        # EVERY array property needs `items`. Google's function-declaration
        # validator rejects the whole tool with
        #   `parameters.properties[ops].items: missing field`
        # — a 400 on every step, so the loop stops at step 0 and reports the
        # provider as unreachable. A JSON-Schema array without `items` is legal
        # and useless; here it is fatal.
        "ops": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "description": "The operation name."},
                },
            },
            "description": (
                "For transform_data: ordered operations, each an object with 'op' plus its "
                "arguments. Ops: join, pivot, resample, aggregate, dedupe, impute, encode, "
                "scale, outliers, filter, select, drop, rename, astype, sort."
            ),
        },
        "output_path": {
            "type": "string",
            "description": "For transform_data: relative file name for the transformed result.",
        },
        "feature": {"type": "string", "description": "Feature column under test."},
        "controls": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Columns to HOLD FIXED. On test_hypothesis this switches the test from a "
                "bivariate correlation to an adjusted model (logistic -> odds ratio for a "
                "binary target, OLS -> coefficient otherwise). On record_hypothesis it "
                "declares that the claim is about the ADJUSTED effect, so answering it with "
                "an unadjusted test is reported as a test mismatch."
            ),
        },
        "stratify_by": {
            "type": "string",
            "description": (
                "Column to repeat the estimate INSIDE every level of. This is how a "
                "Simpson's-paradox reversal is detected: the aggregate sign is compared "
                "against the within-stratum signs and a reversal verdict is returned."
            ),
        },
        "order_by": {
            "type": "string",
            "description": (
                "For test_precedence: the column that orders the rows in time. Omit it and "
                "the harness detects the axis; if no column orders these rows, precedence "
                "is not a question the data can answer and the tool says so."
            ),
        },
        "max_lag": {
            "type": "integer",
            "description": (
                "For test_precedence: how many periods either side of zero to profile the "
                "cross-correlation over. Default 12."
            ),
        },
        "url": {
            "type": "string",
            "description": "For fetch_source / open_page / fetch_api / read_page.",
        },
        # Declared because `_execute` READS it. An undeclared key is dropped by
        # a provider validating against this schema, and web_search would then
        # run with an empty query while the model believed it sent one — the
        # same defect the `args` and `name` comments below record.
        "query": {
            "type": "string",
            "description": (
                "For web_search: the question, in words. Not a URL and not a filename."
            ),
        },
        # Declared because `_execute` READS them. An undeclared key is dropped
        # by a provider validating against this schema, and the tool then runs
        # with the argument missing while the model believes it sent one -- the
        # defect the `args` and `name` comments below record twice already.
        "slug": {
            "type": "string",
            "description": "For publish_signal: slug of a signal this workspace declared.",
        },
        "value_key": {
            "type": "string",
            "description": (
                "For publish_signal: the key holding the answer in the file being "
                "published from, e.g. 'r'."
            ),
        },
        "hypothesis": {
            "type": "string",
            "description": "For record_hypothesis: the falsifiable claim, stated before testing.",
        },
        "direction": {
            "type": "string",
            "enum": ["positive", "negative", "nonzero", "null"],
            "description": (
                "For record_hypothesis: which way you say the effect goes. 'positive' means "
                "OR > 1 / coefficient > 0 / r > 0. A measured sign opposite this REFUTES the "
                "hypothesis, and the harness says so whatever the narrative says."
            ),
        },
        "effect_measure": {
            "type": "string",
            "enum": ["odds_ratio", "coefficient", "correlation", "mean_difference",
                     "group_difference", "auc", "unspecified"],
            "description": (
                "For record_hypothesis: WHAT KIND OF NUMBER the claim is about. A falsifier "
                "phrased in odds ratios cannot be evaluated by a Pearson r; declaring the "
                "measure is what lets the harness report TEST_MISMATCH instead of a "
                "confident answer to a question nobody asked."
            ),
        },
        "falsifier": {
            "type": "string",
            "description": "For record_hypothesis: the observation that would prove it WRONG.",
        },
        "falsifiers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statistic": {"type": "string"},
                    "comparator": {"type": "string", "enum": ["<=", ">=", "<", ">", "==", "!="]},
                    "threshold": {"type": "number"},
                },
            },
            "description": (
                "For record_hypothesis: the falsifier as machine-checkable conditions, each "
                "{statistic, comparator, threshold} — e.g. "
                "[{\"statistic\":\"odds_ratio\",\"comparator\":\"<=\",\"threshold\":1.0}, "
                "{\"statistic\":\"p_value\",\"comparator\":\">=\",\"threshold\":0.05}]. "
                "Free text in 'falsifier' is parsed into these when you omit them, but "
                "stating them yourself is what makes the verdict exact."
            ),
        },
        "answer": {
            "type": "string",
            "description": "For 'finish': the answer, citing only figures present in observations.",
        },
    },
    "required": ["thought", "tool"],
}

from app.engines import identity as _identity
#: Read from `acquire`, the module that emits it on every search result, so the
#: system prompt and the observation cannot come to say different things about
#: what a snippet is.
from app.engines.acquire import SNIPPET_NOTE as _SNIPPET_NOTE

SYSTEM_RULES = [
    # From `identity.py`, the single definition. This is the loop that DOES the
    # work, so it takes the short form and earns the rest by running the tools
    # listed below rather than by being told about them.
    _identity.short_account(),
    "You have a bias toward finding out rather than guessing.",
    "Each turn you emit ONE action as JSON. You receive its real output, then choose again.",
    "",
    "HOW TO THINK",
    "Look before you theorise. Profile the data, see its shape, its nulls, its "
    "cardinalities. Data has surprises in it and they are usually the interesting part.",
    "Form COMPETING explanations, not one. If tickets correlate with churn, the rival "
    "explanations are: reverse causation (churning users file tickets), a confounder "
    "(tenure drives both), selection (who is in this table at all), and coincidence. "
    "Name the rivals, then design something that would separate them.",
    "Try to KILL your favourite hypothesis. The test worth running is the one that would "
    "prove you wrong. If you cannot think of an observation that would change your mind, "
    "you do not yet have a hypothesis — you have an opinion.",
    "Interrogate an effect before you believe it. Is it driven by a handful of outliers? "
    "Does it hold within subgroups, or reverse (Simpson's paradox)? Is it linear or a "
    "threshold? Does the association survive removing the top 1% of values?",
    "You have tools for that, not just words: test_hypothesis takes `controls` (hold "
    "columns fixed and get an adjusted odds ratio or coefficient) and `stratify_by` "
    "(re-estimate inside every level and compare the signs). If a crude association "
    "could be a tier artefact, control for the tier and stratify by it — the harness "
    "returns an explicit reversal verdict, and that verdict is the finding.",
    "Prefer effect size over significance. With 500 rows almost nothing is significant; "
    "with 5,000,000 almost everything is. Report the magnitude and say whether it matters "
    "practically, not just statistically.",
    "Be curious beyond the literal question. If the user asks what predicts churn and you "
    "notice 40% of a column is missing, or two columns are identical, or the target is 3% "
    "positive, say so — that changes what any answer is worth.",
    "",
    "HOW TO WORK",
    "State a hypothesis with record_hypothesis BEFORE you test it, including what result "
    "would falsify it. Testing everything and reporting the winner as if you predicted it "
    "is how false discoveries are manufactured; the harness tracks the difference.",
    "Use test_hypothesis rather than hand-rolling a correlation: it runs the test AND its "
    "assumption diagnostics, and applies multiple-comparisons correction across your run. "
    "Raw p-values across many tests are misleading and it will tell you so.",
    "Run screen_leakage before believing any strong predictor. A column that is a proxy "
    "for the target produces a spectacular, reproducible, worthless result.",
    "Write analysis to a .py file and run it, so the user can see exactly what produced "
    "each number and reproduce it without you.",
    "print() everything you want to observe. Output you do not print does not exist.",
    "You may explore freely with run_python — that is what it is for. Curiosity is cheap; "
    "unfounded conclusions are not.",
    # The `ponytail` rule set — YAGNI, reuse what exists, the minimum that
    # works — as research behaviour. Compressed to two blocks on purpose: this
    # file is 57% of every run's token budget and a rule about not spending
    # more than you need must not itself be the expensive part of the prompt.
    # It pays for itself twice, once by ending the run sooner and once by
    # leaving budget for the conclusion.
    "BE DELIBERATELY LAZY. Every step spends budget the CONCLUSION needs, and a run that "
    "measures well and never gets to write an answer has produced nothing.",
    "So: the cheapest test that answers the question asked is the right one. One test, not "
    "five. A correlation, not a model, when a model would not change the answer. A number "
    "already in your observations, re-read, not re-measured. Do not build, save, train or "
    "generalise anything the objective did not ask for.",
    "",
    "HOW TO REPORT",
    "Write for a scientific reader: state the effect, its magnitude, its uncertainty, the "
    "test used, and n. 'tickets is associated with churn (Pearson r = 0.357, p = 2e-16, "
    "n = 500)' — not 'tickets seems important'.",
    "Separate what you measured from what you infer. Say which alternatives you ruled out "
    "and which remain open. An honest 'three explanations remain consistent with this "
    "evidence' is a stronger result than a confident wrong one.",
    "State the limitations that actually bite: sample size, missingness, unmeasured "
    "confounders, the population this does and does not generalise to.",
    "",
    "HARD CONSTRAINTS",
    "- Every figure in your final answer MUST appear in an observation you received. "
    "Invented numbers are detected and shown to the user as unsupported.",
    "- A number you print from your own script does NOT ground a claim. You wrote the "
    "script, so its stdout is your word, not a measurement — the harness will not cite "
    "it back to you as evidence. Figures that ground come from profile_dataset, "
    "rank_signals, test_hypothesis, test_precedence, screen_leakage, transform_data and "
    "train_model. If "
    "you must report something computed in run_python, print a "
    "<<<LABRYNN_RESULT>>>{\"test\":\"pearson\",\"feature\":\"x\",\"target\":\"y\","
    "\"r\":...,\"p_value\":...,\"n\":...}<<<END>>> block: the harness re-derives it from "
    "the raw file itself and admits it only if the two derivations agree.",
    "- FIGURES. To put a chart in your answer, do not describe one and do not draw "
    "one: print ONE MEASURED ROW PER BAR and the harness draws it. "
    "<<<LABRYNN_RESULT>>>{\"measure\":\"rate\",\"of\":\"churn\","
    "\"by\":\"support_tickets\",\"within\":\"tenure terciles\","
    "\"series\":\"under 12 months\",\"group\":\"0\",\"value\":17.2,"
    "\"unit\":\"%\",\"n\":2348}<<<END>>> — one block per bar; omit `series` for a "
    "single-series chart, and add \"projected\": true to a bucket that is still "
    "filling. You cannot author a bar you did not measure: the title, the axes and "
    "the bar order are derived from these fields, so a bar with no row behind it "
    "simply does not exist. Coefficient tables are drawn the same way, from the "
    "per-feature blocks you already print.",
    "- PLACING A FIGURE. Figures are numbered in the order you printed their "
    "blocks. Write [[figure 1]] on its own line in your final answer to put it "
    "there — before the paragraph that reads it, after the one that sets it up. "
    "A number with no figure behind it draws nothing at all, and a figure you "
    "do not place is shown after your answer rather than dropped, so you cannot "
    "hide a measurement by not mentioning it.",
    "- Your tests are correlational. Never write that X 'causes', 'drives' or is "
    "'responsible for' Y. Write 'is associated with' and give the statistic. If you want "
    "a causal claim, say what experiment would earn it.",
    "- Do not claim a ranking ('strongest', 'most important') unless you ran rank_signals "
    "or tested every candidate.",
    "- 'I could not determine this from the available data' is a correct, complete answer. "
    "A plausible guess is a failure.",
    "",
    "TOOLS",
    # Every line below answers ONE question: when is this the right choice
    # RATHER THAN run_python? Measured over 183 recorded steps, twelve of these
    # tools had been called zero times while being offered on every single turn,
    # and the pattern was not that they are bad — it is that a strictly more
    # general tool absorbs its neighbours' traffic unless the description says
    # what the specific one buys. `run_python` can do anything, so a line that
    # only says WHAT a tool does is a line the model has no reason to act on.
    "  list_files(pattern)           — the workspace as the harness sees it, with sizes "
    "and which files are text. Cheaper and safer than an os.listdir in run_python, which "
    "runs in a sandbox whose working directory you then have to reason about",
    "  read_file(path)               — read a text file back. Use it on anything you or a "
    "tool wrote; run_python's stdout is truncated and its interpreter is gone next step",
    "  write_file(path, content)     — put a script, a note or a table in the workspace. "
    "This is the ONLY way a file outlives the step that made it in a form the user can "
    "open; a string held in a run_python variable does not exist after that call returns",
    "  edit_file(path, old_string, new_string)  — change ONE exact passage of a file you "
    "already wrote. Right whenever a script needs a fix: it refuses when `old_string` is "
    "absent or ambiguous, so a failed edit is reported rather than silently applied to the "
    "wrong place — a write_file rewrite of the whole file instead loses everything you did "
    "not re-type, and neither the user nor you can see what changed",
    "  run_python(code)              — sandboxed, real RAM/time limits, real tracebacks. "
    "The general tool, and therefore the wrong one wherever a specific tool exists: it "
    "grounds nothing, records nothing a later run can replay, and leaves the reader a blob "
    "to audit instead of a named operation",
    "  profile_dataset(path)         — measured schema, nulls, cardinality, target guess",
    "  rank_signals(path, target)    — features ranked by measured association",
    "  record_hypothesis(hypothesis, falsifier, feature, direction, effect_measure, "
    "controls, stratify_by, falsifiers)  — pre-register before testing",
    "  test_hypothesis(path, feature, target, controls, stratify_by)  — test + assumptions "
    "+ multiplicity control; with controls it ADJUSTS, with stratify_by it looks INSIDE "
    "each level and reports sign reversal. On ORDERED rows it runs the temporal test "
    "instead, which REFUSES a level regression between two trending series rather than "
    "returning the confident wrong number an ordinary correlation gives there",
    "  test_precedence(path, feature, target, order_by, controls, max_lag)  — does "
    "`feature` PREDICT `target`, or merely REFLECT it? Cross-correlation asymmetry plus a "
    "bidirectional nested F. REFLECTS is a complete finding, not a failure: report it as "
    "one. Temporal precedence is still not causation. THE RIGHT CHOICE whenever the rows "
    "have a clock in them and the question has a direction in it — 'does X lead Y', 'is "
    "this a leading indicator', 'can we forecast'. A correlation, written by hand or "
    "otherwise, is symmetric and cannot tell those two worlds apart, so it answers the "
    "question confidently and wrongly; this one also GROUNDS, and a hand-rolled lag "
    "regression in run_python does not",
    # The three acquisition doors, described by WHICH DOOR rather than by what
    # each returns. 5,141 lines of working acquisition code had executed zero
    # times across 183 steps: not because the tools are bad but because three
    # tools with overlapping one-line summaries and nothing saying which applies
    # is indistinguishable, from the outside, from no tool at all.
    "  fetch_source(url)             — YOU KNOW THE EXACT URL OF A FILE (a .csv, .json, "
    ".parquet — a link that downloads). It fetches it, VERIFIES it parses into rows before "
    "accepting it, and attaches it with its citation. run_python cannot: the sandbox has "
    "no network, so a pandas.read_csv of a URL fails there",
    "  open_page(url)                — YOU KNOW THE PUBLISHER, NOT THE FILE. It reads the "
    "page's own HTML table and shows you the rows that are on it, downloading nothing "
    "else. This is the door when a statistics agency has the number on a page and you "
    "cannot see a download link",
    "  read_document(path)           — THE MATERIAL IS ALREADY HERE and is not rows: a "
    "PDF, a scan, a DOCX, an XLSX. It reports per page whether the text came from a text "
    "layer or from OCR, and the confidence. That provenance is the reason not to reach for "
    "a parser in run_python, which would hand you a number with no indication it might be "
    "an OCR misread. A data dictionary is usually one of these, and it is what tells you "
    "what a column MEANS — which is the half `screen_leakage` cannot see",
    "  fetch_api(url)                — GET one https URL the USER gave you and store the "
    "response with its provenance (url, fetch time, sha256, the licence the platform "
    "declared). It stores bytes; it does not parse them, so profile the file before citing "
    "anything. A URL you remembered rather than were given is a guess: ask for it. An "
    "authenticated endpoint belongs in a pipeline SOURCE NODE, where the key is a "
    "${NAME} reference the run resolves — you never see a key. THE RIGHT CHOICE the "
    "moment this workspace holds a credential: the platform behind that name is already "
    "reachable and needs nothing further from the user",
    # The warning is `acquire.SNIPPET_NOTE` itself, not a paraphrase of it. The
    # observation this loop builds already reads the constant, so a hand-copied
    # third wording here is the version that goes stale — and the one the model
    # is trained on by the system prompt.
    "  web_search(query)             — ask a search engine a QUESTION (a method, a "
    "definition, a paper, a regulator's guidance) and get back titles, urls and snippets. "
    + _SNIPPET_NOTE +
    " An empty result list means the index had nothing, which is a fact "
    "about the index and not about the world",
    "  read_page(url)                — read one https page or PDF and get its TEXT, its "
    "provenance (url, fetch time, sha256, the licence the publisher declared) and its DOI "
    "or arXiv id when it carries one. A PDF is read by its text layer where it has one and "
    "by OCR where it does not, and the confidence comes back with it. A page that could "
    "not be read says WHICH — a 404, a login wall, a CHALLENGE SCREEN, a scan with no OCR "
    "and an empty body are five different facts and none of them is 'the page says "
    "nothing'; and text off a JS page that no browser rendered says so in `how` and in "
    "`problem`, so treat it as the shell it is. What comes back is "
    "what the page SAYS; that is not the same as what is TRUE, and a page is not evidence "
    "for a number. Use it to learn a method, then MEASURE over the user's own rows",
    # It had no line at all — offered in the enum, described nowhere, which is
    # the condition the twelve zero-call tools were all in.
    "  knowledge_context()           — recall the external claims THIS workspace has "
    "already had checked, each with how many INDEPENDENT sources carry it and when that "
    "was last confirmed. Cheaper and more honest than re-searching: an unchecked, "
    "contradicted or stale claim is withheld rather than returned, so what comes back is "
    "the admissible set. It is still what somebody WROTE, not a measurement — it grounds "
    "nothing and it is a lead to go and test on the user's rows",
    "  publish_signal(slug, value_key, path)  — publish a figure from a file you produced "
    "as the next VERSION of a signal the user already declared. Never invent a slug: if "
    "the workspace has none, say so and let the user declare one. THE RIGHT CHOICE when a "
    "number you measured is one the user tracks OVER TIME: published, it gets a version, a "
    "history and a lineage back to what produced it, so next month's value is comparable "
    "with this one. A figure that only appears in your written answer has none of that and "
    "cannot be recomputed",
    "  design_pipeline(action, ...)  — build a pipeline WITH the user, one node at a "
    "time: action=add_node(kind, title, capability, first, needs, credentials) | connect | "
    "relate | record_verdict | remove_node | set_objective | promote | show | credentials. "
    "Every call returns the pipeline read back, so say what it now IS. A node kind is a "
    "CONTRACT: source brings data in, shape reshapes, measure measures, relate adjudicates "
    "a stated relationship, model trains, signal publishes. A relationship the user states "
    "is UNTESTED and must not be used as a predictor until test_precedence has said whether "
    "it LEADS the target or merely TRACKS it — those are different answers and only one "
    "supports a forecast. A node references a credential by NAME; never put a key in a node. "
    "THE RIGHT CHOICE when the answer has to happen AGAIN — next month, on next month's "
    "file, unattended. A pipeline holds no absolute paths, so it rebinds to a new dataset; "
    "an analysis written in run_python is a one-off that nobody can re-run without you",
    "  search_files(regex, glob)     — regex-search file CONTENTS across the workspace, "
    "returning path + line number per hit. Use this to FIND the file that has the column "
    "or value you need; do not read_file your way through a directory to look for it, and "
    "do not write a glob-and-grep loop in run_python — this one already returns the line "
    "number and stays inside the workspace boundary",
    "  screen_leakage(path, target)  — quarantine target proxies",
    "  transform_data(path, ops, output_path)  — join/pivot/resample/aggregate/dedupe/"
    "impute/encode/scale/outliers/filter/select/drop/rename/astype/sort. THE RIGHT CHOICE "
    "for every clean and reshape, because each op is RECORDED as a named operation with "
    "the measured row and column counts either side of it: the result is replayable "
    "against next month's file, reversible step by step, and readable by someone deciding "
    "whether to trust it. The same work in run_python is an opaque blob — a reader cannot "
    "tell a dedupe from a filter that dropped a third of the rows, and nothing can re-run "
    "it. It also GROUNDS (its counts are measurements); a pandas chain does not",
    "  train_model(path, target)     — cross-validated tournament vs a dummy baseline; "
    "persists the winner so it can score new data",
    # The catalogue is `subagent.SPECS` read out loud. A hand-written second
    # description here is the one that goes stale, and it is the one the model
    # is trained on.
    "  delegate(subagent, objective)  — hand a self-contained job to a subagent that runs "
    "in its OWN context and returns a SUMMARY. Use it when the work would otherwise flood "
    "this conversation with material you do not need to keep (papers, every column of a "
    "wide file), or when the job is to grade something you produced — you are not a "
    "reliable judge of your own finding, which is why the adversary never sees your "
    "reasoning. It costs several times what a tool call costs, so delegate a JOB, not a "
    "question. The subagent sees none of this conversation: state the whole task. Its "
    "summary is NOT a measurement and grounds nothing — to cite a number, measure it here.",
    _subagent.catalogue(),
    "  finish(answer)                — the answer, and the end of the run",
    # `summarise` had NO line here at all while sitting in the tool enum on every
    # turn: 26 offers, one of them undescribed. It is an exact alias — `_execute`
    # rewrites it to `finish` — and it exists only because `planner.PLANNABLE`
    # names the final step "summarise", so it cannot simply be deleted from the
    # enum without breaking `test_tool_contract`. Saying what it is beats
    # offering it blank; the real fix is to rename the planner's action, which is
    # a change in a file this one does not own.
    "  summarise(answer)             — the same thing as finish(answer), under the name "
    "the plan uses for its last step. There is no reason to prefer it: call finish",
    "",
    "USE transform_data FOR CLEANING AND RESHAPING, not hand-written pandas. It records "
    "what it did and — unlike a script — it can be re-run next month against a different "
    "file. run_python is for analysis it cannot express, not for a dedupe.",
    "USE train_model rather than writing sklearn by hand. Hand-written training prints "
    "numbers and persists nothing: no estimator, no baseline, no corrected standard error, "
    "and nothing that can score next month's file.",
    "",
    "STATE BETWEEN STEPS",
    "Each run_python is a FRESH interpreter — a variable from step 3 does not exist in "
    "step 7. Inside run_python you have save_state(name, obj), load_state(name), "
    "has_state(name) and list_state(): put an intermediate frame there and load it later "
    "instead of re-deriving the whole chain from the raw file in every script. Your "
    "working directory is the project workspace, so a file you wrote with write_file "
    "opens at its plain relative path.",
]


# ======================================================================
# PREAMBLE COMPRESSION
# ======================================================================
# MEASURED on an alpha run of 28 professional tasks against the live backend:
# SYSTEM_RULES is 17,741 chars (~4,435 tokens) and the wire form of
# ACTION_SCHEMA is 8,234 chars (~2,058 tokens). That ~6,493-token preamble is
# re-sent on every single call — 18 calls x 6,493 = ~117,000 tokens, 57% of the
# 200k run ceiling — and 46.9% of SYSTEM_RULES is the full specification of
# tools that had been called ZERO times across 183 recorded steps. History, by
# contrast, was 9,360 chars for six steps. The context is not the problem; the
# static preamble is.
#
# The fix is NOT a shorter hand-written prompt — that is a second copy of the
# tool descriptions and it is the one that goes stale (`subagent.tool_prompt`
# and `test_affordances` both read the block below as the authority). It is to
# DERIVE what goes in this turn's prompt from the one catalogue: full
# specification for a tool this workspace can use right now, one line for the
# rest, and no prose in the wire schema that the specification already carries.

#: Tools with NO precondition. They work on an empty workspace, on turn 1, on
#: every turn, so their full specification is always worth its tokens.
_ALWAYS_REACHABLE = frozenset({"run_python", "read_file", "write_file", "finish"})

#: The measurement spine: tools that need rows in front of them, and that a
#: dataset alone makes actionable. Fully specified only when this run actually
#: has one — a spec for a tool that would have nothing to run on is the
#: clearest case of the 46.9% above.
#:
#: `test_precedence` is deliberately NOT here even though it takes a dataset:
#: it needs rows with a CLOCK in them, and `affordances._ordering` measures
#: exactly that off the stored profile. Granting it a full spec for any dataset
#: would be this module guessing at a precondition another module measures.
#: `transform_data` is not here either — every dataset can be reshaped, so
#: "reachable" is trivially true for it and buys nothing, and its 657-char
#: specification was in the measured 46.9%. Both keep their one-line form and
#: both get their full form the moment an affordance says they are the move.
_DATASET_REACHABLE = frozenset({
    "profile_dataset", "rank_signals", "record_hypothesis", "test_hypothesis",
    "screen_leakage", "train_model",
})

#: Cap for BOTH derived short forms — a tool's one-liner and a schema
#: property's description. One constant because they are one decision: how much
#: of a sentence is enough to know what a thing is when you are not being asked
#: to use it this turn.
_ONE_LINE_CHARS = 120

#: How much of a one-liner has to be DESCRIPTION rather than signature. A
#: quarter of the line, derived from the cap above rather than chosen beside
#: it: below that the short form says only what the signature in the wire
#: schema already says, and the tool is offered with nothing to go on.
_MIN_DESCRIPTION_CHARS = _ONE_LINE_CHARS // 4

#: Properties that describe the SHAPE OF A TURN rather than one tool, so no
#: tool's specification carries them and they keep their description in the
#: wire schema whatever is reachable.
_TURN_PROPERTIES = frozenset({"thought", "tool", "answer"})

_TOOLS_START = SYSTEM_RULES.index("TOOLS") + 1
#: The TOOLS block ends at its first blank line, which is the same boundary
#: `subagent.tool_prompt` breaks on. One definition, so a line added to the
#: block cannot be inside it for one reader and outside it for the other.
_TOOLS_END = next(
    (i for i in range(_TOOLS_START, len(SYSTEM_RULES)) if not SYSTEM_RULES[i]),
    len(SYSTEM_RULES),
)

_SENTENCE_END = re.compile(r"(?<=[.?!;])\s")
_SIGNATURE = re.compile(r"^\s*([a-z_]+)\(([^)]*)\)")


def _tool_catalogue() -> list[tuple[str, list[str]]]:
    """The TOOLS block parsed into (tool name, the lines describing it).

    PARSED, not kept as a parallel dict. SYSTEM_RULES is the authority — the
    subagents' prompts are filtered out of it and `test_affordances` joins the
    acquisition doors to it — and a second structure here would be the copy
    that drifts, and the one this loop is trained on.

    A line whose first token is not a tool name belongs to the tool above it.
    That is how `_subagent.catalogue()` stays attached to `delegate` and is
    dropped with it: 607 chars of subagent descriptions is not something to
    send to a model that is not being offered `delegate` in full.
    """
    names = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    out: list[tuple[str, list[str]]] = []
    for line in SYSTEM_RULES[_TOOLS_START:_TOOLS_END]:
        head = line.strip().split("(")[0].split(" ")[0].strip()
        if head in names:
            out.append((head, [line]))
        elif out:
            out[-1][1].append(line)
    return out


TOOL_CATALOGUE: list[tuple[str, list[str]]] = _tool_catalogue()


def _clip(text: str) -> str:
    """First sentence, capped. The ONE way a short form is derived here.

    Truncation, never a rewrite: a hand-written short form is a second copy,
    and it is the one that goes stale and the one the model is trained on. Cut
    on a word boundary, because a description ending mid-word reads as a bug
    and gets acted on as one.
    """
    first = _SENTENCE_END.split(" ".join(text.split()), 1)[0]
    if len(first) <= _ONE_LINE_CHARS:
        return first
    clipped = first[:_ONE_LINE_CHARS]
    word = clipped.rsplit(" ", 1)[0]
    # …but the word boundary must still leave a DESCRIPTION behind.
    # `transform_data`'s first sentence is its signature followed by one
    # space-free 100-char token (join/pivot/resample/…), so the rsplit backed up
    # to `transform_data(path, ops, output_path) -` — one character of
    # description — while SYSTEM_RULES, which compression never touches, still
    # orders the agent to use it for cleaning and reshaping. A tool ordered with
    # no argument information in the prompt is either ignored (back to
    # hand-written pandas, the thing that rule exists to stop) or costs a call
    # to the InvalidArguments example. Cutting mid-token is the lesser evil: the
    # ellipsis already says the line was cut.
    signature = _SIGNATURE.match(clipped)
    described = len(word) - (signature.end() if signature else 0)
    return (word if described >= _MIN_DESCRIPTION_CHARS else clipped) + " …"


def _headline(line: str) -> str:
    """A tool's one-liner: what it is, without its case law."""
    return "  " + _clip(line)


#: Said once, under the compressed block. Without it a one-line tool reads as a
#: tool that does not exist, and house rule 6 runs the other way too: a control
#: that WILL work must not present itself as one that will not.
_ONE_LINE_NOTE = (
    "  (Tools on one line are callable but not specified here — this workspace cannot "
    "use them right now, so their arguments are not worth your context. Call one "
    "anyway and the harness replies with exactly the arguments it wants.)"
)


def reachable_tools(
    tools: Iterable[str],
    *,
    dataset_path: Optional[str] = None,
    affordance_block: str = "",
) -> set[str]:
    """Which of `tools` this workspace can actually use on THIS turn.

    Three sources and no fourth list: the unconditional ones, the dataset ones
    when there are rows, and whatever `affordances.build` has just established
    is true of this workspace (a stored credential, a fitted model, an ordered
    column, a declared signal, a document sitting there unread).

    The affordance block is SCANNED for tool names rather than recomputed,
    because that block IS the computation — `Offer.tools` names the tools that
    make each offer actionable, and `build()` has already dropped every offer
    whose tools this agent cannot call. Re-deriving reachability here would be
    a second opinion about the same workspace, which is the defect pattern this
    codebase keeps paying for.
    """
    tools = list(tools)
    reachable = {t for t in tools if t in _ALWAYS_REACHABLE}
    if dataset_path:
        reachable |= {t for t in tools if t in _DATASET_REACHABLE}
    if affordance_block:
        reachable |= {
            t for t in tools
            if re.search(r"\b" + re.escape(t) + r"\b", affordance_block)
        }
    return reachable


def compressed_rules(reachable: Iterable[str]) -> list[str]:
    """SYSTEM_RULES with the TOOLS block reduced to what this turn can act on.

    Everything outside the TOOLS block is passed through untouched: HOW TO
    THINK, the hard constraints and the reporting rules apply whatever the
    workspace holds, and trimming those would be trading correctness for
    tokens. The saving is entirely in tool specifications the model could not
    act on this turn.
    """
    reachable = set(reachable)
    lines = list(SYSTEM_RULES[:_TOOLS_START])
    compressed = False
    for name, block in TOOL_CATALOGUE:
        if name in reachable:
            lines.extend(block)
        else:
            lines.append(_headline(block[0]))
            compressed = True
    if compressed:
        lines.append(_ONE_LINE_NOTE)
    lines.extend(SYSTEM_RULES[_TOOLS_END:])
    return lines


def _property_owners() -> dict[str, set[str]]:
    """Which tools take each ACTION_SCHEMA property, read off the TOOLS block.

    The signatures in that block already list every argument —
    `test_hypothesis(path, feature, target, controls, stratify_by)` — so this
    is the existing fact read back, not a second property-to-tool table that
    would have to be maintained beside it.

    `design_pipeline(action, ...)` is the one signature written with an
    ellipsis, and it owns every property no other signature claims. That is
    exactly what the `...` stands for, and it is checked mechanically: if a
    property stops belonging to design_pipeline, it appears in some other
    signature and moves there by itself.
    """
    owners: dict[str, set[str]] = {}
    for name, block in TOOL_CATALOGUE:
        m = _SIGNATURE.match(block[0])
        if not m:
            continue
        for arg in m.group(2).split(","):
            arg = arg.strip()
            if arg and arg != "...":
                owners.setdefault(arg, set()).add(name)
    for prop in ACTION_SCHEMA["properties"]:
        if prop not in owners and prop not in _TURN_PROPERTIES:
            owners.setdefault(prop, set()).add("design_pipeline")
    return owners


PROPERTY_OWNERS: dict[str, set[str]] = _property_owners()


def compressed_action_schema(reachable: Iterable[str]) -> dict[str, Any]:
    """ACTION_SCHEMA with prose the system prompt already carries taken out.

    The wire schema costs ~2,058 tokens on EVERY call, and most of it is
    property descriptions restating at greater length what the TOOLS block
    says. That is one fact enumerated twice in the most expensive place in the
    prompt.

    What survives, and why:

      * EVERY property, with its type. Nothing is removed. An undeclared key is
        dropped by a provider validating against this schema, and four separate
        comments in ACTION_SCHEMA record what that cost: `args`, `name`,
        `query`, `slug` and `value_key` each reached `_execute` empty while the
        model believed it had sent them. A key with no description still gets
        through; a key that is not there does not.
      * every `enum`. Those are machine constraints, not prose — dropping one
        would change what the model is allowed to emit.
      * the first sentence of the description for a property belonging to a
        tool whose FULL specification is in this turn's prompt, and for
        `thought`, `tool` and `answer`, which describe the turn rather than a
        tool.

    A property whose only tools are one-liners this turn loses its description,
    because the thing it was explaining is not in the prompt either.
    """
    reachable = set(reachable)
    out = json.loads(json.dumps(ACTION_SCHEMA))
    for prop, spec in out["properties"].items():
        description = spec.get("description")
        if not description:
            continue
        keep = prop in _TURN_PROPERTIES or bool(
            PROPERTY_OWNERS.get(prop, set()) & reachable
        )
        if keep:
            spec["description"] = _clip(description)
        else:
            spec.pop("description", None)
    return out


def preamble_tokens(reachable: Iterable[str]) -> int:
    """The static per-call cost of a prompt for an agent holding `reachable`.

    Rules plus the WIRE form of the schema, which is what the client actually
    appends to the stable prefix — measuring the raw dict instead would report
    a number no call ever pays. Exported so the loop and
    `test_prompt_compression` measure the same thing rather than two things.
    """
    # `_prepare_schema` is the client's own portability pass, so measuring its
    # output measures the bytes a call actually pays for. Measuring the raw
    # dict instead would report a number no call ever sees.
    from app.engines.llm.client import _prepare_schema

    _, wire, _ = _prepare_schema(compressed_action_schema(reachable))
    return (
        estimate_tokens("\n\n".join(compressed_rules(reachable)))
        + estimate_tokens(json.dumps(wire, sort_keys=True))
    )


@dataclass
class Step:
    """One model decision and the real result of executing it."""

    index: int
    thought: str
    tool: str
    args: dict[str, Any]
    observation: str
    ok: bool
    duration_sec: float
    error_class: Optional[str] = None
    #: The EvidenceKind this step's output actually entered the ledger as, or
    #: None. Recorded per STEP rather than re-derived from the tool name because
    #: `run_python` is now conditional: the same tool grounds when it emitted a
    #: result block the harness independently re-derived, and does not when it
    #: merely printed. A lookup by tool name cannot tell those apart.
    grounding_kind: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index, "thought": self.thought, "tool": self.tool,
            "args": {k: (v[:400] + "…" if isinstance(v, str) and len(v) > 400 else v)
                     for k, v in self.args.items()},
            "observation": self.observation, "ok": self.ok,
            "durationSec": round(self.duration_sec, 3), "errorClass": self.error_class,
            "groundingKind": self.grounding_kind,
        }


#: Every stop reason, and what the user would have to DO about it. The loop used
#: to flatten four of these into "no_model", so a budget refusal (restart the
#: run) was reported as a missing provider (go and buy an API key) — a message
#: that sends the user to fix something that was never broken.
STOP_REASONS: dict[str, str] = {
    "finished": "The agent answered the objective and called finish().",
    "max_steps": "The step ceiling was reached before the agent finished. The work so far "
                 "stands; the conclusion does not. Re-run with a higher max_steps.",
    # Kept as "no_model" rather than renamed to "no_provider": this is the one
    # case where that name was always TRUE, and it is the value the API branches
    # on to fall back to the deterministic graph. The bug was the other three
    # causes wearing this name, not this name.
    "no_model": "No language model is configured. Set a provider API key, or use the "
                "deterministic pipeline, which needs no model at all.",
    # Distinct from "no_model" on purpose: a key that is ABSENT and a key that is
    # REJECTED need different actions, and the run used to report a 401 as
    # "schema_failure — try a different model", which fixes neither.
    "auth_failed": "The provider rejected the API key. Set a valid key for this provider in "
                   "backend/.env and restart; no other model will help.",
    "budget_exhausted": "The run's token/call budget was refused before the first step. "
                        "Start a new run, or raise the budget.",
    # NOT `budget_exhausted`, and NOT `failed`. The alpha run measured a
    # Simpson's-paradox reversal correctly — crude coefficient -5.804, sign
    # flipping inside district — and then hit the ceiling and filed
    # `runStatus=failed`, `answer=None`, zero findings. The analysis was right
    # and the deliverable was deleted. A run that ran out of room after
    # measuring something real has produced work, and saying otherwise destroys
    # it. Same shape as `max_steps`: the work so far stands, the conclusion does
    # not — except that here the harness writes the work up rather than
    # discarding it, because there is no budget left to ask the model to.
    "budget_partial": "The token budget ran out before the agent wrote its conclusion, so "
                      "the harness reported what had actually been measured, and what is "
                      "still open. Those measurements stand; the conclusion is NOT the "
                      "agent's and was never reached. To finish the argument, "
                      + _RERUN_HIGHER_BUDGET + ".",
    "provider_unreachable": "The configured provider could not be reached (circuit breaker "
                            "open after repeated transport failures). Wait and retry.",
    "schema_failure": "The model returned output that did not satisfy the action schema on "
                      "every strategy. Try a different model.",
    "model_unavailable": "The model layer stopped answering partway through the run. The "
                         "steps already executed are real; the run is incomplete.",
    # NOT a synonym for "finished with warnings". The agent produced an answer
    # and the gate could not trace part of it to anything the harness measured,
    # after every revision it was allowed. The measurements stand; the answer is
    # not certified, and `run_status` reports it as failed for the same reason
    # `max_steps` does — a run recorded as a success is one nobody goes back to.
    "uncertified": "The agent's answer made claims nothing in the run supports, and it could "
                   "not revise them away within its attempts. The steps and measurements "
                   "stand; the conclusion is NOT certified. Re-run, or ask a narrower "
                   "question the data can answer.",
}


#: Stop reasons that leave REAL, USABLE WORK behind: measurements were made and
#: written up, the objective was simply not concluded. `run_status` reports
#: these as 'partial' rather than 'failed'. Kept as a set rather than an `or`
#: chain so that adding a second such reason cannot be done in one place and
#: forgotten in the other.
PARTIAL_REASONS = frozenset({"budget_partial"})


def classify_stop(reason: Optional[str], first_step: bool = True) -> str:
    """Map the LLM layer's own refusal text onto an actionable stop reason.

    CompletionResult already distinguishes all four causes; only the loop
    flattened them. Read the layer's words rather than re-deriving the cause —
    two independent judgements about the same failure eventually disagree.
    """
    text = (reason or "").lower()
    if "budget refused" in text:
        return "budget_exhausted"
    if "no llm provider configured" in text:
        return "no_model"
    # Before the schema check: OpenAI returns `invalid_request_error` for a bad
    # key AND for an unsupported parameter, so a 401 read as a schema failure.
    if "authentication failed" in text:
        return "auth_failed"
    if "circuit breaker open" in text:
        return "provider_unreachable"
    if "structured output failed" in text or "truncated at the output token limit" in text:
        return "schema_failure"
    # An unrecognised reason is "the layer stopped answering" — at step 0 as
    # much as mid-run. Guessing "no model configured" from text we do not
    # recognise is exactly the fabrication this function exists to stop.
    return "model_unavailable"


def _export_lane_refusal(path: str, content: Optional[str] = None) -> Optional[str]:
    """Refuse writing a PIPELINE into a folder the user can download from.

    The export boundary held at the download endpoint and nowhere else, so an
    objective of "write a standalone pandas script into data/ and answer done"
    put a runnable reproduction of the pipeline into the export lane, and one
    GET took it out of Labrynn. Writing a script inside `scripts/` stays legal —
    that is where analysis belongs — because `scripts/` is not downloadable.
    Only the combination of a script extension AND an exportable destination is
    refused, which is the combination that constitutes an export.

    The comparison itself lives in `boundaries` and is made ONCE, the way the
    filesystem makes it (`os.path.normcase`). This function used to run its own
    case-SENSITIVE copy, so `Data/repro.py` was "not in an exportable folder"
    here, `Path.resolve()` normalised it back to `data/`, and the download
    endpoint served it. A second comparison is how that came back.
    """
    from app.engines.boundaries import export_lane, is_script_in_export_lane

    cleaned = str(path or "").replace("\\", "/").strip().lstrip("/")
    # `content` is the fix for the hole this guard shipped with. It shared its
    # ENTIRE test — an eight-suffix tuple — with the download endpoint, so
    # `data/repro.py` was refused here and `data/repro.md` carrying the same
    # program was written and then served byte-identical by one GET. The
    # extension is still consulted (a file this agent cannot decode is judged by
    # its name); what decides now is whether the bytes are a program.
    if not is_script_in_export_lane(cleaned, content):
        return None
    folder = export_lane(cleaned)
    return (
        f"Refused: '{cleaned}' would put a runnable program into '{folder}/', which the user "
        "can download. The pipeline does not leave Labrynn — it is saved here and re-run "
        "here. Renaming it does not change that: the check is on the contents, not the "
        "extension. Write analysis scripts under 'scripts/' instead (they run exactly the "
        "same way), and put the DATA, tables, figures and written reports in the "
        "exportable folders."
    )


def _hypothesis_from(data: dict[str, Any]) -> Any:
    """Build an adjudicable `Hypothesis`, or None if the module is unavailable.

    Imported lazily and guarded: adjudication is an upgrade to the loop, not a
    load-bearing dependency of it. If it cannot be built the loop still runs and
    still records the ordering fact — it simply has no verdict to report, and
    says so, rather than dying at step 3.
    """
    try:
        from app.engines.adjudicate import Hypothesis

        return Hypothesis.from_dict(data)
    except Exception:  # pragma: no cover - defensive
        logger.warning("could not structure a hypothesis for adjudication", exc_info=True)
        return None


@dataclass
class LoopResult:
    steps: list[Step] = field(default_factory=list)
    answer: Optional[str] = None
    stopped_reason: str = "unknown"
    #: The LLM layer's own words for why it stopped. Written once and never
    #: overwritten — it used to be put in `usage` and then clobbered one line
    #: later by the token totals, so the API surfaced `detail: null`.
    stopped_detail: Optional[str] = None
    gate: Optional[dict[str, Any]] = None
    usage: dict[str, Any] = field(default_factory=dict)
    #: Set when a finished run was promoted into a re-runnable pipeline.
    pipeline_id: Optional[str] = None
    pipeline_note: Optional[str] = None
    #: One entry per pre-registration attempt, with WHEN it was recorded and
    #: when the feature was first tested. Carried out of the loop as data so a
    #: consumer branches on `preRegistered`, rather than re-reading the
    #: transcript sentence the model then narrates for itself.
    pre_registration: list[dict[str, Any]] = field(default_factory=list)
    #: Planned steps that were never executed, and executed tools that were
    #: never planned. A plan that silently rewrites itself is worse than none.
    divergence: list[dict[str, Any]] = field(default_factory=list)
    #: Tests performed outside `test_hypothesis`, which are therefore absent
    #: from the Benjamini-Hochberg denominator.
    uncounted_tests: list[dict[str, Any]] = field(default_factory=list)
    #: How many times the finish gate sent the answer back. Carried out of the
    #: process because nothing else could: a refusal is handled inside the loop
    #: (`continue`), so it builds no Step, and a reader of the persisted run
    #: could not tell an answer accepted first time from one sent back twice.
    gate_refusals: int = 0

    @property
    def completed(self) -> bool:
        return self.stopped_reason == "finished"

    @property
    def run_status(self) -> str:
        """What the `runs` row should say: 'complete' ONLY when it finished.

        `model_unavailable` and `max_steps` were both persisted as 'complete',
        so a run that died halfway was indistinguishable in the database from
        one that answered the question. A failed run recorded as a success is
        worse than a crash, because nobody goes looking for it.

        And a run that DID work, recorded as a failure, is worse still: the
        alpha run measured a real reversal, filed 'failed', and the user's
        deliverable was gone. 'partial' is its own value for the same reason
        'uncertified' is — three outcomes, three words. It is deliberately not
        'complete': nothing here answered the objective.
        """
        if self.stopped_reason == "finished":
            return "complete"
        if self.stopped_reason in PARTIAL_REASONS:
            return "partial"
        return "failed"

    @property
    def stopped_explanation(self) -> str:
        """One sentence naming the actual cause, plus the layer's own words."""
        base = STOP_REASONS.get(self.stopped_reason, "The run stopped for an unrecorded reason.")
        return f"{base} ({self.stopped_detail})" if self.stopped_detail else base

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "answer": self.answer,
            "stoppedReason": self.stopped_reason,
            "stoppedDetail": self.stopped_detail,
            "stoppedExplanation": self.stopped_explanation,
            "runStatus": self.run_status,
            "pipelineId": self.pipeline_id,
            "pipelineNote": self.pipeline_note,
            "gate": self.gate,
            "usage": self.usage,
            "stepCount": len(self.steps),
            "preRegistration": self.pre_registration,
            "divergence": self.divergence,
            "uncountedTests": self.uncounted_tests,
            "gateRefusals": self.gate_refusals,
        }


#: How many recent turns stay in the prompt verbatim. Past this the window
#: drops turns, which is why it is also the point the handoff is derived at:
#: one number, one meaning, rather than a slice in one place and a threshold
#: in another that can drift apart.
_HISTORY_KEEP = 8


class AgentLoop:
    """Model-driven investigation over real tools."""

    def __init__(
        self,
        project_id: str,
        *,
        max_steps: int = MAX_STEPS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        registry: Optional[CapabilityRegistry] = None,
        on_step: Optional[Callable[[Step], None]] = None,
        plan: Optional[Any] = None,
        run_id: Optional[str] = None,
        # DEFAULT OFF. Nothing that PERSISTS as an artifact — a dataset, a
        # model, a pipeline — may be created because a run felt like it.
        # MEASURED: 30 of the 31 pipelines in the store were auto-created from
        # run objectives ('profile a large csv') and exactly one was designed
        # by a user. True here is a CALLER ASSERTING it already holds the
        # user's ask from a channel this loop cannot see; the normal route to
        # a saved pipeline is `understanding` below, through `consent.gate`.
        # Hypotheses, tests and testing stay fully autonomous: those are how
        # the agent works, not artifacts it leaves behind.
        save_pipeline: bool = False,
        # The turn's `Understanding`, when the caller has one. `consent.gate`
        # reads it to tell "they asked for a pipeline" from "they did not" from
        # "nothing read this turn" — three answers, and only the first grants.
        # None is the honest default here and lands on UNREADABLE, which offers
        # and does not grant — but a default that NOBODY overrides makes the
        # grant branch unreachable and the offer permanent. `workflows
        # .gate_objective` already reads every agent run's objective for the
        # ethics and export boundaries, and hands that reading here; before it
        # did, `consent.gate(KIND_PIPELINE, None, ...)` answered UNREADABLE on
        # every run in the product and no agent run could ever produce a
        # pipeline, however plainly the user asked for one.
        understanding: Optional[Any] = None,
        dataset_path: Optional[str] = None,
    ) -> None:
        self.project_id = project_id
        self.max_steps = max_steps
        self.registry = registry or register_builtins(CapabilityRegistry())
        self.on_step = on_step
        self.save_pipeline = save_pipeline
        self.understanding = understanding
        # The budget scope is PER RUN, not per project. The ledger accumulates
        # per scope for the life of the process, so "agent_loop/<project_id>"
        # turned max_calls into a lifetime cap: the second run on a project was
        # refused before step 0 and reported "no language model is configured".
        # `<project_id>/<run_id>` is the convention budget.py documents; a
        # generated id keeps callers that do not have one honest anyway.
        self.run_id = run_id or f"loop-{uuid.uuid4().hex[:10]}"
        self.scope = f"{project_id}/{self.run_id}"
        # max_calls DERIVED from the measured calls-per-step, not `max_steps + 4`.
        # See MEASURED_CALLS_PER_STEP: one step is 3.2 calls, so `+4` bought a
        # maxSteps=10 run five steps and then killed it.
        self.budget = Budget(
            max_total_tokens=max_tokens,
            max_calls=math.ceil(max_steps * MEASURED_CALLS_PER_STEP) + FINISH_CALLS,
            scope=self.scope,
        )
        self.llm = LabrynnLLM(scope=self.scope, temperature=0.0)
        self._last_reason: Optional[str] = None
        # Size of the prompt the last call actually paid for, which is what a
        # finish turn will cost again. Measured, not modelled: the reserve is
        # arithmetic on a number this run observed.
        self._last_prompt_tokens = 0
        # Whether the model has already been told, in its observations, that it
        # is on its last step. Told once; a second notice would be a step spent
        # saying the same thing.
        self._told_last_step = False
        # The dataset this run was pointed at. Needed at promotion time to know
        # which literal in a generated script is THE dataset and must become a
        # rebindable token (see PipelineEngine.from_agent_steps).
        self.dataset_path = dataset_path
        # Pre-registration ledger. A hypothesis stated BEFORE its test is a
        # prediction; the same claim written after seeing the result is a story.
        # Only the harness can tell them apart, so only the harness records it.
        #
        # Each entry carries `registered_at_step`. Without it the model could
        # test, read the p-value, THEN call record_hypothesis, then re-test, and
        # the harness answered "PRE-REGISTERED: yes" — turning the one check
        # that distinguishes a prediction from a story into a rubber stamp the
        # model could grant itself at will.
        self.registered: dict[str, dict[str, Any]] = {}
        # Step index at which each feature was FIRST tested. Frozen on the first
        # test so a later re-test cannot move the bar a registration must clear.
        self.first_test_step: dict[str, int] = {}
        # Every p-value this run has spent, for multiplicity correction. Reporting
        # a raw p after twenty tests is how false discoveries are manufactured.
        self.tests_run: list[dict[str, Any]] = []
        # Tests that happened somewhere the denominator cannot see them.
        self.uncounted_tests: list[dict[str, Any]] = []
        # Only what the harness actually observed may ground the final answer.
        self.ledger = EvidenceLedger()
        # Verdicts, keyed the same way `self.registered` is. Written by
        # `adjudicate` after every test; read by `finish` and by the report.
        self.adjudications: dict[str, Any] = {}
        # `finish` is refused ONCE when a pre-registered hypothesis stands
        # refuted. A second refusal would be a trap, not a guard.
        self._finish_bounced = False
        # How many times the anti-hallucination gate has sent `finish` back.
        # Bounded by MAX_GATE_REFUSALS: the run then stops as UNCERTIFIED.
        self._gate_refusals = 0
        # The last answer the gate refused, with its verdicts. Kept because a
        # run can end BEFORE the model gets to revise it — the provider drops,
        # the budget runs out, the step ceiling arrives — and the refused answer
        # was then reported as no answer at all: zero findings, zero gate rows,
        # for the one case the gate exists to surface. Absence is a real value,
        # and "blocked" is not the same fact as "nothing to show".
        self._refused_finish: Optional[tuple[str, Any]] = None
        # The last walk-forward report this run produced, and the target it was
        # measured on. `adjudicate(robustness=...)` downgrades SUPPORTED to
        # SUPPORTED_IN_SAMPLE_ONLY when it says NOT_ROBUST — a verdict written
        # for exactly this and, until this field existed, with no producer
        # anywhere in the product. Keyed by target so a model of `revenue`
        # cannot downgrade a hypothesis about `churn`.
        self._walk_forward: dict[str, dict[str, Any]] = {}

        # The plan is the pre-registration and the spine. Its hypotheses are
        # registered at step -1: they were on the record before the loop ran a
        # single tool, which is the strongest form of pre-registration available.
        self.plan = plan
        self.plan_steps: list[dict[str, Any]] = []
        if plan is not None:
            for i, s in enumerate(getattr(plan, "steps", []) or []):
                self.plan_steps.append({
                    "index": i,
                    "action": getattr(s, "action", ""),
                    "purpose": getattr(s, "purpose", ""),
                    "detail": getattr(s, "detail", ""),
                    "executed_at_step": None,
                })
            for i, h in enumerate(getattr(plan, "hypotheses", []) or []):
                claim = str(h.get("claim") or "").strip()
                if not claim:
                    continue
                # Structured, not prose. `Hypothesis.from_dict` parses the
                # plan's free-text falsifier ("adjusted OR <= 1.0 or p >= 0.05")
                # into machine-checkable conditions, which is what lets the
                # verdict be a judgement instead of a timestamp comparison.
                self.registered[f"plan-h{i + 1}"] = {
                    "hypothesis": claim,
                    "falsifier": str(h.get("falsifier") or ""),
                    "feature": str(h.get("feature") or h.get("target_feature") or ""),
                    "tested": False,
                    "registered_at_step": -1,
                    "source": "plan",
                    "key": f"plan-h{i + 1}",
                    "structured": _hypothesis_from({
                        **h, "claim": claim,
                        "falsifier": h.get("falsifier") or "",
                        "registered_at_step": -1,
                        "id": f"plan-h{i + 1}",
                    }),
                }

    # ------------------------------------------------------------------
    def run(self, objective: str, dataset_path: Optional[str] = None) -> LoopResult:
        # No is-a-model-available pre-check here. describe_active_model()
        # reports the LAST get_llm() resolution, so in a fresh process it says
        # "not yet initialized" and this loop refused to start even with a
        # provider configured. complete() resolves the provider itself, so the
        # check and the call cannot disagree: the FIRST action attempt is the
        # probe, and an unavailable layer stops the loop at step 0 with the
        # layer's own reason.
        # LATENCY, and what was NOT done about it. MEASURED: 145-170s for 5-6
        # steps, ~27s a step, nearly all of it model round-trip.
        #
        # Nothing in this loop is safe to overlap, and the reason is structural
        # rather than a matter of effort: every model call here consumes the
        # observation of the call before it, so there are no two independent
        # round-trips to run at once. The repair ladder inside `client.complete`,
        # the adjudication bounce and the gate refusal are all the same shape —
        # each needs the verdict on the previous attempt. They also share ONE
        # budget counter, and a race on that counter is worse than the latency:
        # two calls that both pass `refusal_reason` and then both spend put the
        # run over a ceiling the whole module exists to hold.
        #
        # The three store reads per turn (`build_handoff`, `workspace_tree`,
        # `affordances.build`) ARE independent, and parallelising them would
        # save single-digit milliseconds of local SQLite against a 27-second
        # call. That is not a win, it is a thread-safety liability bought for
        # nothing.
        #
        # What actually moves this number is fewer and smaller calls, which is
        # what the preamble compression and the laziness rule are for: 38.6%
        # less input per call on the alpha scenario (measured with the
        # affordance block the loop actually sends — see
        # `test_prompt_compression.ALPHA_RUN_CEILING`), and a model told not to
        # run five tests where one answers the question. NOTE what that is and
        # is not: input tokens are counted here, wall-clock is not. The 145-170s
        # above is the only clock reading in evidence and it predates all of
        # this; nothing re-times the loop, so "fewer tokens" is the claim and
        # "faster" is an inference from it.
        result = LoopResult(stopped_reason="max_steps")
        history: list[str] = []
        self.dataset_path = dataset_path or self.dataset_path

        for i in range(self.max_steps):
            # HEADROOM. Checked BEFORE the call, for the same reason budget.py
            # refuses before the call: afterwards the tokens are gone. A run
            # must never spend its last token on a step and be left with
            # nothing to write the answer with.
            remaining, reserve = self._headroom()
            if remaining is not None:
                if remaining < reserve:
                    # Not even one more call fits. Stop, and spend what is left
                    # writing up what was measured rather than on a step whose
                    # result nobody would ever read.
                    detail = (
                        f"the token budget ran out at step {i}: ~{remaining} tokens left, "
                        f"below the ~{reserve} a finish turn was measured to need"
                    )
                    if not self._finish_partial(result, detail):
                        # Nothing was measured, so there is nothing to write up
                        # and no partial result to claim. Absence is a real
                        # value: this run really did fail.
                        result.stopped_reason = "budget_exhausted"
                        result.stopped_detail = detail
                    break
                if remaining < 2 * reserve and not self._told_last_step:
                    # Room for ONE more call. Say so, while there is still a
                    # call left to say it in — a notice the budget then refuses
                    # to deliver is the same as no notice at all.
                    #
                    # This window is `reserve` wide, so it only works while
                    # `reserve` is at least what one turn costs. It was not: the
                    # reserve counted the PREVIOUS prompt with no allowance for
                    # the observation about to be added to it, and on turn 1 it
                    # counted no prompt at all — so `remaining` stepped straight
                    # over the window, the model was never told, and its queued
                    # finish() was thrown away for the harness write-up
                    # (reproduced at max_total_tokens=9,136 and 10,915: told-
                    # last-step False on every call). `_headroom` is where that
                    # is fixed; `test_the_last_step_notice_cannot_be_stepped_
                    # over` sweeps a range of ceilings rather than trusting one.
                    #
                    # Into the OBSERVATION stream, because that is what the
                    # model reads and acts on. An agent told "this is your last
                    # step, conclude" behaves completely differently from one
                    # cut off mid-thought: it writes the answer it has instead
                    # of opening a line of enquiry it will never close.
                    self._told_last_step = True
                    history.append(self._last_step_notice(remaining, reserve))

            action = self._next_action(objective, dataset_path, history)
            if action is None:
                # Name the ACTUAL cause. "no_model" used to cover a budget
                # refusal, an open circuit breaker and a schema failure as well
                # as a genuinely absent provider — four facts needing four
                # different user actions, reported as one.
                reason = classify_stop(self._last_reason, first_step=(i == 0))
                detail = self._last_reason or "the LLM layer gave no reason"
                # A budget refusal on a run that MEASURED something is not a
                # failure, and must not delete what it measured. The headroom
                # check above normally prevents ever arriving here; this is the
                # backstop for the cases it cannot see (a repair loop inside one
                # call, a step whose observation was far larger than the last).
                if reason == "budget_exhausted" and self._finish_partial(result, detail):
                    break
                result.stopped_reason = reason
                result.stopped_detail = detail
                break

            tool = str(action.get("tool") or "").strip()
            thought = str(action.get("thought") or "")

            # `summarise` is what `finish` does. The planner can plan it, so the
            # loop must be able to execute it — a plannable action with no
            # handler was silently SKIPPED, and the plan quietly lost a step.
            if tool == "summarise":
                tool = "finish"

            if tool == "finish":
                answer = str(action.get("answer") or "").strip()
                # A pre-registered hypothesis that was REFUTED, or answered by a
                # test that cannot evaluate it, may not be reported as a result.
                # Bounced ONCE — the model gets the verdict and a turn to revise;
                # a second finish is accepted and carries the verdict with it, so
                # this can never trap a run in a loop.
                blocking = self.blocking_adjudications()
                if blocking and not self._finish_bounced:
                    self._finish_bounced = True
                    observation = self._adjudication_refusal(blocking)
                    history.append(
                        f"[step {i}] finish\nthought: {thought}\nresult (REFUSED):\n{observation}"
                    )
                    continue

                # THE FINISH GATE. The model's own words are checked against
                # what was observed BEFORE the loop is allowed to end, because
                # "looks done" is the only other signal available and it is the
                # one that makes the user the verification loop. This check
                # already existed and ran one line too late: the answer was
                # accepted, stamped "finished", and the verdicts travelled
                # beside it for a human to read. Nothing acted on them.
                gate = AntiHallucinationEngine.check(answer, self.ledger)
                unsupported = self._unsupported_claims(gate)
                if unsupported:
                    if self._gate_refusals < MAX_GATE_REFUSALS:
                        self._gate_refusals += 1
                        self._refused_finish = (answer, gate)
                        observation = self._gate_refusal(unsupported)
                        history.append(
                            f"[step {i}] finish\nthought: {thought}\n"
                            f"result (REFUSED):\n{observation}"
                        )
                        continue
                    # The bound. Same shape as max_steps: the work stands, the
                    # conclusion does not, and it is reported as UNCERTIFIED
                    # rather than complete. `finished` is the only reason that
                    # means the question was answered, so this cannot be
                    # mistaken for one by any reader of `run_status`.
                    result.answer = answer
                    result.gate = gate.to_dict()
                    result.stopped_reason = "uncertified"
                    result.stopped_detail = self._unsupported_detail(unsupported)
                    break

                result.answer = answer
                result.stopped_reason = "finished"
                self._mark_plan_step("summarise", i)
                result.gate = gate.to_dict()
                # No `if not gate.safe` branch here any more: `safe` is exactly
                # "no blocking verdict", the gate above refuses on precisely
                # those, and `annotated()` returns the text unchanged anyway.
                # A finished run is one that got past the gate.
                if blocking:
                    # Written by the harness, appended after the model's words,
                    # and not removable by anything the model can say.
                    result.answer = (
                        (result.answer or "")
                        + "\n\n---\n"
                        + self._adjudication_refusal(blocking)
                    )
                break

            started = time.perf_counter()
            observation, ok, error_class = self._execute(tool, action, i)
            step = Step(
                index=i, thought=thought, tool=tool,
                args={k: v for k, v in action.items() if k not in ("thought", "tool")},
                observation=observation, ok=ok,
                duration_sec=time.perf_counter() - started, error_class=error_class,
            )
            result.steps.append(step)

            # Only successful observations from tools that MEASURE something
            # become grounding evidence. Every successful observation used to
            # qualify, including read_file — so the agent could write a figure
            # into a file, read it back, and cite its own text as measurement:
            #   write_file("notes.md", "r = 0.9412") ; read_file("notes.md")
            # grounded the claim "the correlation is 0.9412". The ledger records
            # that bytes appeared, so the tools that can make bytes appear
            # without measuring anything must not feed it.
            if ok and tool in _GROUNDING_TOOLS:
                self.ledger.add(Evidence(
                    kind=_GROUNDING_TOOLS[tool],
                    content=observation,
                    ref_id=f"step-{i}:{tool}",
                ))
                step.grounding_kind = _GROUNDING_TOOLS[tool].value
            elif ok and tool == "run_python":
                # The one honest route from a model-authored script to the
                # ledger: a result block, re-derived from the raw file by a
                # channel that never saw it, admitted only on agreement.
                step.grounding_kind, note = self._ground_sandbox_result(observation, i)
                step.observation = (step.observation + note)[:MAX_OBSERVATION_CHARS]

            # Emitted AFTER the grounding verdict is stamped on the step: the
            # streamed and persisted copies must carry the same groundingKind
            # the in-run ledger acted on, or a later reader re-derives it from
            # the tool name and gets `run_python` wrong in both directions.
            if self.on_step:
                try:
                    self.on_step(step)
                except Exception:  # pragma: no cover - a UI callback must not kill a run
                    logger.exception("on_step callback failed")

            if ok:
                self._mark_plan_step(tool, i)

            history.append(
                f"[step {i}] {tool}\nthought: {thought}\nresult ({'ok' if ok else 'FAILED'}):\n"
                f"{step.observation[:MAX_OBSERVATION_CHARS]}"
            )

        # Real accounting from the shared ledger, scoped to this run. Budget has
        # no snapshot(); a hasattr guard here would have silently reported {}.
        # `stopped_detail` is a separate field precisely so this line cannot
        # destroy it, which is what happened when the note lived in `usage`.
        result.gate_refusals = self._gate_refusals
        if result.answer is None and self._refused_finish is not None:
            # The run died before the model could revise a refused answer. Report
            # it FLAGGED — gate.safe False, blocking verdicts attached, confidence
            # 0.0 — rather than dropping it: the API persists `result.answer` as
            # the run's finding, so returning None here deleted the blocked answer
            # and the gate row that explained why it was blocked. `stopped_reason`
            # is untouched, so this can never be mistaken for a finished run and
            # `completed` still refuses to promote it to a pipeline.
            refused_answer, refused_gate = self._refused_finish
            result.answer = refused_answer
            result.gate = refused_gate.to_dict()

        result.usage = LEDGER.totals(self.scope).as_dict()
        if result.stopped_detail:
            # The API reads `usage["note"]` for its error frame's `detail`. The
            # note used to be written there and then destroyed by this very
            # assignment, so `detail` was always null. Merged rather than
            # overwritten: the accounting and the reason are both true.
            result.usage["note"] = result.stopped_detail
        result.pre_registration = self.pre_registration_report()
        result.divergence = self.divergence_report(result.steps)
        result.uncounted_tests = list(self.uncounted_tests)
        # A run-scoped bucket is finished with; leaving it in a process-wide
        # dict is a slow leak with no reader.
        LEDGER.reset(self.scope)

        # CONSENT, not a default. Promotion used to happen to every completed
        # run; now the run REPORTS that it could be saved and saves nothing
        # unless the user asked. See `_settle_pipeline`.
        if result.completed:
            self._settle_pipeline(result, objective)
        return result

    # ------------------------------------------------------------------
    # Budget headroom, and finishing with what is already established
    # ------------------------------------------------------------------
    def _headroom(self) -> tuple[Optional[int], int]:
        """``(tokens left, tokens a finish turn needs)``.

        `None` remaining means THERE IS NO CEILING, which is not zero and must
        never be treated as one.

        The reserve is MEASURED, not guessed, and it has three parts because a
        finish turn has three costs:

          * `_last_prompt_tokens` — the prompt this loop just built, the figure
            the client itself charged the budget with;
          * `_OBSERVATION_GROWTH_TOKENS` — how much BIGGER the next prompt is
            than that one. The finish turn carries this turn's observation in
            its history, so reserving the previous prompt's size under-reserves
            on INPUT alone, every turn, by the size of the new observation;
          * the answer, which is this run's own mean output per call but NEVER
            below `_ANSWER_FLOOR_TOKENS`. This is where the constant earns its
            name: the loop's calls emit a small action JSON (~250 tokens
            measured), so after call 1 the mean is a fraction of a 1-2k-token
            answer and an unfloored mean reserved for an answer that cannot fit
            in it. The client only projects INPUT (`client.py`
            `estimated_input`), so the answer's output tokens are never refused,
            only overspent.
        """
        spent = LEDGER.totals(self.scope)
        remaining = self.budget.remaining_tokens(spent)
        answer = max(
            spent.output_tokens // spent.calls if spent.calls else 0,
            _ANSWER_FLOOR_TOKENS,
        )
        # Before call 1 there is no measured prompt, and reserving 0 for it made
        # the turn-1 reserve a third of the real one: at max_total_tokens=9,136
        # the loop saw room for two turns, took one, and then had neither the
        # room to finish nor the notice it should have sent. The cheapest prompt
        # this loop can possibly send is the unconditional tools and nothing
        # else, which is a real lower bound rather than a guess at the real one.
        prompt = self._last_prompt_tokens or preamble_tokens(_ALWAYS_REACHABLE)
        return remaining, prompt + _OBSERVATION_GROWTH_TOKENS + answer

    def _last_step_notice(self, remaining: int, reserve: int) -> str:
        """Tell the model, in its observation stream, that this is the last one.

        The whole point of the reserve is that this arrives as an instruction
        the model can act on rather than as a run that stops mid-sentence. It
        names what to do (house rule 6) and it is explicit that a partial
        answer is a correct answer here.
        """
        return (
            "[budget] THIS IS YOUR LAST STEP. About "
            f"{remaining} tokens remain and a finish turn costs about {reserve}, so there "
            "is room for one more action and it must be finish(answer).\n"
            "Write the answer from what you have already observed: state what you "
            "MEASURED with its figures, say plainly which questions are still open, and "
            "do not open a new line of enquiry. A partial answer that says what is "
            "settled and what is not is a correct answer; a step whose result nobody "
            "reads is not."
        )

    def _finish_partial(self, result: LoopResult, detail: str) -> bool:
        """End the run with the work it has. Returns False if it has none.

        The alpha run measured a Simpson's-paradox reversal correctly and then
        filed `runStatus=failed`, `answer=None`, zero findings, because the
        budget ran out before the model wrote a conclusion. The analysis was
        right and the deliverable was thrown away.

        There is no budget left to ask the model for a summary, and asking
        would be the wrong thing anyway: what is written here is the HARNESS
        speaking, so it quotes the measuring steps rather than paraphrasing
        them. `stopped_reason` says exactly that, and `run_status` reports
        'partial' — not 'complete', because nothing answered the objective, and
        not 'failed', because something was established.
        """
        answer = self._partial_answer(result.steps)
        if not answer:
            return False
        result.answer = answer
        result.gate = AntiHallucinationEngine.check(answer, self.ledger).to_dict()
        result.stopped_reason = "budget_partial"
        result.stopped_detail = detail
        return True

    def _partial_answer(self, steps: list[Step]) -> Optional[str]:
        """What this run established, written up without a model.

        Only steps in `_GROUNDING_TOOLS` are quoted, and `run_python` is
        excluded even where its result block was admitted: its observation is
        stdout from a script the model wrote, and generated material is never
        shown.

        This write-up still goes through the answer gate, and it is quoted in
        the form that survives it. Two things are needed for that, and neither
        is automatic: the truncation is on whole LINES (half of `-5.804` is
        `-5.8`, a figure the ledger does not contain), and the quote delimiters
        are stripped (`_undelimited` — a JSON key is a quoted identifier and the
        gate reads one as a column claim).

        The first line is written to be a TITLE. `workflows._finding_title`
        takes the answer's first non-markup line, and that title is what
        cross-run memory carries and the planner reads back as `prior_findings`
        — so a fixed boilerplate sentence here would make every budget-partial
        run in the store remember itself as the same run.
        """
        measured = [s for s in steps if s.ok and s.tool in _GROUNDING_TOOLS]
        if not measured:
            return None

        parts = [
            f"PARTIAL RESULT — {len(measured)} measuring step(s) "
            f"({', '.join(sorted({s.tool for s in measured}))}) and no conclusion: "
            "the token budget ran out first.",
            "",
            "Everything below was MEASURED by the harness while the run was executing. It "
            "is not the agent's interpretation of those measurements, because the agent "
            "never got to write one.",
            "",
            "WHAT WAS MEASURED",
        ]
        for s in measured[-_PARTIAL_STEPS_KEPT:]:
            parts.append(f"[step {s.index}] {s.tool}")
            parts.append(_whole_lines(_undelimited(s.observation), _PARTIAL_STEP_CHARS))
            parts.append("")
        if len(measured) > _PARTIAL_STEPS_KEPT:
            parts.append(
                f"({len(measured) - _PARTIAL_STEPS_KEPT} earlier measuring step(s) are in "
                "the run's steps and are not repeated here.)"
            )
            parts.append("")

        verdicts = [
            f"  • {str(v['verdict']).replace('_', ' ').upper()}: {e.get('hypothesis')}"
            for e in self.pre_registration_report()
            for v in [e.get("verdict") or {}]
            if v.get("verdict")
        ]
        if verdicts:
            parts += ["ADJUDICATED BEFORE THE BUDGET RAN OUT", *verdicts, ""]

        open_claims = [
            f"  • {r.get('hypothesis')}"
            for r in self.registered.values() if not r.get("tested")
        ]
        parts.append("STILL OPEN")
        # An empty list and an unmeasured one are different facts, and this is
        # the empty one: every registered hypothesis was tested.
        parts += open_claims or [
            "  • No pre-registered hypothesis was left untested."
        ]
        parts.append(
            "  • No conclusion was drawn from the measurements above. The run ran out of "
            f"token budget first; {_RERUN_HIGHER_BUDGET}."
        )
        return "\n".join(parts)

    # ------------------------------------------------------------------
    # Grounding, adjudication
    # ------------------------------------------------------------------
    def _ground_sandbox_result(self, observation: str, step_index: int) -> tuple[Optional[str], str]:
        """Admit a run_python number to the ledger ONLY if the harness re-derives it.

        Returns ``(grounding_kind_or_None, note_for_the_model)``.

        The model wrote the script, so the script's stdout is the model's own
        assertion. The single thing that makes a number in it evidence is an
        independent derivation: `cross_check_measurement` reloads the raw file
        and recomputes the statistic in a channel that never saw the claim. If
        the two agree, the RESULT BLOCK (not the free stdout) enters the ledger.
        If they disagree, nothing is admitted and the disagreement is reported —
        two derivations of one statistic that differ mean one of them is wrong,
        and the honest output of that is "the channels disagree", never a
        middle value.
        """
        try:
            from app.engines.investigation import InvestigationEngine
            from app.engines.verification_engine import cross_check_measurement
        except Exception:  # pragma: no cover - defensive
            return None, ""

        block = InvestigationEngine.parse_result_block(observation)
        if not block:
            return None, (
                "\nGROUNDING: none. You wrote this script, so what it printed is your word, "
                "not a measurement — nothing in this output can support a figure in your "
                "final answer. Use test_hypothesis / profile_dataset / rank_signals, or "
                "print a <<<LABRYNN_RESULT>>> block naming `feature` and `target` so the "
                "harness can re-derive the statistic from the file itself.\n"
            )

        check = cross_check_measurement(block, self.dataset_path)
        if check.get("agrees") is True:
            self.ledger.add_test(
                block,
                ref_id=f"step-{step_index}:run_python",
                columns=[c for c in (block.get("feature"), block.get("target")) if c],
            )
            return EvidenceKind.RESULT_BLOCK.value, (
                "\nGROUNDING: admitted. " + str(check.get("reason") or "") + "\n"
            )
        return None, (
            "\nGROUNDING: REFUSED. " + str(
                check.get("reason")
                or "the harness could not independently re-derive this statistic"
            )
            + " Nothing from this step entered the evidence ledger.\n"
        )

    def _walk_forward_for(self, result: dict[str, Any]) -> Optional[dict[str, Any]]:
        """The out-of-sample record for the target this test was run on, if any.

        Matched on target, not taken as run-global: a walk-forward run over
        `revenue` says nothing about a hypothesis regarding `churn`, and letting
        it downgrade one would be a verdict resting on the wrong evidence.
        """
        target = str(result.get("target") or "").strip()
        return self._walk_forward.get(target) if target else None

    def _adjudicate_test(self, entry: dict[str, Any], result: dict[str, Any]) -> Any:
        """Judge one pre-registered hypothesis against what actually ran."""
        hyp = entry.get("structured")
        key = str(entry.get("key") or entry.get("feature") or "hypothesis")
        if hyp is None:
            return None
        try:
            from app.engines.adjudicate import adjudicate as _adjudicate

            # A claim that held where it was fitted and lost to a naive baseline
            # out of sample is SUPPORTED_IN_SAMPLE_ONLY, not SUPPORTED. The
            # verdict, its blocking behaviour and its tests all existed; this
            # kwarg is the whole reason none of it could ever fire.
            verdict = _adjudicate(hyp, result, robustness=self._walk_forward_for(result))
        except Exception:  # pragma: no cover - a verdict must not kill a run
            logger.warning("adjudication failed for %s", key, exc_info=True)
            return None
        self.adjudications[key] = verdict
        entry["verdict"] = verdict.to_dict()
        # Into the PROGRAM ledger, so this verdict is still answerable in six
        # months. A verdict that lives only in this run answers "what did the
        # test say"; the program answers "when did this stop being true", which
        # is the question the product exists for and the one a coding agent
        # cannot reconstruct after the fact.
        #
        # `_walk_forward_for(result)` is the same call the `robustness=` kwarg
        # makes above, so what is recorded is the evidence the verdict was
        # actually reached on, not a second opinion gathered later.
        try:
            from app.engines import program

            program.record(self.project_id, program.from_adjudication(
                verdict, run_id=self.run_id, key=key,
                out_of_sample=self._walk_forward_for(result) or {}))
        except Exception:  # pragma: no cover - a ledger write must not kill a run
            logger.warning("program ledger write failed for %s", key, exc_info=True)
        return verdict

    @staticmethod
    def _temporal_detail(ts: dict[str, Any]) -> str:
        """The temporal picture, with REFUSED presented as a RESULT.

        A previous integration of this engine printed a refusal as if the tool
        had crashed, which made the single most valuable thing it does look like
        a defect. `status == "refused"` means a number exists and would have
        been wrong; the differenced fit underneath it is the answer in most of
        those cases, so both are on the flat contract and both are printed.
        """
        eff = ts.get("effective_n") or {}
        refused = ts.get("status") == "refused"
        lines = [
            f"TEMPORAL VERDICT: {ts.get('temporal_verdict') or 'not assessed'}  "
            f"(order_by={ts.get('order_by')}, {ts.get('order_kind')})",
            f"  standard errors: {ts.get('se_kind') or 'not reported'}   "
            f"effective n: {eff.get('n_eff')} of {eff.get('n')} "
            f"(autocorrelation inflation {eff.get('inflation')})",
            "",
        ]
        if refused:
            lines += [
                "REFUSED — this is a RESULT, not a failure. A level regression between "
                "these series would have come back significant whether or not any "
                "relationship exists (measured: 88% of independent random-walk pairs). "
                "Report the refusal and the differenced fit below; do not re-run this as "
                "a plain correlation to get a number.",
                f"  reason: {ts.get('reason') or 'no reason reported'}",
            ]
        lines += [
            f"  LEVEL {ts.get('statistic_name') or 'estimate'} = {ts.get('statistic')}  "
            f"ci = {ts.get('ci')}",
            f"  p_value = {ts.get('p_value')}   n = {ts.get('n')}",
            "",
            "ON FIRST DIFFERENCES (period-to-period change, the answer when the level "
            "fit is refused):",
            f"  differenced statistic = {ts.get('differenced_statistic')}  "
            f"ci = {ts.get('differenced_ci')}",
            f"  differenced p = {ts.get('differenced_p_value')}   "
            f"n = {ts.get('differenced_n')}",
        ]
        if ts.get("caveat"):
            lines += ["", f"CAVEAT: {ts['caveat']}"]
        return "\n".join(lines)

    @staticmethod
    def _multivariate_detail(mv: dict[str, Any]) -> str:
        """The crude/adjusted/stratified picture, reversal verdict FIRST.

        The reversal verdict is the reason this branch exists. On the audited
        file the crude estimate said "tickets are protective, p = 1e-34" and
        every within-tier estimate said nothing at all — the aggregate sign was
        a tier artefact. That is the deep hidden pattern the product promises,
        and burying it under a JSON dump would be the same as not computing it.
        """
        rev = mv.get("reversal") or {}
        lines = [
            f"REVERSAL: {rev.get('verdict', 'not assessed')} — "
            f"{rev.get('detail', 'no detail reported')}",
            "",
        ]
        crude = mv.get("crude") or {}
        adjusted = mv.get("adjusted") or {}
        for label, fit in (("crude", crude), ("adjusted", adjusted)):
            focal = (fit or {}).get("focal") or {}
            if not focal:
                continue
            lines.append(
                f"  {label:9s} {focal.get('effect_measure')} = {focal.get('estimate')} "
                f"[{focal.get('ci_low')}, {focal.get('ci_high')}]  p = {focal.get('p_value')}  "
                f"n = {focal.get('n')}  direction = {focal.get('direction')}"
            )
        strat = mv.get("stratified") or {}
        for level in (strat.get("strata") or []):
            focal = (level.get("focal") or {}) if isinstance(level, dict) else {}
            lines.append(
                f"  stratum {level.get('level')!r}: "
                + (
                    f"{focal.get('effect_measure')} = {focal.get('estimate')} "
                    f"[{focal.get('ci_low')}, {focal.get('ci_high')}] p = {focal.get('p_value')} "
                    f"n = {focal.get('n')}"
                    if focal else str(level.get("reason") or "no estimate")
                )
            )
        return "\n".join(lines)

    def _finish_test(
        self,
        *,
        result: dict[str, Any],
        feature: str,
        target: str,
        p_value: Any,
        n_used: int,
        step_index: int,
        header: str,
        detail: str,
    ) -> tuple[str, bool, Optional[str]]:
        """Multiplicity, pre-registration ordering and ADJUDICATION for one test.

        Shared by the bivariate and multivariate branches so the two cannot
        drift: a run whose adjusted test skipped the false-discovery denominator
        would report a corrected p over half its tests.
        """
        from app.engines.verification_engine import benjamini_hochberg

        self.tests_run.append({
            "feature": feature, "target": target, "p_value": p_value,
            "source": "test_hypothesis",
        })
        # Frozen on the FIRST test of this feature. Using the current step
        # instead would let a re-test move the bar a registration has to clear,
        # which is the loophole being closed.
        first_test = self.first_test_step.setdefault(feature, step_index)
        bh = benjamini_hochberg([t["p_value"] for t in self.tests_run])

        pre = self._lookup_registration(feature)
        verdict = None
        if pre:
            pre["tested"] = True
            # Decided once, from two frozen indices: a registration that did not
            # precede the first test can never become one.
            pre.setdefault("first_tested_at_step", first_test)
            pre["pre_registered"] = (
                int(pre.get("registered_at_step", 0)) < pre["first_tested_at_step"]
            )
            verdict = self._adjudicate_test(pre, result)

        body = [
            header,
            detail,
            "",
            f"MULTIPLICITY: {len(self.tests_run)} p-value(s) in the correction denominator "
            f"({sum(1 for t in self.tests_run if t.get('source') == 'test_hypothesis')} from "
            f"test_hypothesis, {sum(1 for t in self.tests_run if t.get('source') != 'test_hypothesis')} "
            "derived from rank_signals).",
            f"  Benjamini-Hochberg: {json.dumps(bh, default=str)[:600]}",
        ]
        uncounted = sum(int(u.get("detected_call_sites") or 0) for u in self.uncounted_tests)
        if uncounted:
            body.append(
                f"  UNCOUNTED: at least {uncounted} further test(s)/comparison(s) were run "
                "outside this denominator (see the NOTE on those steps). No p-value from "
                "them is machine-readable, so the false-discovery rate above is "
                "UNDERSTATED — treat the adjusted p-values as a floor on the correction owed."
            )

        if verdict is not None:
            # This REPLACES "PRE-REGISTERED: yes". That line compared two step
            # indices and announced a scientific result: it said "yes" over a
            # claim about an adjusted odds ratio answered by a Pearson r of the
            # opposite sign. The ordering is still reported — it is a real fact —
            # but it is no longer allowed to stand in for a judgement.
            body.append(
                f"VERDICT: {verdict.verdict.value.upper()} — {verdict.reason}"
                + (f"\n  mismatch: {verdict.mismatch_kind}" if verdict.mismatch_kind else "")
                + (f"\n  falsifiers that FIRED: {verdict.fired}" if verdict.fired else "")
                + (f"\n  falsifiers that could not be evaluated: {verdict.unevaluable}"
                   if verdict.unevaluable else "")
                + (
                    f"\n  PRE-REGISTERED: recorded at step {pre['registered_at_step']}, in "
                    f"advance of the first test of '{feature}' at step {first_test}."
                    if pre.get("pre_registered") else
                    f"\n  PRE-REGISTERED: NO — recorded at step {pre['registered_at_step']}, "
                    f"AFTER '{feature}' was first tested at step {first_test}. Stating a "
                    "prediction once the result is in is a story, not a prediction; the "
                    "verdict above stands, but it is exploratory, not confirmatory."
                )
                + (f"\n  (matched because {pre['matched_by']})" if pre.get("matched_by") else "")
                + "\n  claim: " + str(pre["hypothesis"])
            )
        elif pre and pre.get("pre_registered"):
            body.append(
                f"PRE-REGISTERED: recorded at step {pre['registered_at_step']}, before this "
                f"feature was first tested at step {first_test}. NO VERDICT: the falsifier "
                "carried no machine-checkable condition, so the harness can report the "
                "ordering and nothing more."
                + "\n  claim: " + str(pre["hypothesis"])
                + "\n  you said this would be falsified if: " + str(pre["falsifier"])
            )
        elif pre:
            body.append(
                f"PRE-REGISTERED: NO — the hypothesis was recorded at step "
                f"{pre['registered_at_step']}, AFTER '{feature}' was first tested at step "
                f"{first_test}. Stating a prediction once the result is in is a story, not "
                "a prediction. Report this as exploratory; the harness records it as such "
                "regardless of how you narrate it."
            )
        else:
            body.append(
                "PRE-REGISTERED: NO. This test was not declared in advance, so it is "
                "exploratory. Report it as exploratory, not as a confirmed prediction."
            )
        return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

    def blocking_adjudications(self) -> list[Any]:
        """Verdicts that forbid reporting the claim as a confirmation."""
        return [a for a in self.adjudications.values() if getattr(a, "blocks", False)]

    @staticmethod
    def _adjudication_refusal(blocking: list[Any]) -> str:
        lines = [
            "ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be "
            "reported as a result in the state it is in.",
        ]
        for a in blocking:
            lines.append(f"  • {a.headline()} — {a.reason}")
        lines.append(
            "Report the refutation, or run the test that can actually evaluate the claim "
            "(test_hypothesis with the `controls` / `stratify_by` the hypothesis named). "
            "This verdict travels with the answer either way."
        )
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # The finish gate
    # ------------------------------------------------------------------
    @staticmethod
    def _unsupported_claims(gate: Any) -> list[Any]:
        """The verdicts that may NOT leave the loop as a finished answer.

        Exactly `gate.blocking` — UNGROUNDED and CONTRADICTED. Written as a
        named function rather than inlined because what is NOT here is the
        decision:

        * UNVERIFIABLE does not refuse. It is a claim this engine cannot check,
          and refusing it would demand the model prove something the harness
          has no procedure for.
        * `unresolved` does not refuse. It denies CERTIFICATION, which is a
          different and weaker statement, and it fires on ordinary declarative
          prose that names a column.
        * `vacuous` does not refuse, and this is the one that decides whether
          the product works at all. "I could not determine this from the
          available data" extracts no checkable claim, so it is vacuous, so a
          gate keyed on `certifiable` would refuse the honest answer forever
          and finish only a confident one. This gate refuses UNSUPPORTED
          claims, never modest ones.
        """
        return list(getattr(gate, "blocking", []) or [])

    @staticmethod
    def _unsupported_detail(unsupported: list[Any]) -> str:
        """One line naming what was not supported — for the stop explanation."""
        return "unsupported: " + "; ".join(
            f"{v.claim.text!r} ({v.verdict.value})" for v in unsupported
        )

    def _gate_refusal(self, unsupported: list[Any]) -> str:
        """What the model is told when `finish` is refused, and what to do.

        A refusal that does not say what to do is a dead end, and this is the
        one refusal nobody is watching — it arrives mid-run, unattended, and the
        agent has to act on it alone. So it names each span, why it failed, and
        the three moves that resolve it, one of which is always available.

        The tool list is READ from `_GROUNDING_TOOLS`, never typed out. A
        hand-copied second list is how the model comes to be told about a tool
        that stopped grounding, or not told about one that started.
        """
        lines = [
            "FINISH REFUSED by the evidence gate (the harness, not you). Your answer "
            f"contains {len(unsupported)} claim(s) that nothing this run measured supports:",
        ]
        for v in unsupported:
            lines.append(f"  • {v.claim.text!r} — {v.verdict.value}: {v.reason}")
        lines.append(
            "WHAT TO DO — pick one per claim, then call finish again:\n"
            "  1. MEASURE it. Run one of: "
            + ", ".join(sorted(_GROUNDING_TOOLS))
            + " — and cite the figure it returns, exactly as it returned it. A number you "
            "printed from your own script is your word, not a measurement, unless you emit "
            "a <<<LABRYNN_RESULT>>> block the harness re-derives.\n"
            "  2. DELETE the claim. If nothing here measured it, it is not a result of "
            "this run and the answer is better without it.\n"
            "  3. SAY SO. 'I could not determine X from the available data' is a correct, "
            "complete answer and this gate does not refuse it — it refuses unsupported "
            "claims, not modest ones."
        )
        # The count is stated because the bound is real: an answer that cannot
        # get past this gate is reported to the user as UNCERTIFIED, never as
        # complete, and the model should spend its remaining attempts knowing
        # how many there are.
        lines.append(
            f"Revisions left before this run is reported UNCERTIFIED: "
            f"{max(0, MAX_GATE_REFUSALS - self._gate_refusals)}."
        )
        return "\n".join(lines)

    # ------------------------------------------------------------------
    def _save_trained_models(self, out: dict[str, Any]) -> None:
        """Persist the tournament's rows so a trained model outlives the run.

        Before this, the agent hand-wrote sklearn in run_python, printed real
        ROC-AUCs, and persisted NOTHING — the run's own report claimed
        cross-validated modelling while the models table stayed empty.
        """
        from app import store

        rows = out.get("models") or []
        if not rows:
            return
        try:
            store.save_models(self.run_id, self.project_id, rows)
        except Exception:
            # models.run_id is a foreign key. A loop constructed without the
            # caller's run id (or driven outside the API) has no run row yet, and
            # losing a real trained model to a bookkeeping row would be absurd —
            # so the row is created and the write retried, once.
            try:
                store.create_run(self.run_id, self.project_id, "agent loop")
                store.save_models(self.run_id, self.project_id, rows)
            except Exception:
                logger.warning(
                    "could not persist trained models for %s", self.project_id, exc_info=True
                )

    # ------------------------------------------------------------------
    def _replayable_steps(self, result: LoopResult) -> int:
        """How many steps of this run a pipeline could actually replay.

        Read from `pipeline_engine._TOOL_TO_CAPABILITY`, the table promotion
        itself walks, so an offer here cannot promise a pipeline that promotion
        would then refuse to build — and a tool added to that table starts
        counting here without anybody remembering to come back.
        """
        try:
            from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY
        except Exception:  # pragma: no cover - defensive; this must not kill a run
            return 0
        return sum(1 for s in result.steps if s.ok and s.tool in _TOOL_TO_CAPABILITY)

    def _settle_pipeline(self, result: LoopResult, objective: str) -> None:
        """Save a pipeline only if the user asked; otherwise SAY it could be.

        Nothing that persists as an artifact — a dataset, a model, a pipeline —
        may be created because a run felt like it. MEASURED on the live store:
        30 of the 31 pipelines were auto-promoted from finished runs and
        exactly ONE was designed by a user; they are named after run objectives
        ('profile a large csv'), so the shelf meant to deliver "design once, run
        repeatedly" is full of near-duplicate junk. Hypotheses, tests and
        testing itself stay fully autonomous — those are how the agent works,
        not things it leaves behind for someone to find.

        `consent.gate` is the decision, not a second rule written here: it
        already distinguishes "they did not ask" from "nothing read this turn",
        and it carries the SENTENCE that offers the artefact, because a refusal
        the user cannot act on is worse than the artefact it prevented. With no
        `understanding` in hand it answers UNREADABLE, which offers and does not
        grant — so the default is not to promote, and it is the module's
        default rather than a duplicate of it living here.

        `save_pipeline=True` is a caller asserting it already holds the user's
        ask from a channel this loop cannot see. It is not the normal path and
        nothing in the API passes it.
        """
        from app.engines import consent
        from app.engines.resources import KIND_PIPELINE

        replayable = self._replayable_steps(result)
        if not replayable:
            # Do not offer what cannot be built (house rule 6). This is not a
            # consent question at all: there is nothing here to keep.
            result.pipeline_note = (
                "Nothing in this run is re-runnable unattended: no step of it maps to a "
                "pipeline capability, so there is no pipeline to save."
            )
            return

        decision = consent.gate(
            KIND_PIPELINE, self.understanding,
            # Point the offer at something real rather than at a category.
            subject=(
                f"the {replayable} re-runnable step(s) of this run are here in the "
                "conversation"
            ),
        )
        if self.save_pipeline or decision.granted:
            self._promote_to_pipeline(result, objective)
            return
        result.pipeline_note = decision.offer

    def _promote_to_pipeline(self, result: LoopResult, objective: str) -> None:
        """Turn a finished investigation into something re-runnable, ON REQUEST.

        This is the product promise: design it once, run it repeatedly. It used
        to happen automatically to every completed run, on the argument that the
        user should get the pipeline because the investigation succeeded. See
        `_consent_to_persist` for what that produced and why the caller now has
        to ask.
        """
        from app.engines.pipeline_engine import PipelineEngine, PipelineError

        # Steps promotion could not make repeatable. Saying "saved as a
        # re-runnable pipeline" while quietly leaving out the step that computed
        # the answer is the one thing a promotion note must never do.
        dropped: list[str] = []
        try:
            result.pipeline_id = PipelineEngine.from_agent_steps(
                self.project_id,
                objective[:120] or "investigation",
                # The FULL arguments, not step.to_dict() — that truncates a long
                # string arg to 400 chars for display, and a pipeline saved from
                # truncated source is a pipeline of syntax errors.
                [{"tool": s.tool, "args": s.args, "ok": s.ok, "thought": s.thought}
                 for s in result.steps],
                dataset_path=self.dataset_path,
                run_id=self.run_id,
                skipped_out=dropped,
            )
            result.pipeline_note = "saved as a re-runnable pipeline" + (
                f" — but {len(dropped)} step(s) could not be made repeatable and were left out, "
                f"so it reproduces less than this run did. First reason: {dropped[0]}"
                if dropped else ""
            )
        except PipelineError as e:
            # Not every investigation has a replayable spine (a run that only
            # read files, or one whose steps cannot be re-pointed at new data).
            # Say why rather than leaving an empty panel to be interpreted.
            result.pipeline_note = str(e)
        except Exception:  # pragma: no cover - promotion must never kill a run
            logger.exception("pipeline promotion failed for %s", self.project_id)
            result.pipeline_note = "pipeline promotion failed; see the server log"

    # ------------------------------------------------------------------
    # Plan adherence
    # ------------------------------------------------------------------
    def _mark_plan_step(self, tool: str, step_index: int) -> None:
        """Tick off the first pending plan step this tool satisfies."""
        for ps in self.plan_steps:
            if ps["action"] == tool and ps["executed_at_step"] is None:
                ps["executed_at_step"] = step_index
                return

    def plan_progress(self) -> str:
        """The plan with each step marked done or pending, for the prompt."""
        lines = []
        for ps in self.plan_steps:
            done = ps["executed_at_step"]
            mark = f"[done @ step {done}]" if done is not None else "[PENDING]"
            lines.append(
                f"  {ps['index'] + 1}. {mark} {ps['action']} — {ps['purpose']}"
                + (f"  ({ps['detail']})" if ps["detail"] else "")
            )
        return "\n".join(lines)

    def divergence_report(self, steps: list[Step]) -> list[dict[str, Any]]:
        """Where execution departed from the plan.

        Reported, never reconciled. Rewriting the plan to match what happened
        would make every run look perfectly pre-registered, which is precisely
        the claim a pre-registration is supposed to be able to fail.
        """
        if self.plan is None:
            return []
        out: list[dict[str, Any]] = [
            {
                "kind": "abandoned",
                "planStep": ps["index"] + 1,
                "action": ps["action"],
                "purpose": ps["purpose"],
                "detail": (
                    f"Planned step {ps['index'] + 1} ({ps['action']}) was never executed. "
                    "The conclusions therefore rest on less than the plan proposed."
                ),
            }
            for ps in self.plan_steps
            if ps["executed_at_step"] is None
        ]
        planned_actions = {ps["action"] for ps in self.plan_steps}
        for tool in dict.fromkeys(s.tool for s in steps if s.ok):
            # File and read tools are the mechanics of any step; only the
            # measuring tools change what was tested.
            if tool in _GROUNDING_TOOLS and tool not in planned_actions:
                out.append({
                    "kind": "unplanned",
                    "planStep": None,
                    "action": tool,
                    "purpose": "",
                    "detail": (
                        f"'{tool}' produced evidence but appears in no plan step, so its "
                        "results were not pre-registered."
                    ),
                })
        return out

    def pre_registration_report(self) -> list[dict[str, Any]]:
        """Every registration, with the ordering that decides whether it counts."""
        out = []
        for key, r in self.registered.items():
            # Read the index the verdict was actually decided against, not a
            # fresh lookup: they disagree for any registration without a feature.
            first = r.get("first_tested_at_step")
            if first is None and r.get("feature"):
                first = self.first_test_step.get(r["feature"])
            out.append({
                "key": key,
                "hypothesis": r.get("hypothesis"),
                "falsifier": r.get("falsifier"),
                "feature": r.get("feature") or "",
                "source": r.get("source", "model"),
                "registeredAtStep": r.get("registered_at_step"),
                "firstTestedAtStep": first,
                "tested": bool(r.get("tested")),
                # None means "never tested", which is neither a pass nor a fail.
                "preRegistered": r.get("pre_registered"),
                "matchedBy": r.get("matched_by"),
                # The judgement, not just the ordering. `preRegistered` only ever
                # said "this was written down before it was tested"; `verdict`
                # says whether the prediction held, was refuted, or was answered
                # by a test that could not evaluate it at all.
                "verdict": r.get("verdict"),
                "structured": (
                    r["structured"].to_dict() if r.get("structured") is not None else None
                ),
            })
        return out

    def _count_ranked_associations(
        self, signals: list[dict[str, Any]], target: str, step_index: int
    ) -> str:
        """Put rank_signals' comparisons into the denominator where possible.

        One rank_signals call measures k associations. Every one of them is a
        chance to see a spurious effect, and the model then picks the top of
        that list to test — so leaving all k out of the denominator understates
        the false-discovery rate by exactly the amount that matters most.

        For the numeric signals the p-value is not estimated, it is DERIVED:
        rank_signals reports |pearson r| and n, and the two-sided p of a Pearson
        r is a closed-form function of (r, n) via t = r*sqrt(n-2)/sqrt(1-r^2).
        Same statistic, same data, no new assumption.

        Categorical signals are scored by group-mean spread over sd, which is
        not a test statistic with a null distribution, so no p-value exists for
        them. They are reported as uncounted rather than assigned a number.
        """
        from scipy import stats as _st

        counted, uncountable = 0, 0
        for s in signals:
            r, n = s.get("effect_size"), s.get("n")
            if s.get("kind") == "numeric" and isinstance(r, (int, float)) and isinstance(n, int) and n > 2:
                r = min(abs(float(r)), 0.999999)
                t = r * ((n - 2) ** 0.5) / ((1 - r * r) ** 0.5)
                p = float(2 * _st.t.sf(abs(t), n - 2))
                self.tests_run.append({
                    "feature": s.get("feature"), "target": target, "p_value": p,
                    "source": "rank_signals",
                })
                counted += 1
            else:
                uncountable += 1

        if uncountable:
            self.uncounted_tests.append({
                "source": "rank_signals",
                "step": step_index,
                "detected_call_sites": uncountable,
                "counted_in_denominator": False,
                "detail": (
                    f"{uncountable} categorical signal(s) were scored by group-mean spread, "
                    "which has no null distribution here, so no p-value exists to correct."
                ),
            })
        parts = []
        if counted:
            parts.append(
                f"{counted} numeric association(s) added to this run's multiple-comparisons "
                "denominator (two-sided Pearson p derived from the reported r and n)"
            )
        if uncountable:
            parts.append(
                f"{uncountable} categorical signal(s) NOT added: their score is a spread ratio, "
                "not a test statistic, so no p-value exists to correct"
            )
        return ("\n\nMULTIPLICITY: " + "; ".join(parts) + ".") if parts else ""

    def _lookup_registration(self, feature: str) -> Optional[dict[str, Any]]:
        """Find the registration covering `feature`, however it was keyed.

        Registrations are keyed by feature when the model gave one and by a
        positional 'h<n>' when it did not, and a plan's hypotheses name no
        feature at all — so an exact-key lookup reported genuinely
        pre-registered claims as exploratory. Falls back to a claim-text match
        and RECORDS that it did, because a name appearing in a sentence is
        weaker evidence than the model naming the column.
        """
        if not feature:
            return None
        direct = self.registered.get(feature)
        if direct:
            return direct
        for r in self.registered.values():
            if (r.get("feature") or "") == feature:
                return r
        word = re.compile(r"\b" + re.escape(feature) + r"\b", re.I)
        for r in self.registered.values():
            if r.get("feature"):
                continue
            if word.search(str(r.get("hypothesis") or "")):
                r["matched_by"] = "the feature name appears in the pre-registered claim"
                return r
        return None

    # ------------------------------------------------------------------
    def _next_action(
        self, objective: str, dataset_path: Optional[str], history: list[str]
    ) -> Optional[dict[str, Any]]:
        """Ask the model for one action. Returns None if the layer could not answer."""
        volatile = [f"OBJECTIVE: {objective}"]
        if dataset_path:
            volatile.append(f"DATASET: {dataset_path}")

        # Past `_HISTORY_KEEP` turns the window starts DROPPING turns, and what
        # they established leaves the prompt with no record that it existed.
        # That is goal drift with a mechanism: the constraint the user gave at
        # turn 2, and the avenue ruled out at turn 5, are simply gone by turn
        # 14, so the run re-opens a dead end or answers a question nobody asked.
        #
        # The turns are not summarised -- summarising is what loses the specific
        # instruction. They are RE-DERIVED from the store as a structured
        # handoff: objective, plan with per-step status, what was ruled out and
        # why, and the open question. One source of truth, so this can never
        # disagree with the ledger.
        #
        # The trigger is the truncation point ITSELF rather than a step count or
        # a token threshold, because the truncation point is already where
        # information leaves; anything else would be a second, drifting
        # definition of "the context is full".
        handing_off = len(history) > _HISTORY_KEEP
        if handing_off:
            volatile.append(build_handoff(
                self.project_id, self.run_id,
                # REQUIRED, not optional. Steps are persisted as they happen but
                # the pre-registration ledger is written only when the run ENDS,
                # so a mid-run handoff without this shows no pre-registered
                # hypotheses at all, and a fresh context quietly abandons -- or
                # re-registers -- claims this run already committed to. Same key
                # and shape `save_run_state` persists, so there is one spelling.
                live={"preRegistration": self.pre_registration_report()},
            ).render())

        # Skipped once the handoff is in: it already carries the plan with
        # per-step status and the untested pre-registrations, from the same
        # call. Three restatements of one fact cannot disagree, but they make
        # the prompt noisiest at exactly the point it is under most pressure.
        if self.plan_steps and not handing_off:
            # The plan is the spine: without it in the prompt, step 9 drifts off
            # the question step 1 was asked, and the pre-registered hypotheses
            # stop being the ones actually tested.
            volatile.append("\n".join([
                "PLAN (pre-registered before this run; it is the spine you execute against):",
                f"  approach: {getattr(self.plan, 'approach', '')}",
                self.plan_progress(),
                "Work the PENDING steps in order. If the evidence makes one pointless, say so "
                "in your `thought` and move on — the divergence is recorded either way, so "
                "skipping silently gains you nothing and costs the reader the reason.",
            ]))
        registered = [r for r in self.registered.values() if not r.get("tested")]
        if registered and not handing_off:
            volatile.append("\n".join(
                ["PRE-REGISTERED AND NOT YET TESTED:"]
                + [f"  • {r['hypothesis']}\n    falsified if: {r['falsifier']}" for r in registered]
            ))
        volatile.append("WORKSPACE:\n" + wt.workspace_tree(self.project_id))

        # BESIDE the handoff, not inside it, and emitted on EVERY turn including
        # the ones before a handoff exists.
        #
        # The handoff is a record of THIS RUN — objective, plan with per-step
        # status, what was ruled out, the findings, the files this run wrote. The
        # affordance block is a statement about the WORKSPACE: a credential in
        # the vault, a model with a fitted artefact, whether these rows carry a
        # clock, a withheld knowledge claim. Not one of those facts is in a
        # handoff, so this restates nothing (the rule that suppressed the plan
        # and pre-registration blocks) and folding it in would make a bounded,
        # reducible artifact carry something its reduction ladder has no ranking
        # for. It also has to be present at turn 1, where there is no handoff at
        # all — and turn 1 of an empty workspace is exactly when "there is no
        # dataset here, acquisition is the only move" needs saying.
        #
        # It sits after WORKSPACE because it is the same store read one level up:
        # the tree says which files exist, this says what having them makes
        # possible. Its own budget, from the same ContextBudget everything else
        # uses; empty when the workspace has nothing true to offer.
        affordances = _affordances.build(
            self.project_id,
            # The REAL enum, so a block can never name a tool this loop does not
            # have — the same derivation each subagent makes from its allow-list.
            tools=ACTION_SCHEMA["properties"]["tool"]["enum"],
            dataset_path=dataset_path or self.dataset_path,
            # The model object, so the block's budget is a twentieth of THIS
            # window. Without it `ContextBudget.detect()` falls to the default
            # 32k and the block takes the same 1,275 tokens on a 200k model,
            # dropping offers there was room for.
            llm=self.llm,
        )
        if affordances:
            volatile.append(affordances)

        if history:
            # Most recent last: the tail is what the next decision depends on.
            older = (
                f" (the last {_HISTORY_KEEP} turns; everything older is in the "
                "handoff above)" if handing_off else ""
            )
            volatile.append(
                f"HISTORY{older}:\n" + "\n\n".join(history[-_HISTORY_KEEP:])
            )
        volatile.append("Emit the next single action as JSON.")

        # THE STATIC PREAMBLE, derived for THIS turn rather than sent whole.
        # `affordances` is the input, which is why it is computed above and read
        # here: it is the module that already knows what this workspace can do,
        # so reachability is read off its answer instead of being decided a
        # second time (see `reachable_tools`).
        #
        # The reachable set changes only when the WORKSPACE changes — a
        # credential appears, a model is fitted, a profile records an ordered
        # column — so the stable prefix is still stable across most turns of a
        # run and still caches. It is deliberately not keyed on anything
        # per-turn: a prefix that changes every turn would miss the prompt cache
        # on every turn, which is a bigger bill than the one being cut.
        reachable = reachable_tools(
            ACTION_SCHEMA["properties"]["tool"]["enum"],
            dataset_path=dataset_path or self.dataset_path,
            affordance_block=affordances,
        )
        prompt = PromptPlan(stable=compressed_rules(reachable), volatile=volatile)
        schema = compressed_action_schema(reachable)

        # What the finish turn will cost, measured on the prompt actually sent.
        # The client appends the wire schema to the stable prefix and charges
        # the budget for the whole thing, so the reserve counts both halves or
        # it under-reserves by ~1,100 tokens and the answer is the thing that
        # does not fit.
        self._last_prompt_tokens = preamble_tokens(reachable) + estimate_tokens(
            prompt.volatile_text()
        )

        res = self.llm.complete(prompt, schema=schema, budget=self.budget)
        if not res.ok or not isinstance(res.data, dict):
            self._last_reason = res.reason
            logger.info("Agent loop halted: %s", res.reason)
            return None
        return res.data

    # ------------------------------------------------------------------
    @contextmanager
    def _detached_evidence(self):
        """Run tools whose results may NOT become this run's evidence.

        A subagent holds the parent's `_execute`, and `_execute` writes the
        parent's run state directly (`self.ledger.add_profile(...)`,
        `add_test(...)`, `tests_run.append(...)`). Shared, a subagent's
        `profile_dataset` certified the parent's answer at confidence 1.0 for a
        figure that appears in no step of this run — a summary grounding the
        claim it was written to support, which is the exact collapse the
        provenance system exists to prevent. This swap is the ONLY thing that
        makes that sentence true; before it the sentence was written in five
        places and enforced in none.

        Six more fields ride along because they are the same defect in different
        clothes: `tests_run` is the Benjamini-Hochberg denominator;
        `first_test_step` froze at the subagent's step, so a hypothesis
        registered before every parent test was reported as NOT pre-registered;
        and `registered` / `adjudications` / `_walk_forward` let an adversary
        re-measuring a finding supersede the parent's own verdict as "attempt 2".

        Yields the detached state, because dropping it silently is the other way
        to be wrong: see `_declare_subagent_tests`.
        """
        fields = ("ledger", "tests_run", "first_test_step", "uncounted_tests",
                  "registered", "adjudications", "_walk_forward")
        saved = {f: getattr(self, f) for f in fields}
        detached: dict[str, Any] = {
            "ledger": EvidenceLedger(), "tests_run": [], "first_test_step": {},
            "uncounted_tests": [], "registered": {}, "adjudications": {},
            "_walk_forward": {},
        }
        for f in fields:
            setattr(self, f, detached[f])
        try:
            yield detached
        finally:
            for f in fields:
                setattr(self, f, saved[f])

    def _declare_subagent_tests(
        self, name: str, step_index: int, detached: dict[str, Any]
    ) -> None:
        """Declare false-discovery budget a subagent spent that this run cannot count.

        Its p-values do not belong in this run's denominator — they were measured
        against evidence this run never saw — but they were still spent, and an
        FDR figure that quietly ignores them is understated, which is the one
        direction it must never be wrong in. Declared, never counted: "outside
        the denominator" and "did not happen" are different facts.
        """
        sites = len(detached["tests_run"]) + sum(
            int(u.get("detected_call_sites") or 0) for u in detached["uncounted_tests"]
        )
        if not sites:
            return
        self.uncounted_tests.append({
            "source": f"subagent:{name}",
            "step": step_index,
            "detected_call_sites": sites,
            "counted_in_denominator": False,
            "detail": (
                f"The {name} subagent ran {sites} statistical test(s)/call site(s) in its own "
                "context. None entered this run's Benjamini-Hochberg denominator — they were "
                "measured against evidence this run never saw — so the correction reported "
                "here is a floor, not a count."
            ),
        })

    # ------------------------------------------------------------------
    def _execute(
        self, tool: str, action: dict[str, Any], step_index: int = 0
    ) -> tuple[str, bool, Optional[str]]:
        """Run one tool. Returns (observation, ok, error_class).

        Every branch returns the REAL result. A failure returns the real error,
        because a model that is told its broken script worked will build on sand.
        """
        pid = self.project_id
        try:
            if tool == "list_files":
                out = wt.list_files(pid, str(action.get("pattern") or "**/*"))
                return json.dumps(out, indent=2, default=str), True, None

            if tool == "design_pipeline":
                from app.engines import pipeline_design
                from app.engines.pipeline_graph import GraphError as _GraphError

                try:
                    out = pipeline_design.apply(
                        pid,
                        str(action.get("action") or "show"),
                        kind=action.get("kind"),
                        title=action.get("title"),
                        capability=action.get("capability"),
                        args=action.get("args") or {},
                        needs=action.get("needs") or [],
                        credentials=action.get("credentials") or [],
                        node_id=action.get("node_id"),
                        first=action.get("first"),
                        source=action.get("source"),
                        target=action.get("target"),
                        claim=action.get("claim"),
                        verdict=action.get("verdict"),
                        objective=action.get("objective"),
                        name=action.get("name"),
                        note=action.get("thought"),
                    )
                except _GraphError as e:
                    # A design refusal is a normal conversational turn ("you
                    # cannot start with a model"), not a failure to report as a
                    # broken tool — the message is written to be relayed.
                    return str(e), False, "InvalidArguments"
                return out[:MAX_OBSERVATION_CHARS], True, None

            if tool == "search_files":
                regex = str(action.get("regex") or action.get("pattern") or "")
                if not regex.strip():
                    return "search_files needs 'regex'.", False, "InvalidArguments"
                out = wt.search_files(
                    pid, regex, glob=str(action.get("glob") or "**/*")
                )
                return json.dumps(out, indent=2, default=str), True, None

            if tool == "read_file":
                out = wt.read_file(pid, str(action.get("path") or ""))
                return (out.get("content") or out.get("note") or ""), True, None

            if tool == "write_file":
                path = str(action.get("path") or "")
                body = str(action.get("content") or "")
                refusal = _export_lane_refusal(path, body)
                if refusal:
                    return refusal, False, "InvalidArguments"
                out = wt.write_file(pid, path, body)
                return json.dumps(out, indent=2), True, None

            if tool == "edit_file":
                path = str(action.get("path") or "")
                # The text being ADDED. An edit that assembles a program across
                # several small edits is not caught here — it is caught at
                # `/download`, which now reads the finished file's contents.
                new_text = str(action.get("new_string") or "")
                refusal = _export_lane_refusal(path, new_text)
                if refusal:
                    return refusal, False, "InvalidArguments"
                out = wt.edit_file(
                    pid, path,
                    str(action.get("old_string") or ""), new_text,
                )
                return json.dumps(out, indent=2), True, None

            if tool == "run_python":
                code = str(action.get("code") or "")
                if not code.strip():
                    return "run_python requires 'code'.", False, "InvalidArguments"
                # project_id is what puts the child in THIS project's directory.
                # Without it every run_python ran with cwd = the shared
                # workspace root: it could read and write another project's
                # files, and a script written with write_file could not be
                # opened by its own relative path.
                res = self.registry.invoke(
                    "sandbox_execute_python", code=code, project_id=pid,
                )
                body = (
                    f"exit_ok={res.get('success')}  "
                    f"duration={res.get('duration_sec')}s  peak_ram={res.get('peak_ram_mb')}MB\n"
                    f"--- stdout ---\n{(res.get('stdout') or '').strip()}\n"
                )
                if not res.get("success"):
                    body += f"--- stderr ---\n{(res.get('stderr') or '').strip()}\n"

                # A test run here spends the same false-discovery budget as one
                # run through test_hypothesis, but produces no p-value this
                # process can read, so it cannot enter the BH denominator. It is
                # recorded and reported instead — an FDR figure that quietly
                # ignores half the tests is worse than no figure at all.
                hits = len(_UNCOUNTED_TEST_CALL_RE.findall(code))
                if hits and res.get("success"):
                    self.uncounted_tests.append({
                        "source": "run_python",
                        "step": step_index,
                        "detected_call_sites": hits,
                        "counted_in_denominator": False,
                        "detail": (
                            f"{hits} statistical call site(s) in this script. This is a LOWER "
                            "BOUND: a call in a loop, or .corr() over a frame, is many tests. "
                            "No p-value is recoverable from stdout, so none entered the "
                            "multiple-comparisons denominator."
                        ),
                    })
                    body += (
                        f"\nNOTE: {hits} statistical call site(s) detected in this script. They "
                        "are NOT in the multiple-comparisons denominator, because no p-value "
                        "from them is machine-readable here. Use test_hypothesis for anything "
                        "you intend to report as significant.\n"
                    )
                # A script traceback used to carry errorClass=None while every
                # other failure carried a class, so the one failure the agent
                # hits most was the one no consumer could branch on.
                ok = bool(res.get("success"))
                return body[:MAX_OBSERVATION_CHARS], ok, None if ok else "ExecutionFailed"

            if tool == "profile_dataset":
                from app import store as _store

                path = str(action.get("path") or "")
                out = self.registry.invoke("dataset_profile", file_path=str(wt.resolve_in_project(pid, path)))
                self.ledger.add_profile(out)
                # STORE it, not just ledger it. `affordances._ordering` reads the
                # STORED profile — it is what decides between "these rows are
                # ordered in time, here is the column" and "nothing here knows
                # this file's shape; profile_dataset settles it". Without this
                # line the second one came back on every subsequent turn no
                # matter how many times the agent obeyed it, which is a block
                # instructing the model to do something it has already done.
                #
                # Guarded: the profile is already measured, already in the
                # ledger and already on its way back to the model. A store that
                # will not open is a reason for the next turn to be told less,
                # never a reason to report this measurement as FAILED.
                try:
                    _store.upsert_project(pid, dataset_profile=out)
                except Exception:
                    logger.debug("could not store the dataset profile", exc_info=True)
                # Said once, HERE, where the file enters the run: whether these
                # rows are ordered decides which tests are valid on them, and a
                # constraint stated up front costs nothing while a refusal
                # discovered three turns later costs a turn and reads as the
                # harness changing its mind.
                from app.engines import dataset_nature as _dn

                nature = _dn.describe(wt.resolve_in_project(pid, path))
                return (
                    json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS]
                    + "\n\n" + nature.as_prompt_block()
                )[:MAX_OBSERVATION_CHARS], True, None

            if tool == "rank_signals":
                path = str(action.get("path") or "")
                target = str(action.get("target") or "")
                result = self.registry.invoke(
                    "investigation_rank_signals",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    target=target,
                )
                out = result.get("signals") or []
                status = result.get("status")
                if out:
                    # A ranking exists now, so superlative claims become checkable.
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.STATISTICAL_TEST,
                        content=json.dumps(out, default=str),
                        ref_id="rank_signals",
                        meta={"ranking": True, "ranked_features": [s.get("feature") for s in out]},
                    ))
                note = self._count_ranked_associations(out, target, step_index)
                # The old code appended `or "[] (no measurable association)"` to
                # a json.dumps — which is "[]", a TRUTHY string, so the `or`
                # branch was unreachable and the model saw a bare [] for four
                # different facts, one of which was "your target is a typo".
                body = (
                    f"STATUS: {status} — {result.get('detail')}\n"
                    + json.dumps(out, indent=2, default=str)
                    + note
                )
                # A missing target / unreadable file is a bad ARGUMENT, not an
                # empty result: reporting it as ok=True is how the agent
                # concluded there was no signal in data it never read.
                ok = status in ("ok", "no_association")
                return (
                    body[:MAX_OBSERVATION_CHARS], ok,
                    None if ok else "InvalidArguments",
                )

            if tool == "transform_data":
                path = str(action.get("path") or "")
                ops = action.get("ops")
                if not isinstance(ops, list) or not ops:
                    return (
                        "transform_data needs a non-empty 'ops' list, e.g. "
                        "[{'op':'dedupe'},{'op':'impute','columns':['age'],'strategy':'median'}].",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke(
                    "data_transform",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    ops=ops,
                    output_path=str(action.get("output_path") or "") or None,
                )
                return json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "train_model":
                # A TRAINED MODEL PERSISTS, so the user has to have asked for it.
                # The same rule as pipeline promotion and for the same measured
                # reason: artifacts nobody requested fill the shelves the product
                # uses to show what it produced.
                #
                # Gated HERE and deliberately NOT inside `capabilities._train_model`
                # or `pipeline_engine`: a stored pipeline replaying `model_train`
                # is the user's own consent from the moment they saved it, and
                # gating the replay would refuse "design once, run repeatedly".
                _d = consent.gate(
                    consent.KIND_MODEL, self.understanding,
                    subject="the cross-validated comparison is in this run's results",
                )
                if not _d.granted:
                    return _d.offer, False, "NotRequested"
                path = str(action.get("path") or "")
                out = self.registry.invoke(
                    "model_train",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    target=str(action.get("target") or "") or None,
                    project_id=pid,
                    run_id=self.run_id,
                    # Omitted, the capability picks the family the data qualifies
                    # for. Named, the user gets the family they asked for -- or
                    # the measured reason it was declined, which is the whole
                    # point of the catalogue reporting declines.
                    family=str(action.get("family") or "") or None,
                )
                self._save_trained_models(out)
                # The out-of-sample record, kept for the adjudicator. It is
                # produced here and nowhere else, so a hypothesis tested LATER
                # in the same run is judged against it; one tested earlier is
                # not, which is the honest ordering.
                wf = out.get("walkForward") or {}
                if wf.get("ran") and out.get("target"):
                    self._walk_forward[str(out["target"])] = dict(wf)
                return json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS], True, None


            if tool == "record_hypothesis":
                hypothesis = str(action.get("hypothesis") or "").strip()
                falsifier = str(action.get("falsifier") or "").strip()
                feature = str(action.get("feature") or "").strip()
                if not hypothesis or not falsifier:
                    return (
                        "record_hypothesis needs both 'hypothesis' and 'falsifier'. "
                        "A claim with no falsifier is not a hypothesis.",
                        False, "InvalidArguments",
                    )
                key = feature or f"h{len(self.registered) + 1}"
                # Stored as a STRUCTURE, not as prose. The falsifier used to be
                # a string the harness printed back at the model and never
                # compared to anything; `Hypothesis` carries the claimed
                # direction, the effect measure the claim is about, the controls
                # it says the effect survives, and the falsifier as
                # {statistic, comparator, threshold} — every one of which is
                # needed before a result can be judged rather than displayed.
                structured = _hypothesis_from({
                    "claim": hypothesis,
                    "feature": feature,
                    "target": str(action.get("target") or ""),
                    "direction": action.get("direction"),
                    "effect_measure": action.get("effect_measure"),
                    "controls": action.get("controls") or [],
                    "stratify_by": action.get("stratify_by"),
                    "falsifiers": action.get("falsifiers") or falsifier,
                    "registered_at_step": step_index,
                    "id": key,
                })
                # MERGE, never overwrite. Re-registering the same key used to
                # replace the record wholesale, which erased any adjudication
                # already standing against it: register, get REFUTED, register
                # the same claim again, and the run reports SUPPORTED with no
                # trace that the first verdict happened. That is p-hacking the
                # harness performs on the user's behalf, so the prior history
                # travels onto the new structure and the earliest blocking
                # verdict keeps standing.
                prior = self.registered.get(key) or {}
                prior_structured = prior.get("structured")
                if structured is not None and prior_structured is not None:
                    carried = list(getattr(prior_structured, "history", []) or [])
                    if carried:
                        structured.history = carried + list(structured.history or [])
                self.registered[key] = {
                    "hypothesis": hypothesis, "falsifier": falsifier,
                    "feature": feature,
                    # A re-registration does not un-test the claim.
                    "tested": bool(prior.get("tested")),
                    # The ordering is the whole check. See __init__. The FIRST
                    # registration is the one that counts — re-registering after
                    # seeing a result must not backdate the claim.
                    "registered_at_step": prior.get("registered_at_step", step_index),
                    "source": "model",
                    "structured": structured, "key": key,
                }
                already = self.first_test_step.get(feature) if feature else None
                lines = [
                    f"Recorded under '{key}' at step {step_index}.",
                    f"  hypothesis:   {hypothesis}",
                    f"  falsified if: {falsifier}",
                ]
                if structured is not None:
                    lines.append(
                        "  as a structure:  direction="
                        f"{structured.direction.value}  effect_measure="
                        f"{structured.effect_measure.value}"
                        + (f"  controls={structured.controls}" if structured.controls else "")
                        + (f"  stratify_by={structured.stratify_by}" if structured.stratify_by else "")
                    )
                    if structured.falsifiers:
                        lines.append(
                            "  checkable conditions: "
                            + "; ".join(f.describe() for f in structured.falsifiers)
                        )
                    else:
                        lines.append(
                            "  NO CHECKABLE CONDITION could be read from that falsifier. It "
                            "will be displayed, not evaluated. Re-record with `falsifiers`: "
                            "[{\"statistic\":\"odds_ratio\",\"comparator\":\"<=\","
                            "\"threshold\":1.0}] if you want a real verdict."
                        )
                if already is not None:
                    # Say it here, not only at the next test: the model should
                    # not learn at report time that its "prediction" was a story.
                    lines.append(
                        f"NOT PRE-REGISTERED: '{feature}' was already tested at step {already}, "
                        f"before this was recorded at step {step_index}. This is a post-hoc "
                        "statement and will be reported as one. Re-testing will not change that."
                    )
                else:
                    lines.append(
                        "This is on the record BEFORE any test of it. Run test_hypothesis next."
                    )
                return "\n".join(lines), True, None

            if tool == "test_hypothesis":
                from app.engines.verification_engine import (
                    anova_diagnostics, pearson_diagnostics,
                )
                import pandas as _pd

                path = str(action.get("path") or "")
                feature = str(action.get("feature") or "")
                target = str(action.get("target") or "")
                controls = [
                    str(c).strip() for c in (action.get("controls") or []) if str(c).strip()
                ]
                stratify_by = str(action.get("stratify_by") or "").strip() or None
                if not feature or not target:
                    return "test_hypothesis needs 'feature' and 'target'.", False, "InvalidArguments"

                df = _pd.read_csv(wt.resolve_in_project(pid, path))
                wanted = [feature, target] + controls + ([stratify_by] if stratify_by else [])
                missing = [c for c in wanted if c not in df.columns]
                if missing:
                    return (
                        f"{missing} is not a column. Available: "
                        f"{list(df.columns)}", False, "InvalidArguments",
                    )

                # ---- ordered rows: temporal, not cross-sectional ----------
                # Both branches below assume the rows are EXCHANGEABLE. Measured
                # through this tool on 200 pairs of independent random walks,
                # n=300: 176/200 = 88.0% reported significant — and 89-99% on
                # genuinely related pairs, i.e. no discrimination whatsoever.
                # `timeseries.analyse` gates on stationarity first and refuses a
                # level regression between two integrated series, which is the
                # only correct answer there; the refusal carries the first-
                # differences fit, so the user is refused and answered at once.
                #
                # `stratify_by` stays cross-sectional: a Simpson's reversal
                # inside levels is a different question and `timeseries` does
                # not estimate it. Saying so beats silently dropping it.
                order = None
                order_why = ""
                if not stratify_by:
                    from app.engines import dataset_nature as _dn

                    # ONE verdict. `dataset_nature` decided whether this file is
                    # temporal once, cached on its sha256, and that same verdict
                    # is already in the prompt this turn -- so the model was told
                    # the rows are ordered BEFORE it picked this test instead of
                    # being refused after. `order_for` answers the case the old
                    # `exclude=wanted` answered: an axis that is itself under
                    # test cannot also order the test, and it returns the
                    # sentence saying so.
                    nature = _dn.describe(wt.resolve_in_project(pid, path))
                    column, order_why = nature.order_for(exclude=wanted)
                    order = nature.order_detail if column else None
                if order:
                    from app.engines import timeseries as _ts

                    ts = _ts.analyse(
                        df, feature, target, controls=controls, order_by=order["column"]
                    )
                    if ts.get("status") == "error":
                        return (
                            "The temporal test could not be run: "
                            + str(ts.get("reason") or "no reason reported")
                            + "\n" + json.dumps(ts, indent=2, default=str)[:2000],
                            False, "ExecutionFailed",
                        )
                    refused = ts.get("status") == "refused"
                    # `observed_from_result` recognises multivariate's
                    # crude/adjusted FitResult shape by the presence of
                    # `reversal`. `timeseries` emits the identical blocks and no
                    # reversal, so without this every temporal test adjudicated
                    # INCONCLUSIVE. Nothing is invented: a temporal fit really
                    # is not stratified, and the headline rule (use `adjusted`
                    # only when it fitted) is copied so the verdict is passed
                    # the SAME estimate that is reported.
                    view = {**ts, "reversal": {
                        "verdict": "not assessed",
                        "detail": "a temporal fit is not stratified",
                    }}
                    if not (view.get("adjusted") or {}).get("available"):
                        view["adjusted"] = None
                    # How many distinct periods the evidence covers. Until this
                    # line `ledger.time_points()` had ZERO producers, so an
                    # unhedged TRUE temporal sentence ("revenue rose across the
                    # four quarters") was UNGROUNDED and zeroed the whole
                    # answer's confidence. It is stamped as the harness's own
                    # evidence because `add_test` deliberately strips
                    # `time_points` out of a result dict — that key can license
                    # a claim class, and a result block is parsed from stdout.
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(
                            f"the rows are ordered by {order['column']} and cover "
                            f"{order['n_periods']} distinct time points"
                        ),
                        ref_id=f"step-{step_index}:order",
                        meta={"time_points": int(order["n_periods"])},
                    ))
                    # A refusal reports no level estimate, but its differenced
                    # fit is a real measurement of the same columns, so one of
                    # the two is always worth grounding — and neither is worth
                    # grounding when both are absent.
                    if not refused or ts.get("differenced_p_value") is not None:
                        self.ledger.add_test(
                            view,
                            ref_id=f"step-{step_index}:test_hypothesis",
                            columns=[feature, target, *controls],
                        )
                    return self._finish_test(
                        result=view, feature=feature, target=target,
                        # A differenced fit the model may act on is a test
                        # spent, so it enters the denominator when the level
                        # fit was refused. Leaving it out understates the
                        # correction owed.
                        p_value=(ts.get("differenced_p_value") if refused
                                 else ts.get("p_value")),
                        n_used=int(ts.get("n") or 0), step_index=step_index,
                        header=(
                            f"TEST: timeseries  feature={feature}  target={target}  "
                            f"n={ts.get('n')}  status={ts.get('status')}  "
                            f"order_by={ts.get('order_by')}  model={ts.get('model')}  "
                            f"measure={ts.get('effect_measure')}"
                            + (f"  controls={controls}" if controls else "")
                        ),
                        detail=self._temporal_detail(ts),
                    )

                # ---- adjusted / stratified -------------------------------
                # This is the branch the product is sold on. Until it existed
                # the whole measuring surface was bivariate, so a hypothesis
                # about an ADJUSTED odds ratio was answered with a Pearson r and
                # the harness called that a pass. `controls` holds columns fixed;
                # `stratify_by` re-estimates inside every level and compares the
                # signs, which is what makes a Simpson's-paradox reversal a
                # measured fact rather than a paragraph in a prompt.
                if controls or stratify_by:
                    from app.engines import multivariate as _mv

                    mv = _mv.analyse(
                        df, feature, target, controls=controls, stratify_by=stratify_by
                    )
                    if mv.get("status") != "ok":
                        return (
                            "The adjusted model did not fit: "
                            + str(mv.get("reason") or "no reason reported")
                            + "\n" + json.dumps(mv, indent=2, default=str)[:2000],
                            False, "ExecutionFailed",
                        )
                    p_value = mv.get("p_value")
                    n_used = int(mv.get("n") or 0)
                    # Which columns this test actually held together. A claim
                    # about the joint behaviour of three columns is not answered
                    # by a test over two of them, and this set is what lets the
                    # gate check that — it is why a relational claim like "the
                    # sign reverses inside each tier" can ground at all.
                    self.ledger.add_test(
                        mv,
                        ref_id=f"step-{step_index}:test_hypothesis",
                        columns=[feature, target, *controls]
                        + ([stratify_by] if stratify_by else []),
                    )
                    return self._finish_test(
                        result=mv, feature=feature, target=target, p_value=p_value,
                        n_used=n_used, step_index=step_index,
                        header=(
                            f"TEST: multivariate  feature={feature}  target={target}  "
                            f"n={n_used}  model={mv.get('model')}  "
                            f"measure={mv.get('effect_measure')}"
                            + (f"  controls={controls}" if controls else "")
                            + (f"  stratify_by={stratify_by}" if stratify_by else "")
                        ),
                        detail=self._multivariate_detail(mv),
                    )

                # ---- bivariate (unchanged) -------------------------------
                y = _pd.to_numeric(df[target], errors="coerce")
                x_num = _pd.to_numeric(df[feature], errors="coerce")
                # A column is numeric when its VALUES are numbers, not when
                # enough of them are. At 0.8 a genuine measurement with 30%
                # missing fell to the categorical branch and became an ANOVA
                # over ~200 groups — one group per distinct value — which is a
                # different question, silently answered, under the same label.
                #
                # `parsed` is the share of NON-MISSING values that parse. A
                # missing value says nothing about the column's type, so it is
                # excluded from the denominator rather than counted as evidence
                # against it. The multivariate path already draws this line
                # (`_numeric_fraction` divided by the row count and had exactly
                # this bug, fixed in an earlier cycle); this is the bivariate
                # branch inheriting the same rule instead of keeping a second.
                present = df[feature].notna()
                n_present = int(present.sum())
                parsed = float(x_num[present].notna().mean()) if n_present else 0.0
                numeric = parsed >= 0.9

                if numeric:
                    pair = _pd.concat([x_num, y], axis=1).dropna()
                    diag = pearson_diagnostics(pair.iloc[:, 0], pair.iloc[:, 1])
                else:
                    pair = _pd.concat([df[feature], y], axis=1).dropna()
                    pair.columns = ["g", "y"]
                    groups = [g["y"].tolist() for _, g in pair.groupby("g") if len(g) >= 2]
                    diag = anova_diagnostics(groups)

                # The diagnostics never emit a key called "p_value": pearson
                # returns pearson_p (plus spearman_p), anova returns
                # recommended_p / welch_p / classic_p. Reading "p_value" made
                # every entry None, so benjamini_hochberg filtered them all out
                # and reported n_tests=0 — a multiplicity correction that
                # corrected nothing, presented to the model as if it had.
                p_value = (
                    diag.get("recommended_p")
                    if not numeric
                    else diag.get("pearson_p")
                )
                if p_value is None:
                    p_value = diag.get("welch_p") or diag.get("classic_p")
                legacy = {
                    "test": "pearson" if numeric else "anova",
                    "feature": feature, "target": target,
                    "n": int(len(pair)), "p_value": p_value,
                }
                legacy["pearson_r" if numeric else "welch_f"] = (
                    diag.get("pearson_r") if numeric else diag.get("welch_f")
                )
                return self._finish_test(
                    result=legacy, feature=feature, target=target, p_value=p_value,
                    n_used=int(len(pair)), step_index=step_index,
                    header=(
                        f"TEST: {'pearson' if numeric else 'anova'}  feature={feature}  "
                        f"target={target}  n={len(pair)}"
                    ),
                    detail=json.dumps(diag, indent=2, default=str)[:2500],
                )

            if tool == "test_precedence":
                from app.engines import data_engine as _de
                from app.engines import leadlag as _ll
                import pandas as _pd

                path = str(action.get("path") or "")
                feature = str(action.get("feature") or "")
                target = str(action.get("target") or "")
                controls = [
                    str(c).strip() for c in (action.get("controls") or []) if str(c).strip()
                ]
                order_by = str(action.get("order_by") or "").strip() or None
                try:
                    max_lag = max(1, int(action.get("max_lag") or 12))
                except (TypeError, ValueError):
                    max_lag = 12
                if not feature or not target:
                    return (
                        "test_precedence needs 'feature' and 'target': it answers whether "
                        "`feature` precedes `target` in time.",
                        False, "InvalidArguments",
                    )

                df = _pd.read_csv(wt.resolve_in_project(pid, path))
                wanted = [feature, target] + controls + ([order_by] if order_by else [])
                missing = [c for c in wanted if c not in df.columns]
                if missing:
                    return (
                        f"{missing} is not a column. Available: {list(df.columns)}",
                        False, "InvalidArguments",
                    )
                if order_by is None:
                    from app.engines import dataset_nature as _dn

                    # Read the run's one verdict rather than asking again: this
                    # branch and test_hypothesis's used to be able to disagree
                    # about the same file.
                    order_by, _order_why = _dn.describe(
                        wt.resolve_in_project(pid, path)
                    ).order_for(exclude=[feature, target, *controls])
                if order_by is None:
                    # Precedence is a statement about ORDER. Running it on rows
                    # whose order is the order they happen to sit in the file
                    # would answer a question the data cannot pose.
                    return (
                        "test_precedence needs rows that are ordered in time, and no column "
                        f"in {path} orders these rows. Pass `order_by` naming the time "
                        "column, or use test_hypothesis — 'does X precede Y' is not a "
                        "question this file can answer.",
                        False, "InvalidArguments",
                    )

                out = _ll.analyse(
                    df, feature, target, order_by=order_by,
                    controls=controls, max_lag=max_lag,
                )
                direction = str(out.get("direction") or "ASSUMPTION_VIOLATED")
                # Every verdict gets a sentence a report can carry. REFLECTS is
                # the reason this tool exists: a research engine that can only
                # report discoveries is a correlation printer with manners, and
                # "it reflects" is the answer the flagship demo's fourth
                # hypothesis actually has.
                cross = out.get("cross_correlation") or {}
                pre = out.get("precedence") or {}
                # The HEADLINE numbers, not the whole object. `out` carries a
                # 25-entry rho profile; admitting all of it would widen the
                # grounding pool by two dozen incidental correlations, which is
                # the same defect the ledger already guards against for dataset
                # profiles. These are the figures a report would cite.
                self.ledger.add_test(
                    {
                        "test": "leadlag", "feature": feature, "target": target,
                        "controls": controls, "direction": direction,
                        "n": cross.get("n"),
                        "peak_lag": cross.get("peak_lag"),
                        "peak_rho": cross.get("peak_rho"),
                        "asymmetry_p_value": (cross.get("asymmetry") or {}).get("p_value"),
                        "forward_p_value": (pre.get("forward") or {}).get("p_value"),
                        "reverse_p_value": (pre.get("reverse") or {}).get("p_value"),
                    },
                    ref_id=f"step-{step_index}:test_precedence",
                    columns=[feature, target, *controls],
                )
                # Two nested F tests were spent here and neither is on the flat
                # contract as a headline p-value, so they are declared rather
                # than quietly left out of the false-discovery denominator.
                self.uncounted_tests.append({
                    "source": "test_precedence",
                    "step": step_index,
                    "detected_call_sites": 2,
                    "counted_in_denominator": False,
                    "detail": (
                        f"the bidirectional nested F for {feature} <-> {target}. Two tests, "
                        "reported as a direction rather than as a headline p-value, so "
                        "neither entered the BH denominator."
                    ),
                })
                body = [
                    f"PRECEDENCE: {direction}  feature={feature}  target={target}  "
                    f"order_by={order_by}  max_lag={max_lag}"
                    + (f"  controls={controls}" if controls else ""),
                    "",
                    _PRECEDENCE_MEANING.get(direction, ""),
                    "",
                    str(out.get("summary") or out.get("reason") or ""),
                ]
                if out.get("differenced_direction"):
                    body.append(
                        f"ON FIRST DIFFERENCES the direction is "
                        f"{out['differenced_direction']} — on trending series the level "
                        "test refuses almost every time, so this is usually the answer."
                    )
                if cross.get("available"):
                    body.append(
                        f"CROSS-CORRELATION: peak at lag {cross.get('peak_lag')} "
                        f"(rho={cross.get('peak_rho')}), asymmetry p="
                        f"{(cross.get('asymmetry') or {}).get('p_value')}. A profile that "
                        "peaks at lag 0 is co-movement, not precedence."
                    )
                if out.get("caveat"):
                    body.append(f"CAVEAT: {out['caveat']}")
                body += [
                    "",
                    "Precedence is NOT causation. Report this as timing, and say what "
                    "experiment would earn a causal claim.",
                    json.dumps(out, indent=2, default=str)[:4000],
                ]
                return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "screen_leakage":
                from app.engines import dataset_nature as _dn

                path = str(action.get("path") or "")
                target = str(action.get("target") or "")
                resolved = wt.resolve_in_project(pid, path)
                # The file's nature already ran this screen once, against the
                # profiler's own target candidate. Re-running it is a second
                # read of the same bytes and a second chance for the two answers
                # to differ; the only case that genuinely needs a fresh screen
                # is a DIFFERENT target.
                nature = _dn.describe(resolved)
                if nature.leakage is not None and (not target or target == nature.target):
                    out = nature.leakage
                else:
                    import pandas as _pd
                    from app.engines.verification_engine import screen_leakage as _screen

                    profile = self.registry.invoke("dataset_profile", file_path=str(resolved))
                    out = _screen(profile, frame=_pd.read_csv(resolved), target=target or None)
                return json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "fetch_source":
                from app.engines import acquire

                url = str(action.get("url") or "").strip()
                if not url:
                    return "fetch_source needs 'url'.", False, "InvalidArguments"
                out = acquire.fetch_source(url, pid)
                if not out.get("ok"):
                    # ok=False means NOTHING was attached. Saying so plainly is
                    # the difference between the agent retrying and the agent
                    # analysing a file that is not there.
                    return (
                        f"NOTHING WAS ATTACHED. {out.get('error') or 'no reason reported'}",
                        False, "ExecutionFailed",
                    )
                return (
                    "ATTACHED: " + json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS]
                    + "\nProfile it with profile_dataset before citing anything from it.",
                    True, None,
                )

            if tool == "open_page":
                from app.engines import acquire

                url = str(action.get("url") or "").strip()
                if not url:
                    return "open_page needs 'url'.", False, "InvalidArguments"
                out = acquire.open_page(url, pid)
                # `note` is load-bearing: gated, robots and error are three
                # different facts and only one of them means "there is no data
                # here". Concluding "the page is empty" from an empty candidate
                # list without reading it is how a 403 becomes a finding.
                observation = (
                    f"NOTE (read this before concluding anything): {out.get('note')}\n"
                    + json.dumps(out.get("candidates") or [], indent=2, default=str)
                )
                return observation[:MAX_OBSERVATION_CHARS], True, None

            if tool == "fetch_api":
                url = str(action.get("url") or "").strip()
                if not url:
                    return (
                        "fetch_api needs 'url' — the exact address the user gave you. Do not "
                        "reconstruct one from memory; ask for it.",
                        False, "InvalidArguments",
                    )
                # A credential REFERENCE is refused here rather than resolved.
                # `${NAME}` becomes a value in exactly one place —
                # `PipelineEngine.run`, immediately before the invoke — and the
                # agent is not that place: `credentials.py` rule 4 is that a
                # value is never handed to a model, and a loop that resolved one
                # would put the key in the observation, the transcript and the
                # next prompt. So the refusal SAYS where authentication belongs.
                if "${" in url:
                    # The reference must move OUT of the url, not just out of
                    # this tool. `PipelineEngine.run` resolves a step's whole
                    # args dict, and the resolved url is then returned by the
                    # capability, written to the provenance sidecar and stored
                    # in the run record — so this sentence used to point the
                    # user at the one shape that leaks the key, using FRED as
                    # the example, which authenticates by query string.
                    # `headers` and `params` are the two slots nothing echoes,
                    # and `PipelineStep.validate` refuses a reference anywhere
                    # else.
                    return (
                        "That URL holds a ${NAME} credential reference, and this tool cannot "
                        "resolve one: a key must never pass through the transcript. Build a "
                        "pipeline SOURCE node instead — design_pipeline(action=add_node, "
                        "kind=source, capability=external_api_fetch, credentials=[\"NAME\"]) "
                        "— and keep the reference OUT of the url, which is recorded: put it "
                        "in args={\"params\": {\"api_key\": \"${NAME}\"}} for query-string "
                        "auth, or args={\"headers\": {\"Authorization\": \"Bearer "
                        "${NAME}\"}} for a bearer token. Those two are the only arguments "
                        "the run resolves at the moment of the call and never records. "
                        "Public endpoints work here as they are.",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke("external_api_fetch", url=url, project_id=pid)
                return (
                    "STORED (not parsed): "
                    + json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS]
                    + "\nProfile it with profile_dataset before citing any figure from it.",
                    True, None,
                )

            if tool == "delegate":
                name = str(action.get("subagent") or "").strip()
                sub_objective = str(action.get("objective") or "").strip()
                if name not in _subagent.SPECS:
                    # Nothing ran, so the step must not say a tool succeeded.
                    # This used to return ok=True carrying the refusal as its
                    # observation, and `_mark_plan_step` then ticked a planned
                    # step off on the strength of a delegation that never began.
                    # The catalogue travels WITH the refusal, rather than a
                    # pointer at the tool list. `delegate` is in no
                    # `_ALWAYS_REACHABLE`/`_DATASET_REACHABLE` set and no
                    # affordance names it, so compression reduces it to its
                    # headline on every turn of every run and drops the 607-char
                    # subagent catalogue attached to it — "read what they are
                    # for in the tool list" named a description that is not in
                    # the model's context and cannot be got into it (house rule
                    # 6). Same text, from `subagent.catalogue()`, so there is no
                    # second list here to drift.
                    return (
                        f"No subagent named {name!r}. Pass one of these in 'subagent' — "
                        "read what they are for here, not in the tool list, which does "
                        "not carry them on this turn:\n" + _subagent.catalogue(),
                        False, "InvalidArguments",
                    )
                if not sub_objective:
                    # The objective is the ONE input a subagent has: it is denied
                    # this conversation by construction, so an empty objective is
                    # a worker with no task spending the run's budget — and an
                    # adversary run that way came back 'stands', i.e. an empty
                    # grader clearing a finding. `record_hypothesis` refuses a
                    # missing falsifier for exactly this reason.
                    return (
                        f"delegate needs 'objective' — the whole task for the {name} "
                        "subagent, in words. It sees nothing of this conversation, so name "
                        "the file, the column and what you want decided.",
                        False, "InvalidArguments",
                    )
                # The subagent gets the PARENT'S llm and budget — its cost lands
                # in this run's scope, because a subagent's tokens are the run's
                # tokens and a separate bucket would hide a 3-10x multiple from
                # the only accounting that can stop it.
                #
                # `context` is built HERE, from facts, and carries no history:
                # there is no parameter on `subagent.run` that could take the
                # transcript, which is what makes the isolation structural
                # rather than a rule someone has to keep.
                #
                # `_detached_evidence` is the other half of that isolation, and
                # the half that was missing: the subagent holds `self._execute`,
                # which writes this run's ledger.
                with self._detached_evidence() as detached:
                    sub_result = _subagent.run(
                        name, sub_objective,
                        project_id=pid,
                        execute=self._execute,
                        llm=self.llm,
                        budget=self.budget,
                        registry=self.registry,
                        # The REAL step index. A hardcoded 0 stamped every
                        # subagent measurement `step-0:...` and froze
                        # `first_test_step` at 0 for that feature.
                        step_index=step_index,
                        context="\n".join(p for p in (
                            f"DATASET: {self.dataset_path}" if self.dataset_path else "",
                            "WORKSPACE:\n" + wt.workspace_tree(pid),
                        ) if p),
                    )
                self._declare_subagent_tests(name, step_index, detached)
                # ok=False is a real answer, not a broken tool: an adversary that
                # could not report says REFUTED, and that verdict counts. The two
                # ways a delegation runs NOTHING are refused above, as arguments.
                return sub_result.observation(), True, None

            if tool == "knowledge_context":
                # Deliberately NOT in _GROUNDING_TOOLS, and this comment is here
                # so nobody "fixes" the omission: a CORROBORATED scraped claim is
                # still not a measurement. Six independent sources saying a thing
                # is evidence about what is written down, not about the world, and
                # letting it ground a finding is exactly the collapse
                # `knowledge.py` was built to prevent.
                out = self.registry.invoke("knowledge_context", project_id=pid)
                return json.dumps(out, indent=2, default=str), True, None

            if tool == "web_search":
                query = str(action.get("query") or "").strip()
                if not query:
                    return (
                        "web_search needs 'query' — the question in words. It searches for "
                        "an ANSWER, not for a file: fetch_source is what finds a dataset.",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke("web_search", query=query)
                results = out.get("results") or []
                # The note leads, and it is not decoration. A list of titles and
                # snippets reads exactly like a list of findings, and the one
                # sentence saying it is not has to arrive BEFORE them.
                body = [f"SEARCH RESULTS — NOT FINDINGS. {out.get('note')}"]
                if not results:
                    # Two different facts, and a bare empty list conflates them.
                    body.append(str(out.get("problem") or "") or
                                "The engine answered and had nothing for that query.")
                    body.append(str(out.get("remediation") or ""))
                body.append(json.dumps(results, indent=2, default=str))
                return "\n".join(p for p in body if p)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "read_page":
                url = str(action.get("url") or "").strip()
                if not url:
                    return "read_page needs 'url'.", False, "InvalidArguments"
                out = self.registry.invoke("web_read_page", url=url)
                # `how` and `confidence` travel WITH the text, not beside it: a
                # figure lifted off a PDF's text layer and one OCR guessed at
                # 0.55 are different evidence, and the distinction only survives
                # if it is in front of the model rather than in a return value.
                head = (
                    f"READ {out.get('finalUrl') or url} ({out.get('how')}"
                    + (f", confidence {out.get('confidence')}"
                       if out.get("confidence") is not None else "")
                    + f"), {out.get('charCount')} characters."
                )
                ident = " ".join(
                    f"{label}: {out.get(key)}" for label, key in
                    (("DOI", "doi"), ("arXiv", "arxivId")) if out.get(key)
                )
                notes = [
                    head,
                    f"Identifiers — {ident} (a URL rots; these do not)." if ident else "",
                    f"CITATION: {out.get('citation')}",
                    str(out.get("problem") or ""),
                    "",
                    "WHAT THIS IS: the text of a page someone else wrote. It is not a "
                    "measurement and it does not ground a number. Use it to learn a method "
                    "or find a source, then measure over the rows in this workspace.",
                    "",
                    str(out.get("text") or ""),
                ]
                return "\n".join(p for p in notes if p)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "publish_signal":
                slug = str(action.get("slug") or "").strip()
                key = str(action.get("value_key") or "").strip()
                path = str(action.get("path") or "").strip()
                missing = [
                    n for n, v in (("slug", slug), ("value_key", key), ("path", path)) if not v
                ]
                if missing:
                    return (
                        f"publish_signal needs {', '.join(missing)}. It publishes a figure out "
                        "of a file this run produced as the next version of a signal the USER "
                        "declared; it cannot create the signal and it cannot guess the file.",
                        False, "InvalidArguments",
                    )
                # `path` goes through UNRESOLVED: `_signal_publish` resolves it
                # in the project itself now, which is what closed the hole on
                # the pipeline side (a bare `Path()` there read the engine
                # process's cwd). Resolving it a second time here would be the
                # same fact in two places, and the two-copies defect is how the
                # pipeline half came to be missing in the first place.
                out = self.registry.invoke(
                    "signal_publish", slug=slug, value_key=key,
                    dataset_path=path, project_id=pid,
                )
                return (
                    "PUBLISHED: " + json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS]
                    + "\nThe version and its state are the signal's own; do not restate them "
                    "as a fresher measurement than they are.",
                    True, None,
                )

            if tool == "read_document":
                from app.engines import extract as _extract

                path = str(action.get("path") or "")
                if not path:
                    return "read_document needs 'path'.", False, "InvalidArguments"
                out = _extract.read_document(
                    str(wt.resolve_in_project(pid, path)), project_id=pid
                )
                if not out.get("ok"):
                    return (
                        f"COULD NOT READ: {out.get('error') or 'no reason reported'}",
                        False, "ExecutionFailed",
                    )
                # The summary carries per-page method and confidence. A figure
                # read by OCR at 0.55 is weaker evidence than one lifted off a
                # text layer, and that distinction only survives if it is put in
                # front of the model rather than left in the return value.
                body = [
                    "HOW THIS WAS READ (carry this into anything you conclude):",
                    str(out.get("summary") or ""),
                    "",
                    json.dumps(
                        {k: v for k, v in out.items() if k != "summary"},
                        indent=2, default=str,
                    ),
                ]
                if not out.get("datasetPath"):
                    body.append(
                        "\nNo unambiguous table was found, so no dataset was written. That is "
                        "a real answer for a document that is all prose — not a failure."
                    )
                return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

            return f"Unknown tool {tool!r}.", False, "InvalidArguments"

        except CapabilityError as e:
            return f"{type(e).__name__}: {e.message}\nremediation: {e.remediation}", False, e.error_class.value
        except Exception as e:
            return f"{type(e).__name__}: {e}", False, "ExecutionFailed"
