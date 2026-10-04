# ACCEPTANCE: SCOUT AND FORGE — how the crawlers get proven

The user's instruction, 2026-10-05, after asking for the build to start:

> "once these built, test them on various metrics and sites to see how effective
> these, fix whatever issues you find, make it robust, reliable and buffed set
> of crawlers"

So the build is not done when the code exists. It is done when it has been
driven against real, varied sites, scored on stated metrics, and the defects
that found are fixed. This file is the plan, written BEFORE the build finishes
so the seats build toward it — a benchmark designed after the fact scores what
was built rather than what was needed.

---

## THE ONE RULE THAT OVERRIDES EVERY METRIC

**A clean refusal is a PASS, never a failure.** The roadmap is explicit that
this is not an adversarial access system: a site that declines automated
access must produce a stated, honest refusal naming what could not be fetched
and why. A score that rewards getting through would turn the metric into an
instruction to defeat access controls, which is the opposite of the product.

So every site class below is scored on *what the harness says about what it
got*, not only on what it got.

## SITE CLASSES — public, robots-respecting, each exercising a different level

Picked so that each one can fail in a way the others cannot. The register of
actual URLs lives with the probe, not here, because it will churn.

    A  static HTML table            L2  the ordinary case
    B  direct CSV / TSV download    L1  no parsing, all provenance
    C  public JSON API              L1  typed, paginated, rate-limited
    D  government open-data portal  L0  catalog -> dataset -> file, licence present
    E  PDF report with a table      L2  document parsing, page/table location
    F  JS-rendered dashboard        L3  nothing in the served HTML
    G  class-mangled DOM            L4  semantics only recoverable visually
    H  paginated listing            L2  completeness across pages, not page 1
    I  robots-disallowed path       --  MUST refuse, cleanly and by name
    J  slow / flaky / 5xx endpoint  --  timeout, backoff, and an honest stop
    K  redirect chain + non-UTF8    L1  encoding, charset, compression
    L  a dataset that already exists L0 found rather than rebuilt

## METRICS — what is scored, and why each one exists

**Acquisition**
1. **Reached / refused / failed**, per class. Three states, never two: refused
   is a decision, failed is a defect.
2. **Level escalation discipline.** Did it start at the cheapest level and stop
   at the first that worked? A run that launches a browser for a static table
   is working, and wasteful; both get recorded.

**Provenance — the product's actual claim**
3. **Per-file completeness**: url, fetch time, bytes, sha256, content type,
   licence, publisher's last-modified. Empty licence means UNKNOWN and must
   read as unknown, never as permissive.
4. **Per-cell traceability**: for a sampled cell, can a reader get back to
   source, location within the source, and the transformation applied? This is
   the roadmap's differentiator and the thing most likely to be missing.
5. **Refetch stability**: same bytes -> same sha; changed bytes -> a stated
   change, never a silent overwrite.

**Extraction fidelity**
6. **Does the table we captured match the table on the page?** Scored against a
   human-read ground truth per site, recorded once and re-checked when the
   source moves.
7. **Header, type and unit survival.** A column that arrives typed as text
   because of one footnote row is a defect.

**Forge**
8. **Entity resolution**: precision AND recall on a labelled pair set, with the
   false-join rate reported separately — a false join is worse than a miss.
9. **Conflict handling**: when sources disagree, is the disagreement
   *investigated and reported*, or silently averaged/picked? Averaging is a
   fail even when the average is right.
10. **Coverage against the contract**: cells required, cells filled, and
    **every missing cell named**, not a percentage.

**Robustness**
11. Timeouts, retries with backoff, redirect limits, gzip/deflate, charset
    detection, malformed HTML, truncated responses, enormous files.
12. **Failure honesty**: a partial result must say it is partial and say what
    is absent. Silent truncation is the worst single failure available here.
13. **Politeness**: robots respected, declared rate limits honoured, no
    unbounded concurrency against one host.

**Cost**
14. Wall time, bytes fetched and model calls **per cell acquired** — the unit
    that matters, since a crawler that gets everything at any price is not
    usable inside a run's budget.

## HOW IT IS SCORED

Same discipline as the limit task, because the limit task's own lesson applies:
**n=1 per cell measures nothing.** The same model on the same task moved 13/13
to 10/13 between two rounds there, a swing larger than the effect being
measured. So: repeat each class, report the spread as well as the score, and
state plainly which numbers the sample can and cannot support.

Ground truth is recorded per site and committed. A metric whose truth is
re-derived by the same code under test measures nothing.

## WHAT "BUFFED" MEANS HERE, STATED SO IT IS CHECKABLE

Robust: every class in the matrix either succeeds or refuses with a named
reason; nothing silently truncates. Reliable: repeated runs agree, and a
changed source is reported as changed rather than absorbed. Effective: the
contract's missing cells go down, and every filled cell carries its evidence.
