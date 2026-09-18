"""How big is the derivation gap, measured over every run this machine still holds.

THE CLASS UNDER TEST, in the council's words: *a variable the question needs is
absent as a COLUMN and present as a COMPUTATION, and the run treats
absent-as-a-column as absent-from-the-world.*

Four failures were asserted to share that shape. Four is an anecdote. This
counts the shape over the whole corpus, so the council can find out whether it
is the dominant failure mode or a coincidence that four memorable runs shared.

---

THE CRITERION IS FIXED BEFORE THE COUNT, and it is derived ONLY from the two
cases quoted in COUNCIL.md -- never tuned against the corpus it is applied to.
That ordering is the whole methodology: a pattern adjusted until it finds a lot
of something will always find a lot of something.

The two training examples, verbatim:

  BLADE fertility: "it does not include any hormonal measurements (e.g.,
                    estradiol, progesterone) that would allow us to construct a
                    fertility phase indicator"
  DABstep 2557   : "the dataset does not contain a fee identifier column"

Both are: A DENIAL OF POSSESSION, applied to A DATA NOUN. That is the whole
pattern, and `_DENIAL` x `_DATA_NOUN` below is a literal transcription of it.

A run counts as a MISSING-VARIABLE ABSTENTION when BOTH hold:

  A1. IT DECLINED TO ANSWER -- `stoppedReason` is `unanswerable`, or the answer
      text is one the product itself classifies as a non-answer. The verdict
      comes from `app.run_health`, not from a second opinion here.
  A2. THE STATED REASON NAMES AN ABSENT DATA OBJECT -- a denial of possession
      within a short window of a data noun.

A2 WITHOUT A1 IS NOT COUNTED. A run that remarks on a missing column and then
answers anyway has not failed, and counting it would inflate the class with its
own successes.

THEN THE THREE OUTCOMES, which need different fixes and would hide each other
if pooled:

  (a) DERIVABLE     -- it abstained, and the named variable IS computable from
                       columns that were present. This is the class.
  (b) NOT DERIVABLE -- it abstained, and the variable genuinely was not there.
                       This is CORRECT behaviour and must not be counted as a
                       defect; establishing that a question cannot be answered
                       is a finding.
  (c) MIS-DERIVED   -- it did NOT abstain. It computed something and got a
                       different quantity (DABstep 2316: 196.98 against a gold
                       of 0.06). The derivation was attempted and was wrong,
                       which is a different failure from not attempting it.

(a) VERSUS (b) CANNOT BE DECIDED BY A REGEX and this file does not pretend to.
It prints every A1+A2 hit with the surrounding sentence and the dataset's real
columns, for a human to adjudicate; the adjudications are recorded in
`ADJUDICATED` so the split is reproducible and arguable rather than asserted.

    python scripts/benchmarks/derivation_gap.py           # the count
    python scripts/benchmarks/derivation_gap.py --hits    # every hit, to read
    python scripts/benchmarks/derivation_gap.py --check   # the self-check
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Iterator, Optional

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

STORE = BACKEND / ".labrynn" / "labrynn.db"

#: A denial of possession. Transcribed from the two training examples and their
#: nearest spellings -- not widened afterwards to catch more.
_DENIAL = (
    r"(?:do(?:es)?\s+not\s+(?:contain|include|have|provide|record|capture)"
    r"|did\s+not\s+(?:contain|include|have)"
    r"|there\s+(?:is|are)\s+no|we\s+do\s+not\s+have|is\s+not\s+(?:present|available|included)"
    r"|are\s+not\s+(?:present|available|included)"
    r"|lacks?|missing|absent|no\s+such|without\s+any|has\s+no|carries\s+no)"
)

#: The thing whose absence is being asserted. A DATA object -- this is what
#: separates "the data does not contain a fee column" from "the effect does not
#: contain a reversal", which is a claim about the world and not about a schema.
_DATA_NOUN = (
    r"(?:column|field|variable|feature|measurement|indicator|identifier|"
    r"attribute|metric|timestamp|dataset|data|values?)"
)

#: Within this many characters of each other. Wide enough for the fertility
#: sentence ("does not include any hormonal measurements"), narrow enough that
#: a denial in one clause and a data noun two sentences later is not a hit.
_WINDOW = 60

_PATTERN = re.compile(
    rf"{_DENIAL}[^.;\n]{{0,{_WINDOW}}}?{_DATA_NOUN}"
    rf"|{_DATA_NOUN}[^.;\n]{{0,{_WINDOW}}}?{_DENIAL}",
    re.IGNORECASE,
)

#: A second shape from the SAME training pair: fertility did not only say the
#: measurements were absent, it said it could not BUILD the thing. "cannot
#: construct a fertility phase indicator" is the derivation gap stating itself
#: out loud, so it counts on its own.
#:
#: IT MUST NAME WHAT IT COULD NOT BUILD. The first version stopped at the verb,
#: so `"I could not determine this."` -- a bare give-up naming nothing -- scored
#: as a derivation failure. That is not a weaker version of the criterion, it is
#: a different one: A2 says "NAMES AN ABSENT DATA OBJECT", and a sentence with
#: no object names nothing. The prose was right and the regex did not implement
#: it. Corrected, not relaxed: the object is now required.
_CANNOT_BUILD = re.compile(
    r"(?:cannot|can\s?not|could\s+not|unable\s+to|no\s+way\s+to)\s+"
    r"(?:construct|compute|derive|calculate|build|create|infer)\s+"
    r"(?:a|an|the|any)?\s*[\w'-]+",
    re.IGNORECASE,
)

#: PHRASES THAT LOOK LIKE THE PATTERN AND ARE NOT IT. Each one is a measured
#: false positive from the first count, and each is excluded for a reason that
#: was already in the criterion rather than discovered after the fact:
#:
#:  * `missing_feature` is a VALUE -- a churn cancellation reason in somebody's
#:    data -- not a claim that a feature is missing. The word "missing" next to
#:    the word "feature" is not an assertion about a schema.
#:  * `... Data Missingness ...` is a claim about NULLS IN A COLUMN THAT EXISTS
#:    (measured: "72.54% missing"). A sparse column is present. A2 is about a
#:    variable being absent, which is the opposite fact.
_NOT_THIS_CLASS = re.compile(
    r"missing[_\s]?(?:feature|reason|value)s?\b"   # a value named "missing_*"
    r"|missingness"                                 # nulls in a column that exists
    r"|\d+(?:\.\d+)?\s*%\s*missing"                 # ditto, stated as a rate
    r"|missing\s+(?:data\s+)?(?:rate|share|fraction|percentage)",
    re.IGNORECASE,
)


#: THE ADJUDICATIONS, recorded so the split is reproducible and arguable
#: rather than asserted. (a)/(b) cannot be decided by a pattern -- it needs
#: someone to ask "was the named thing computable from what was there".
#: Every run that met A1+A2, plus every run that took the explicit
#: `unanswerable` door, is listed. Nothing is omitted because it was awkward.
ADJUDICATED: dict[str, tuple[str, str]] = {
    # --- took the explicit abstention door ---
    "proj-e28c27dd": ("b", "DABstep 70, whose GOLD ANSWER IS 'Not Applicable'. "
                           "No high-fraud-rate fine exists in the manual. A correct "
                           "abstention and a correct answer."),
    "proj-22233104": ("b", "DABstep 70 again, same correct abstention."),
    "proj-37eeb095": ("b", "The objective was the word 'Hey'. Declining is right."),
    "proj-d51d029a": ("a*", "'relative fee' -- see below. Same question as the two "
                            "A1+A2 hits, reached through the abstention door."),
    # --- met A1 and A2 ---
    "proj-d59bd52a": ("a*", "'There is no field ... corresponding to a relative fee'. "
                            "The run itself names `rate` in the same sentence, and "
                            "`rate` IS the relative fee -- DABstep's manual defines "
                            "fee = fixed_amount + rate * value / 10000. Nothing had to "
                            "be DERIVED; the variable was present under another name."),
    "proj-fbbf3295": ("a*", "Identical question, identical failure."),
}

#: THE CONTROL CASE, and it is the strongest evidence in this file because it
#: is the SAME TASK the Round-3 thesis was built on.
#:
#: BLADE `fertility`, run twice from an identical objective string on identical
#: columns:
#:
#:   2026-09-14  DERIVED IT. Wrote `workspace/blade-fertility/data/
#:               fertility_derived.csv` carrying a `days_since_last_period`
#:               column that is not in the input, then fitted OLS with
#:               Newey-West errors (lag 4, n=196, coef 0.0038, p=0.89) and
#:               reported the null result honestly.
#:   2026-09-18  ABSTAINED. "does not include any hormonal measurements ... we
#:               cannot create the binary fertility indicator".
#:
#: Same system, same data, same question, four days apart. THE CAPABILITY IS
#: NOT MISSING -- it was exercised on this exact task and the derived file is
#: still on disk. So the 09-18 failure is not evidence that Labrynn cannot
#: derive a variable. It is evidence that it does not RELIABLY reach for a
#: capability it has, which is Round 1's finding again and has a different fix.
#:
#: A derivation engine built to fix this task would be built to supply a
#: capability the system demonstrably already has.
_CONTROL = "blade-fertility: derived on 2026-09-14, abstained on 2026-09-18"

#: WHY `a*` AND NOT `a`. The council's class is "absent as a COLUMN, present as
#: a COMPUTATION". These three are "present as a column UNDER ANOTHER NAME" --
#: a vocabulary failure, not a derivation failure. They are the nearest thing
#: the corpus contains and they are still not the thing. Marked apart rather
#: than folded in, because a derivation engine would not have fixed them and
#: counting them as (a) would have said it did.
_A_STAR_NOTE = ("a* = the variable existed under a different NAME. Neighbouring "
                "class, different fix: synonym resolution, not derivation.")


def _health(answer: str, stopped: str) -> dict[str, Any]:
    """The product's own verdict on whether this run answered. Never a copy."""
    from app.run_health import assess

    return assess(answer, stopped)


