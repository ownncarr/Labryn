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
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger, Evidence, EvidenceKind
from app.engines.capabilities import (
    CapabilityError,
    CapabilityRegistry,
    register_builtins,
)
from app.engines.llm import LEDGER, Budget, LabrynnLLM, PromptPlan
from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.agent_loop")

# A step is one model decision plus its execution. The cap is a runaway guard;
# the loop normally ends because the model called finish().
MAX_STEPS = 24
MAX_OBSERVATION_CHARS = 6_000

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
                "design_pipeline", "publish_signal",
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
            "description": "The question a pipeline answers, for set_objective.",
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
        "url": {"type": "string", "description": "For fetch_source / open_page / fetch_api."},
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
    "  list_files(pattern) read_file(path) write_file(path, content) "
    "edit_file(path, old_string, new_string)",
    "  run_python(code)              — sandboxed, real RAM/time limits, real tracebacks",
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
    "one. Temporal precedence is still not causation",
    "  fetch_source(url)             — download a file you know the exact URL of, verify "
    "it parses into rows, attach it with its citation",
    "  open_page(url)                — see what data is on a page you know the publisher "
    "of; downloads nothing except the page's own HTML table",
    "  fetch_api(url)                — GET one https URL the USER gave you and store the "
    "response with its provenance (url, fetch time, sha256, the licence the platform "
    "declared). It stores bytes; it does not parse them, so profile the file before citing "
    "anything. A URL you remembered rather than were given is a guess: ask for it. An "
    "authenticated endpoint belongs in a pipeline SOURCE NODE, where the key is a "
    "${NAME} reference the run resolves — you never see a key",
    "  publish_signal(slug, value_key, path)  — publish a figure from a file you produced "
    "as the next VERSION of a signal the user already declared. Never invent a slug: if "
    "the workspace has none, say so and let the user declare one",
    "  design_pipeline(action, ...)  — build a pipeline WITH the user, one node at a "
    "time: action=add_node(kind, title, capability, first, needs, credentials) | connect | "
    "relate | record_verdict | remove_node | set_objective | promote | show | credentials. "
    "Every call returns the pipeline read back, so say what it now IS. A node kind is a "
    "CONTRACT: source brings data in, shape reshapes, measure measures, relate adjudicates "
    "a stated relationship, model trains, signal publishes. A relationship the user states "
    "is UNTESTED and must not be used as a predictor until test_precedence has said whether "
    "it LEADS the target or merely TRACKS it — those are different answers and only one "
    "supports a forecast. A node references a credential by NAME; never put a key in a node",
    "  search_files(regex, glob)     — regex-search file CONTENTS across the workspace, "
    "returning path + line number per hit. Use this to FIND the file that has the column "
    "or value you need; do not read_file your way through a directory to look for it",
    "  read_document(path)           — read a PDF/scan/DOCX/XLSX already in the workspace; "
    "reports per-page method (text layer vs OCR) and confidence",
    "  screen_leakage(path, target)  — quarantine target proxies",
    "  transform_data(path, ops, output_path)  — join/pivot/resample/aggregate/dedupe/"
    "impute/encode/scale/outliers/filter/select/drop/rename/astype/sort",
    "  train_model(path, target)     — cross-validated tournament vs a dummy baseline; "
    "persists the winner so it can score new data",
    "  finish(answer)",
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
    "provider_unreachable": "The configured provider could not be reached (circuit breaker "
                            "open after repeated transport failures). Wait and retry.",
    "schema_failure": "The model returned output that did not satisfy the action schema on "
                      "every strategy. Try a different model.",
    "model_unavailable": "The model layer stopped answering partway through the run. The "
                         "steps already executed are real; the run is incomplete.",
}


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
        """
        return "complete" if self.stopped_reason == "finished" else "failed"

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
        }


class AgentLoop:
    """Model-driven investigation over real tools."""

    def __init__(
        self,
        project_id: str,
        *,
        max_steps: int = MAX_STEPS,
        max_tokens: int = 200_000,
        registry: Optional[CapabilityRegistry] = None,
        on_step: Optional[Callable[[Step], None]] = None,
        plan: Optional[Any] = None,
        run_id: Optional[str] = None,
        save_pipeline: bool = True,
        dataset_path: Optional[str] = None,
    ) -> None:
        self.project_id = project_id
        self.max_steps = max_steps
        self.registry = registry or register_builtins(CapabilityRegistry())
        self.on_step = on_step
        self.save_pipeline = save_pipeline
        # The budget scope is PER RUN, not per project. The ledger accumulates
        # per scope for the life of the process, so "agent_loop/<project_id>"
        # turned max_calls into a lifetime cap: the second run on a project was
        # refused before step 0 and reported "no language model is configured".
        # `<project_id>/<run_id>` is the convention budget.py documents; a
        # generated id keeps callers that do not have one honest anyway.
        self.run_id = run_id or f"loop-{uuid.uuid4().hex[:10]}"
        self.scope = f"{project_id}/{self.run_id}"
        self.budget = Budget(max_total_tokens=max_tokens, max_calls=max_steps + 4, scope=self.scope)
        self.llm = LabrynnLLM(scope=self.scope, temperature=0.0)
        self._last_reason: Optional[str] = None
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
        result = LoopResult(stopped_reason="max_steps")
        history: list[str] = []
        self.dataset_path = dataset_path or self.dataset_path

        for i in range(self.max_steps):
            action = self._next_action(objective, dataset_path, history)
            if action is None:
                # Name the ACTUAL cause. "no_model" used to cover a budget
                # refusal, an open circuit breaker and a schema failure as well
                # as a genuinely absent provider — four facts needing four
                # different user actions, reported as one.
                result.stopped_reason = classify_stop(self._last_reason, first_step=(i == 0))
                result.stopped_detail = self._last_reason or "the LLM layer gave no reason"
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
                result.answer = answer
                result.stopped_reason = "finished"
                self._mark_plan_step("summarise", i)
                # The model's own words are checked against what was observed.
                gate = AntiHallucinationEngine.check(answer, self.ledger)
                result.gate = gate.to_dict()
                if not gate.safe:
                    # Do not silently accept it and do not silently discard it:
                    # the user sees the answer with its unsupported spans marked.
                    result.answer = gate.annotated()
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

        if result.completed and self.save_pipeline:
            self._promote_to_pipeline(result, objective)
        return result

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
    def _promote_to_pipeline(self, result: LoopResult, objective: str) -> None:
        """Turn a finished investigation into something re-runnable.

        This is the product promise: design it once, run it repeatedly. Doing it
        automatically rather than behind a tool call means it does not depend on
        the model remembering to ask — the user gets the pipeline because the
        investigation succeeded, which is the condition that actually matters.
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
        stable = list(SYSTEM_RULES)
        volatile = [f"OBJECTIVE: {objective}"]
        if dataset_path:
            volatile.append(f"DATASET: {dataset_path}")
        if self.plan_steps:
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
        if registered:
            volatile.append("\n".join(
                ["PRE-REGISTERED AND NOT YET TESTED:"]
                + [f"  • {r['hypothesis']}\n    falsified if: {r['falsifier']}" for r in registered]
            ))
        volatile.append("WORKSPACE:\n" + wt.workspace_tree(self.project_id))
        if history:
            # Most recent last: the tail is what the next decision depends on.
            volatile.append("HISTORY:\n" + "\n\n".join(history[-8:]))
        volatile.append("Emit the next single action as JSON.")

        res = self.llm.complete(
            PromptPlan(stable=stable, volatile=volatile),
            schema=ACTION_SCHEMA,
            budget=self.budget,
        )
        if not res.ok or not isinstance(res.data, dict):
            self._last_reason = res.reason
            logger.info("Agent loop halted: %s", res.reason)
            return None
        return res.data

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
                path = str(action.get("path") or "")
                out = self.registry.invoke("dataset_profile", file_path=str(wt.resolve_in_project(pid, path)))
                self.ledger.add_profile(out)
                return json.dumps(out, indent=2, default=str)[:MAX_OBSERVATION_CHARS], True, None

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
                path = str(action.get("path") or "")
                out = self.registry.invoke(
                    "model_train",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    target=str(action.get("target") or "") or None,
                    project_id=pid,
                    run_id=self.run_id,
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
                if not stratify_by:
                    from app.engines import data_engine as _de

                    try:
                        order = _de.order_column(df, exclude=wanted)
                    except Exception:  # pragma: no cover - pathological column
                        logger.warning("order detection failed", exc_info=True)
                        order = None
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
                    detected = _de.order_column(df, exclude=[feature, target, *controls])
                    order_by = detected["column"] if detected else None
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
                from app.engines.verification_engine import screen_leakage as _screen
                import pandas as _pd

                path = str(action.get("path") or "")
                target = str(action.get("target") or "")
                resolved = wt.resolve_in_project(pid, path)
                df = _pd.read_csv(resolved)
                profile = self.registry.invoke("dataset_profile", file_path=str(resolved))
                out = _screen(profile, frame=df, target=target or None)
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
