# BUILD_MOONSHOT.md — moonshot as an on-demand discovery engine

Written by BUILDER-C2, 2026-09-20. Assignment: ROADMAP.md *"MOONSHOT AS AN
ON-DEMAND DISCOVERY ENGINE"*. Two engines (`baseline_mapper`,
`novelty_checker`) and a lifecycle — **not nine engines**, because the census
in that section found seven already exist.

**Code under test: the working tree** (nothing committed while this was
written; the commit is named at the end). Standing Order 4: every number below
names the file and the command that produced it.

The framing that governs the whole build, and the sentence I kept returning to
when a design decision was close:

> **"Moonshot should not promise invention. It should promise disciplined
> search."**

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(This section was written to the file and read back before `baselines.py` or
`novelty.py` existed. It is first in the file because it was first in time.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the sentence contains no benchmark noun. The user is **anyone who has
a measurable goal and a set of known approaches none of which is good enough**,
and the bug they file is:

> *"It told me my approach was better. It compared it against one thing, on the
> cases I showed it, once. When I ran it on next week's cases it was worse."*

That is three distinct defects and every one of them is a harness defect, not a
model defect:

- **one baseline** — nothing forced it to map the alternatives, so "better than
  what I happened to try first" was reported as "better";
- **on the cases I showed it** — nothing held instances back, so the margin was
  fitted to the cases visible during the search;
- **once** — nothing measured run-to-run wobble, so a difference smaller than
  the harness's own noise was reported as an improvement.

The second user, also benchmark-free: someone who asks *"is this idea new?"*
and is told *"no close match found"* by a system that read nothing. The reply
is technically true and materially a lie, and it is the single most dangerous
sentence this engine could produce, because a novelty claim is the one output
here that a reader cannot check.

### 2. What does this still REFUSE?

This build is almost entirely refusals; the generative half already existed.
What it refuses, each with the test that shows the case:

| refusal | test |
|---|---|
| a moonshot when mapped approaches remain UNEVALUATED | `test_an_unevaluated_approach_is_a_road_not_taken` |
| a moonshot on fewer than `MIN_DEAD_ENDS` closed approaches | `test_two_dead_ends_do_not_open_the_engine` |
| promotion of an improvement smaller than the MEASURED noise floor | `test_a_sub_noise_improvement_is_not_an_improvement` |
| promotion when the noise floor was never measured (repeats < 2) | `test_an_unmeasured_noise_floor_refuses_promotion` |
| promotion on visible instances only | `test_a_candidate_that_only_wins_on_what_it_saw_is_refused` |
| a novelty VERDICT with no corpus | `test_a_novelty_verdict_with_no_corpus_is_not_a_verdict` |
| the word "novel" when the corpus never declared domain coverage | `test_a_narrow_corpus_cannot_say_more_than_possibly` |
| a "new algorithm" claim when either gate failed | `test_the_claim_needs_both_gates` |

And one refusal I am deliberately NOT adding, named so it is not mistaken for
an oversight: **the promotion gate does not refuse a candidate for being
unoriginal.** `known` is a perfectly good verdict for a candidate that beats the
baselines; it only forbids the word *new*. Fusing "is it better" with "is it
new" would make a re-implementation of a known-good method unpromotable, which
is the opposite of useful.

### 3. Would this exist if the model were better?

**Yes — every line of it.** A perfect model still cannot know the run-to-run
spread of the harness it is running inside, cannot hold instances back from
itself, and cannot know what it did not read. Held-out splitting, repeat
measurement and corpus accounting are facts about the *experiment*, not
inferences about the *domain*, and a better model does not produce them. This
is harness.

The one part that is NOT harness is the hypothesis generator, and it already
existed and is already labelled `speculative: True` on every proposal.

---

*(Everything below this line was written after the code.)*

---

## WHAT WAS BUILT, AND WHAT WAS DELIBERATELY NOT

| file | role |
|---|---|
| `backend/app/engines/baselines.py` | `baseline_mapper` + evaluation + the promotion gate + the lifecycle |
| `backend/app/engines/novelty.py` | `novelty_checker` |
| `backend/tests/test_a_search_that_read_nothing_may_not_call_it_new.py` | 30 tests, parametrised over two domains wherever it can be |
| `backend/tests/discovery_demo.py` | the end-to-end demonstration that produced every number below |

**`moonshot.py` was not edited. Not one line.** That is the load-bearing fact
of this build and it is checkable with `git diff`. The census in ROADMAP.md
found seven of the nine asked-for engines already present; the two that were
absent are the two files above, and the "lifecycle" turned out to be
`baselines.search()` — forty lines that call things that already existed, in
an order.

---

## HOW ON-DEMAND SUPPLIES THE FAILURE RECORD WITHOUT BYPASSING IT

`moonshot.consider(project_id, *, state=None, ...)` already took an injectable
`Exhaustion`. That parameter existed so the gate could be tested without a
provider. It is also, exactly, the seam on-demand needed.

So the whole mechanism is:

    ev   = baselines.evaluate(goal, approaches, instances, repeats=3)
    shot = moonshot.consider(project_id, objective=goal.question,
                             state=ev.exhaustion(prior=moonshot.survey(pid)))

`ev.exhaustion()` returns EVIDENCE, never a verdict. `Exhaustion.engaged` is a
derived property on the existing dataclass, `untried` still vetoes first and
alone, and `MIN_DEAD_ENDS` is still the floor. **There is no second trigger,
because there is no second call site that skips the first one.**

Three things follow that a bolted-on trigger would not have given:

1. **The veto still fires, on demand.** A mapped approach that errored, blew
   its budget, or was never run arrives as `untried`, and the engine refuses
   and names it. Measured: `test_an_unevaluated_approach_is_a_road_not_taken`
   maps a sixth approach that raises, and `consider` returns
   `engaged=False`, `because="there are still conventional paths nobody has
   walked: a mapped approach not evaluated: never-ran (RuntimeError: no
   implementation)…"`.
2. **The project's real record is merged, not replaced.** `exhaustion(prior=)`
   concatenates the store's untried paths with the manufactured ones, and a
   store read that FAILED propagates as `unreadable` — which also vetoes.
   Manufacturing a failure record must not become a way of buying past the
   store's own veto.
3. **The floor became a specification, and it is not a separate rule.** The
   approach that wins everywhere closes nothing, so with no `target` stated you
   need four mapped approaches to reach three dead ends. And if one known
   method dominates on every instance, you get silence. **That is correct.
   Nothing needs inventing when something already works.**

### The failure record this actually manufactures

From `discovery_demo.py`, verbatim:

    - first-in-first-out: evaluated and beaten: on wide instances it lost to
      shortest-operation-first by 18, which is more than the 0 run-to-run
      noise measured on identical code
    - shortest-operation-first: evaluated and beaten: on narrow instances it
      lost to longest-operation-first by 7, …
    - longest-operation-first: … lost to shortest-operation-first by 12, …
    - least-work-remaining: … lost to shortest-operation-first by 12, …

    moonshot engaged=True :: 4 approaches have been closed with reasons and no
    conventional path remains untried

Four dead ends, each naming the approach, the regime, the rival, the margin and
the noise it cleared. Compare what `survey` reads out of the store — a status
string and whatever `reason` column somebody filled in. **The manufactured
record is the better one**, because nobody chose when to stop.

---

## WHAT `baseline_mapper` MAPS, AND FROM WHERE

An `Approach` is `(name, mechanism, run, source)`. The `source` is not
decoration — it is the entry's provenance in the corpus the novelty check later
reads, and an approach with no source renders `UNSOURCED` in the package.

**Where they come from, honestly, in priority order:**

1. **The caller.** A named approach with a runnable implementation. This is the
   only source that can be EVALUATED, and evaluation is the whole point — a
   baseline that cannot run cannot close.
2. **The project's own record**, via `exhaustion(prior=moonshot.survey(pid))`:
   hypotheses the project already refuted, findings its gate already blocked.
   These arrive as dead ends with reasons the run itself wrote.
3. **Nothing else, and this is the honest part.** There is no literature ingest
   here. `acquire`/`reproduce` can fetch a paper; nothing turns a paper into a
   runnable approach, and pretending otherwise would put an unevaluated name in
   the baseline table where an evaluated one belongs.

What the mapper then does with them: a deterministic held-out split
(`sha256(id)` — order-independent, because splitting on position hands the
search every small case and judges it on every large one), `repeats` runs per
cell, a per-run wall-clock budget, a required domain validity flag,
all-or-nothing aggregation per split, and `weaknesses()` →
`tuple[moonshot.DeadEnd, ...]`.

---

## WHAT `novelty_checker` COMPARES, AND WHAT IT CANNOT SEE

**Compares:** the candidate's mechanism STEPS against the mechanism steps of
every corpus entry. `compare(mechanism: Sequence[str], corpus: Corpus)` — the
signature is the enforcement: there is no name in scope to consult. Two rules:

- **Jaccard over normalised step tokens** → `SAME_AT 0.75` / `RELATED_AT 0.40`.
- **Subsumption** (`SUBSUMES_AT 0.9`): a candidate that does everything a known
  method does, plus more, is a VARIANT of it however little the overlap
  notices. This rule was added because of a measurement on this build's own
  demonstration — a candidate that is front-coding followed by pair
  substitution scored **0.39** against front-coding, one point under
  `RELATED_AT`, and would have been called `possibly_novel` for being longer
  than the method it contains. **The threshold was not moved to fix it.**
  Moving a constant to make one demonstration read better is how a general
  check acquires a fitted number; a different defect got a different rule.

**The verdicts**, weakest claim to strongest, and the strongest still says
`unproven`:

| verdict | means | `claimable` |
|---|---|---|
| `unchecked_no_corpus` | nothing was read. **Not a verdict.** | no |
| `known` | this is that method, whatever it is called | no |
| `variant` | a variation on it, not a departure | no |
| `possibly_novel` | nothing the run read resembles it, and the corpus does NOT claim to cover the field | yes |
| `novel_but_unproven` | the same, where the corpus was DECLARED to cover the field | yes |

**What it cannot see, stated in `Corpus.unread` and carried into every
package** — the demo prints it on both domains:

> *the published literature: no literature corpus is reachable from this
> machine, so absence of a match here is not absence of prior art*

Plus three ceilings in the module docstring: the comparison is LEXICAL
(`_tokens` carries the `ponytail:` note naming the upgrade path), it is
ORDER-INSENSITIVE, and it only knows what the caller handed it.
`corpus_note_for_project()` counts the project's corroborated claims and
reports them as UNREAD rather than parsing prose into mechanisms — a guessed
mechanism compared against a real one produces a confident verdict out of an
invention.

### A MEASURED FAILURE OF THIS CHECKER, REPORTED RATHER THAN HIDDEN

In the workshop demo, `portfolio-of-rules` — an algorithm portfolio, which is a
textbook technique — scored `possibly_novel` at **0.00 overlap**. Its steps
("run every mapped dispatch rule", "keep the best schedule found") share no
token with any single rule's description, and it subsumes none of them. **The
lexical ceiling, arriving on my own demonstration, in the dangerous
direction.** It did not promote, so nothing was claimed; had it promoted, this
build would have offered `may_claim_new=True` for a portfolio. That is the
strongest argument available for the upgrade path named in `_tokens`, and it is
the first thing the next builder should read.

---

## THE PROMOTION GATE, AND THE BAR

Five checks, ANDed, each reported whether it passed or failed — a gate that
prints only its complaints reads as a rubber stamp on the runs where it had
nothing to say.

    [ ] noise floor measured                    (repeats >= 2, else refuse)
    [ ] held-out instances exist                (split not degenerate)
    [ ] correctness tested on every instance    (the domain's own validity flag)
    [ ] a baseline to beat                      ("better" needs a referent)
    [ ] beats the best baseline on HELD-OUT by MORE than the noise floor

**The bar is the measured noise floor, not an imported one.** Labrynn's own
figure — *3 of 10 tasks flip on identical code; 7 of 24 cells flip at n=3;
band ±2.2* — is the REASON this rule exists and is deliberately **not a
constant in the file**. A number fitted on one harness, hardcoded into a
general evaluator, is exactly the benchmark-shaped default Gate 1 cannot see.
So the floor is re-measured per evaluation as the largest spread over repeats
of identical code, and **an evaluation that did not repeat has no floor and may
promote nothing.**

`may_claim_new` is the five-clause guardrail ANDed: promotion (which carries
held-out, correctness and the noise bar) AND `novelty.claimable`. Either half
off and the word *new* is off.

**One refusal deliberately absent, so it is not read as an oversight:** the gate
does NOT refuse a candidate for being unoriginal. `known` is a fine verdict for
something that beats the baselines; it only forbids the word. Fusing "is it
better" with "is it new" would make a re-implementation of a known-good method
unpromotable.

### Proof it refuses a sub-noise improvement

`test_a_sub_noise_improvement_is_not_an_improvement`, both domains. The
candidate is the best baseline minus a fixed 0.4, plus uniform jitter of ±4.0.
It genuinely improves the mean; its own wobble is ten times the improvement.

    promoted       False
    because        beats the best baseline on HELD-OUT by more than the noise
                   floor: held-out margin … does not clear the … noise floor —
                   a difference smaller than the wobble measured on identical
                   code has not been shown to be a difference
    may_claim_new  False

And a tie is not an improvement either: `portfolio-of-rules` posted a held-out
margin of **exactly 0.0** against a floor of 0.0 and was refused.

`test_an_unmeasured_noise_floor_refuses_promotion` is the other half — a
candidate scoring a perfect 0.0 on every instance, evaluated with `repeats=1`,
is refused with *"repeats=1 produced no spread to measure"*. **An unmeasured
floor is not zero.**

### Proof it refuses overfitting to visible cases

`test_a_candidate_that_only_wins_on_what_it_saw_is_refused` halves the
incumbent's score on every VISIBLE instance and matches it exactly on the rest.

    margin_visible   > 0        (it really did win on what it saw)
    margin_held_out == 0.0
    overfit_gap      > 0        and it is REPORTED, in the package, not hidden
    promoted         False

### Proof it refuses a novelty claim with no corpus

    >>> novelty.compare(("do a completely unheard-of thing",), novelty.Corpus())
    Novelty(verdict='unchecked_no_corpus', claimable=False)

    because: "nothing was read, so there is no novelty result — not a negative
    one. A 'no close match' from an empty corpus is the most misleading
    sentence this engine could produce, so it is refused"

And `test_a_narrow_corpus_cannot_say_more_than_possibly`: a corpus with entries
but no declared coverage tops out at `possibly_novel`; declaring coverage
reaches `novel_but_unproven`, whose `because` says **"which is a DECLARATION,
not a proof, and is why this verdict still says unproven"**.

---

## THE EVIDENCE PACKAGE

`Discovery.package()` → `{"sha256": …, "discovery": {…}}`, the hash taken over
the canonical JSON. Contents:

- the goal, its sense, its target and its **time budget**;
- every mapped approach with its mechanism and its source (`UNSOURCED` when
  there is none);
- **the noise floor, first**, and `noiseFloorMeasured` beside it;
- the split: every visible id, every held-out id, the split RULE, and whether
  it is degenerate;
- every cell: all repeat scores, mean, spread, validity, over-budget, error,
  seconds;
- per-approach visible AND held-out scores;
- the dead ends with their measured reasons, and the untried list;
- the moonshot output — reframe and proposals, each carrying `speculative:
  true`;
- the corpus: size, entry names, sources, `declaresCoverage`, and `unread`;
- **every candidate assessed, winner or loser**, with all five checks, the bar,
  both margins, the overfit gap, the novelty verdict and `mayClaimNew`;
- `reproduce`: the split rule and the repeat count;
- `cannotSee`, hoisted to the top level.

Measured: workshop `sha256 c8ce354b…`, 31,966 bytes, 4 candidates recorded,
`promoted=[]`. Lexicon `sha256 e5cc91e2…`, 16,524 bytes, 1 candidate,
`promoted=['front-coding-then-pairs']`, `mayClaimNew=[]`. Re-packaging the same
discovery gives the same hash (asserted in `test_the_package_carries_what_lost`).

A package holding only the winner is indistinguishable from a package holding
the only thing that was tried, which is why the loser is a requirement.

---

## GATE 2 — TWO DOMAINS, AND THE SECOND IS NOT A SCHEDULING PROBLEM

| | domain one | domain two |
|---|---|---|
| nouns | job, machine, operation, route, makespan, dispatch rule | lexicon, entry, glyph, codebook, prefix, byte, encoder |
| shape | sequencing under resource contention | encoding — no sequence, no resource, no time |
| score | minutes (min) | bytes (min) |
| baselines | 5 dispatch rules | 4 encoders |

Not a renaming. There is no schedule in domain two; the only thing shared is
*several known ways of doing this, none good enough.* **24 of the 30 tests are
parametrised across both and pass on both (12 test functions x 2 domains, plus 4 domain-free)**, which is the structural proof the
GENERALIZATION GATE asks for: pass on one and fail on the other means it
learned a domain rather than an operation.

### DOMAIN ONE, THE ASK, RETURNED NOTHING — AND THAT IS THE RESULT

> *"Invent a better scheduler for this job-shop instance family under 30
> seconds runtime."*

Mapped 5 dispatch rules. Measured the floor (0.0 — the solvers are
deterministic, so this is a true zero and not an unmeasured one). Manufactured
4 dead ends. Searched 7 candidates on the visible split, carried all 4 tied
leaders forward, and:

    promoted = []        mayClaimNew = []

The strongest thing the mapped set can build — running all five rules and
keeping the best schedule per instance — **tied `most-work-remaining` exactly**
on both splits, which says something worth having: on this instance family MWR
is optimal among the five on every instance, and the other four rules
contribute nothing a portfolio could recover. The three composite rules that
looked best on the visible split were all WORSE on held-out (−1.14, −0.57,
−0.57). Every one of those is an overfit the visible split would have shipped.

**That is the engine working.** The ask was for invention; what it got was a
measured "no", with the reason, in 0.02 seconds of solver time.

### DOMAIN TWO PROMOTED SOMETHING, AND STILL REFUSED THE WORD

`front-coding-then-pairs` (front-code, then pair-substitute the surviving
suffixes) beat front-coding on held-out by **1.667 bytes against a 0.0 floor**,
with an overfit gap of **−0.83** — it did better on the cases it had not seen.
All five checks passed. `promoted=True`.

And `may_claim_new=False`, because novelty returned **`variant`** (closest
`glyph-pairing`, overlap 0.50). It is better; it is not new; the package says
both. **That pair of outcomes across the two domains is the demonstration: the
gate can say yes, so its refusals mean something, and saying yes to "better" is
not saying yes to "new".**

---

## WHAT DISCIPLINED SEARCH STILL CANNOT PROMISE

1. **That the idea was any good.** The generator half needs a provider, and
   nothing in this build makes a proposal more likely to be right. What it
   makes impossible is a proposal being *recorded* as right.
2. **That the candidate family contained the answer.** The search covers what
   the caller wrote down. Domain one's honest "no" is a statement about seven
   candidates, not about schedulers.
3. **Novelty, at all.** With no literature corpus the best available verdict is
   *"nothing in the material this run read resembles it."* The portfolio
   scoring 0.00 overlap against five rules it is built from is the measured
   proof that even that is generous.
4. **That held-out generalises past held-out.** A 12-instance family split 5/7
   is a weak guard. The gap is reported; it is not eliminated.
5. **That zero noise stays zero.** Deterministic solvers measure a 0.0 floor,
   so the bar becomes "any improvement at all". Put an LLM or a randomised
   restart in the loop and the floor rises to meet it — which is the point of
   measuring it rather than importing ±2.2, but it does mean the strictness of
   this gate is a property of what it is pointed at.

---

## COST, AND THE CODE EVERY NUMBER CAME FROM

- **Solver/CPU: 0.03 seconds total.** Workshop evaluation 0.02s, lexicon 0.01s.
  The whole demo including both searches and the packaging: **2.3 seconds wall
  clock.** The 30-second budget in the goal was never approached; it is
  enforced and tested (`test_a_run_over_its_budget_is_not_a_result`) rather
  than exercised.
- **Model calls: ZERO.** `discovery_demo.py` passes a stub provider. No
  proposal in this build was generated by a model, and the demo prints
  `proposals: 0 (no provider was called, by design)` rather than printing
  something a mock produced. This is the `.env`/mock trap answered by not
  depending on a provider at all.
- **The store: untouched.** Counted before and after running the tests and the
  demo: **89 runs / 1,444 run_nodes, unchanged.** (The brief's 87/1,304 is
  below what the shared DB already held when this build started; other builders
  are running. The invariant verified here is that MY code moved it by zero.)
- **Code under test:** working tree on `main` at `cfeb647`, with
  `baselines.py`, `novelty.py` and the two test files untracked.

### Test runs

    tests/test_no_benchmark_vocabulary_reaches_the_model.py   GATE 1   green
    tests/test_a_moonshot_reaches_the_queue.py                         green
    tests/test_a_search_that_read_nothing_may_not_call_it_new.py   30 passed

Full suite: one red outside this build —
`test_a_run_gets_a_plan_even_when_nobody_brought_one::test_a_caller_that_already_planned_is_left_alone`,
which reads `AgentLoop.run` source and fails against BUILDER-C1's in-flight
edit to `agent_loop.py`. Not mine, and named rather than filtered out.

---

## THE LOOP CALL SITE, VERBATIM, FOR WHOEVER OWNS `agent_loop.py`

`agent_loop.py` and `handoff.py` are BUILDER-C1's this round, so nothing was
wired. **Nothing needs to be, for the exhaustion path** — `_deadlock_note`
already calls `moonshot.consider` and `carry_forward`, and this build did not
change either. On-demand is a caller-driven entry point today
(`baselines.search`).

If and when a tool branch is wanted, this is the whole of it and it belongs
wherever the loop dispatches a tool:

    if tool == "search_design_space":
        from app.engines import baselines as _baselines

        found = _baselines.search(
            _baselines.Goal(args["goal"], sense=args.get("sense", "min"),
                            target=args.get("target"),
                            time_budget_s=args.get("time_budget_s")),
            approaches, instances,          # the caller's, not the model's
            repeats=int(args.get("repeats", 3)),
            project_id=self.project_id,
        )
        observation = found.package()

Two warnings for that wiring, both learned here:

1. **`approaches` and `instances` must not come from the model.** They are
   runnable code and a split the search must not choose. A model that supplies
   its own baselines supplies its own bar.
2. **The package is an OBSERVATION, not a finding.** The moonshot proposals
   inside it carry `speculative: true` on every row, and that flag must survive
   whatever renders it.