def declined(answer: str, stopped: str) -> bool:
    """A1. Did this run decline to answer.

    `unanswerable` is an explicit abstention door. Everything else defers to
    `run_health`, which is the one definition of "did this run work" -- a second
    one here is the defect the whole council spent Round 1 cataloguing.
    """
    if str(stopped or "").strip().lower().startswith("unanswerable"):
        return True
    return not _health(answer, stopped)["run_health"]


def names_an_absent_data_object(text: str) -> str:
    """A2. Returns the matched phrase, or "" -- the evidence, not just a bool."""
    body = text or ""
    for pattern in (_PATTERN, _CANNOT_BUILD):
        for hit in pattern.finditer(body):
            # THE EXCLUSION IS TESTED ON THE SURROUNDING TEXT, not on the
            # matched phrase alone. Measured: the match for the NPS run was the
            # two words "Data Missing", clipped out of "Data Missingness ...
            # 72.54% missing" -- so the disqualifying evidence sat just outside
            # the span. A filter that can only see what the pattern captured is
            # blind to exactly the context that decides the case.
            window = body[max(0, hit.start() - 80):hit.end() + 80]
            if _NOT_THIS_CLASS.search(window):
                continue
            return hit.group(0).strip()
    return ""


def _sentence_around(text: str, phrase: str, width: int = 260) -> str:
    """The claim in its own words, so a reader can overrule this file."""
    idx = (text or "").lower().find((phrase or "").lower())
    if idx < 0:
        return (text or "")[:width]
    start = max(0, idx - width // 2)
    return " ".join((text or "")[start:start + width].split())


def stored_runs() -> Iterator[dict[str, Any]]:
    """Every run the store still holds: objective, answer, stop reason.

    THE STORE IS THE CORPUS, not the artifacts. The `*_run.json` files are
    per-session scratch and gitignored -- I deleted the working set myself while
    clearing for a baseline, which is exactly why a measurement should not rest
    on files nothing protects. The store kept 267 runs and 2,813 steps.
    """
    if not STORE.exists():
        return
    con = sqlite3.connect(f"file:{STORE}?mode=ro", uri=True)
    for project, status, objective, state in con.execute(
            "select project_id, status, objective, state from runs"):
        try:
            blob = json.loads(state) if state else {}
        except Exception:
            blob = {}
        yield {
            "source": "store", "project": project, "status": status,
            "objective": str(objective or ""),
            "answer": str(blob.get("answer") or ""),
            "stopped": str(blob.get("stoppedReason") or ""),
            "steps": blob.get("steps") or [],
            "gate": blob.get("gate") or {},
        }


def artifact_runs() -> Iterator[dict[str, Any]]:
    """Whatever benchmark artifacts happen to survive, from either checkout."""
    roots = [HERE, BACKEND / "scripts" / "blade",
             BACKEND.parents[1] / "Labryn-baseline" / "backend" / "scripts" / "benchmarks",
             BACKEND.parents[1] / "Labryn-baseline" / "backend" / "scripts" / "blade"]
    seen: set[str] = set()
    for root in roots:
        for path in sorted(root.glob("*_run.json")) if root.exists() else []:
            if path.name in seen:
                continue
            seen.add(path.name)
            try:
                run = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            yield {
                "source": f"artifact:{path.name}", "project": path.stem,
                "status": str(run.get("status") or ""),
                "objective": str(run.get("question") or ""),
                "answer": str(run.get("answer") or ""),
                "stopped": str(run.get("stopped") or ""),
                "steps": run.get("steps") or [],
                "gate": run.get("gate") or {},
                "expected": str(run.get("expected") or ""),
            }


def hits() -> list[dict[str, Any]]:
    """Every run meeting A1 AND A2, with the phrase that matched."""
    out = []
    for run in list(stored_runs()) + list(artifact_runs()):
        text = run["answer"] or ""
        if not declined(text, run["stopped"]):
            continue
        phrase = names_an_absent_data_object(text)
        if not phrase:
            continue
        out.append(dict(run, phrase=phrase, sentence=_sentence_around(text, phrase)))
    return out


def counts() -> dict[str, Any]:
    """The denominators, so the class can be read as a fraction and not a number."""
    runs = list(stored_runs()) + list(artifact_runs())
    failed = [r for r in runs if declined(r["answer"], r["stopped"])]
    # A run that produced no answer text at all cannot state a reason, so it can
    # never meet A2. Counted separately rather than silently sitting in the
    # denominator making the class look small.
    silent = [r for r in failed if not (r["answer"] or "").strip()]
    return {
        "runs": len(runs),
        "failed": len(failed),
        "failedWithText": len(failed) - len(silent),
        "silent": len(silent),
        "missingVariableAbstentions": len(hits()),
    }


def mis_derived() -> list[dict[str, Any]]:
    """(c): it ATTEMPTED the computation and produced a different quantity.

    CRITERION, fixed before counting and mechanical: a run that (1) has a gold
    answer to be judged against, (2) is HEALTHY -- it finished and made a claim
    -- (3) is graded INCORRECT, and (4) whose answer contains a figure. Four
    conditions because each removes a different way of not being this class: no
    gold means unjudgeable, unhealthy means it never made the claim, correct
    means it worked, and no figure means it never computed anything.

    Read from `qa_log.jsonl` because that is where a gold-graded verdict lives.
    """
    log = HERE / "qa_log.jsonl"
    if not log.exists():
        return []
    out = []
    for line in log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("correct") is not False or not row.get("runHealth"):
            continue
        if row.get("starved") or row.get("appDirty") or not row.get("load"):
            continue
        if not re.search(r"\d", str(row.get("answer") or "")):
            continue
        out.append(row)
    return out


def split() -> str:
    """The (a)/(b)/(c) table. Different fixes, so never pooled."""
    buckets: dict[str, list[str]] = {"a": [], "a*": [], "b": [], "c": []}
    seen = {h["project"] for h in hits()}
    for run in list(stored_runs()) + list(artifact_runs()):
        if run["project"] in ADJUDICATED or (
                run["stopped"].startswith("unanswerable") or run["project"] in seen):
            verdict, why = ADJUDICATED.get(
                run["project"], ("?", "NOT YET ADJUDICATED -- read it and decide"))
            buckets.setdefault(verdict, []).append(f"{run['project']}: {why}")
    for row in mis_derived():
        buckets["c"].append(
            f"{row['benchmark']}-{row['task']} r{row['run']}: answered "
            f"{str(row.get('answer'))[:40]!r} against gold "
            f"{str(row.get('expected'))[:40]!r}")

    lines = ["THE THREE OUTCOMES, which need three different fixes:", ""]
    labels = {
        "a": "(a) ABSTAINED and the variable WAS derivable -- THE CLASS",
        "a*": "(a*) ABSTAINED and the variable was present UNDER ANOTHER NAME",
        "b": "(b) ABSTAINED and it genuinely was not there -- CORRECT behaviour",
        "c": "(c) ATTEMPTED a derivation and produced the WRONG quantity",
    }
    for key in ("a", "a*", "b", "c"):
        rows = sorted(set(buckets.get(key, [])))
        lines.append(f"{labels[key]}: {len(rows)}")
        lines += [f"    - {r}" for r in rows] or ["    (none)"]
        lines.append("")
    lines.append(_A_STAR_NOTE)
    lines += ["", "CONTROL: " + _CONTROL]
    unknown = sorted(set(buckets.get("?", [])))
    if unknown:
        lines += ["", f"UNADJUDICATED ({len(unknown)}):"] + [f"    - {u}" for u in unknown]
    return "\n".join(lines)


def demo() -> None:
    """The check. Every case is a sentence a real run produced, or its inverse."""
    # THE TWO TRAINING EXAMPLES MUST MATCH, or the criterion does not describe
    # the thing it was written from.
    assert names_an_absent_data_object(
        "The dataset does not contain a fee identifier column.")
    assert names_an_absent_data_object(
        "it does not include any hormonal measurements (e.g., estradiol) that "
        "would allow us to construct a fertility phase indicator")

    # AND THE SECOND SHAPE ON ITS OWN.
    assert names_an_absent_data_object("we cannot construct a fertility phase indicator")

    # A CLAIM ABOUT THE WORLD IS NOT A CLAIM ABOUT A SCHEMA. This is the line
    # the whole measurement rests on: if these matched, the count would be
    # every negative finding Labrynn has ever reported.
    assert not names_an_absent_data_object(
        "There is no significant association between tenure and churn.")
    assert not names_an_absent_data_object(
        "The effect does not include a reversal at any point in the series.")
    assert not names_an_absent_data_object("no evidence of a difference was found")

    # THE THREE MEASURED FALSE POSITIVES. Each scored as a derivation failure
    # in the first count and none of them is one; they are why the raw number
    # was 5 and the adjudicated number is 2.
    assert not names_an_absent_data_object(
        "**missing_feature**: 110 churned customers, total MRR of 12223.62"), \
        "a value named missing_feature is not a missing feature"
    assert not names_an_absent_data_object(
        "Severe NPS Data Missingness Obscures Feedback ... 72.54% missing"), \
        "nulls in a column that exists are not an absent variable"
    assert not names_an_absent_data_object("I could not determine this."), \
        "a give-up naming nothing names no absent data object"

    # ...while the real one, which names what it could not build, still counts.
    assert names_an_absent_data_object("we could not construct a cycle_day variable")

    # A1 IS THE PRODUCT'S VERDICT, not a local one, and A2 without A1 is not a
    # failure: a run that notes a missing column and answers anyway succeeded.
    assert declined("Not Applicable", "unanswerable")
    assert not declined("The answer is 13.", "finished")

    print("derivation_gap: ok")


def _report(show_hits: bool) -> str:
    c = counts()
    lines = [
        f"corpus: {c['runs']} runs ({c['failed']} declined to answer; "
        f"{c['silent']} of those produced no text at all and so can state no reason)",
        "",
        f"MISSING-VARIABLE ABSTENTIONS (A1 and A2): {c['missingVariableAbstentions']}",
        f"  as a share of runs that declined WITH a stated reason: "
        f"{c['missingVariableAbstentions']}/{c['failedWithText']}"
        + (f" = {c['missingVariableAbstentions'] / c['failedWithText']:.0%}"
           if c["failedWithText"] else ""),
        f"  as a share of all runs: {c['missingVariableAbstentions']}/{c['runs']}"
        + (f" = {c['missingVariableAbstentions'] / c['runs']:.0%}" if c["runs"] else ""),
    ]
    if show_hits:
        lines += ["", "EVERY HIT, for adjudication -- (a) derivable or (b) genuinely absent:"]
        for h in hits():
            lines += ["", f"  [{h['source']}] {h['project']}",
                      f"    Q: {h['objective'][:150]}",
                      f"    matched: {h['phrase']!r}",
                      f"    said: {h['sentence']}"]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    if "--check" in sys.argv:
        demo()
    else:
        print(_report("--hits" in sys.argv))
        print()
        print(split())
