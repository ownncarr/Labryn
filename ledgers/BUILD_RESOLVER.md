# BUILD_RESOLVER.md — BUILDER-R1: the evidence resolver binds to the wrong row

**Input: FIELD.md PART IV task 2, the one unsound binding. Code under test:
`b19bea2`, plus the working tree where a measurement says so. Every number
below names the code that produced it.**

**Scope note, taken before anything was measured.** `git status --porcelain --
backend/app/` at dispatch shows six other files modified by other builders
(`agent_loop.py`, `capabilities.py`, `affordances.py`, `adjudicate.py`,
`multivariate.py`, `api/router.py`) plus two untracked API modules. My diff is
`backend/app/engines/antihallucination.py` alone — 174 insertions, 34
deletions — and one new test file. Nothing else was written. The baseline for
every comparison is `b19bea2`, taken either by `git show` into a temp file or
by `git worktree add --detach`. **No `git stash`, `git checkout --` or
`git restore` was run at any point.**

---

## 0. THE DEFECT, REPRODUCED BEFORE ANYTHING WAS WRITTEN

Agent A measured it and did not say WHY. The why matters, because it decides
what the fix has to be. Reproduced at `b19bea2` on a ledger written from
scratch, two observations, no benchmark:

```
tolerance for the token "0.11"          0.005
profile contains "0.11"                 False
all 0.1x numbers in the profile         [0.12]

step-0:profile_dataset   matches=True   hit (in the figure's units, as recorded) = (0.11, 11.0)
rank_signals             matches=True   hit                                      = (0.114847, 0.114847)

ref_of picks: step-0:profile_dataset
```

**The profile held the integer `11` — a column maximum.** `_number_candidates`
offers the percent/proportion swap to any token written with two or more
decimals, so `11 / 100` is a candidate reading of `0.11`, and it sits at
**distance zero**. The ranking that actually produced the figure holds
`0.11484708`, a plain reading at distance `0.00484`. Both satisfy the judge's
predicate. `ref_of` returned the first one in the ledger, and the profile is
item 0 of every run.

So the defect is not "the predicate is too loose" and not "the ledger is
missing something". **It is that the resolver had no order at all.** It had
rung 4 of the user's ladder — position — wearing rung 1's name.

And the failure mode this produces is the worst-behaved kind. A reader follows
`step-0:profile_dataset`, finds `0.12`, and cannot tell whether the figure is
wrong or the link is. An uncited figure gets checked. A miscited one gets
believed, because the reader sees a link and stops.

---

## 1. GATE 3 — THE THREE QUESTIONS

Written before the verdict-changing code. The ranking half was written first
and is provably verdict-neutral (§3, §5); the one branch that can change a
verdict — §4 — was written after these answers and because of them.

**1. Delete both benchmarks from the world. Would a real user have filed
this?**

Yes, and the sentence contains no benchmark noun:

> *"The report says our warranty return rate is 0.07 and links to the intake
> profile. I opened the intake profile. There is no 0.07 in it — the closest
> thing is a bay number that goes up to 7. Is the figure wrong or is the link
> wrong? I have to answer that before Thursday."*

The workflow is every answer a person has to defend to someone else — the same
workflow BUILDER-2 built the edge for. He shipped the link. This round is about
the link pointing at the right thing, which is the half that decides whether
the feature is worth having: **a wrong citation is worse than no citation,
because it survives being checked.**

**2. What does this still REFUSE?**

The ranking relaxes nothing and cannot: it is applied strictly to the items the
judge's own predicate already accepted, so the set of admissible evidence is
fixed before the order is chosen (§3). Measured: `differ_verdict 0` over 1,663
verdicts (§5).

One thing is refused that was not refused before, and only one: **a numeric
figure that the run's recorded figures carry only in aggregate, that no single
observation carries, is no longer GROUNDED.** It becomes UNVERIFIABLE with
`unresolved=True` — surfaced, certification denied, and **not blocking**, so
the 248-grounded-figures answer does not lose 248 figures over it. The case and
its bound are in §4, including the honest part: **it has zero violators on
today's ledger and I say why.**

And one thing I deliberately did NOT refuse, having measured what it would
cost — §6. The percent/proportion swap is now ranked LAST, not banned.

**3. Would this exist if the model were better?**

Yes, more so. Which of the harness's own recorded observations a figure came
out of is not a fact the model has access to — only the harness holds both the
figure and the ledger. And a better model writes *more* figures per answer, so
the rate at which citations land on the wrong row matters more, not less.

**Frequency before capability.** Not 2-3 memorable failures. `.labrynn/labrynn.db`,
read-only: **10,307 stored verdicts, of which 6,319 sit on the exact branch
this resolver runs** (§5b). The resolver runs on every numeric claim the
product certifies.

---

## 2. THE ACTION: `patch engine`. AN ORDER, NOT A SEARCH.

Three changes in one file, and the shape of them is forced by the property
BUILDER-2 built the edge on and I was told not to break.

`ref_of(matches)` takes **the judge's own predicate as a callable**, so "is
there evidence" and "which evidence" are answered by the same code. A resolver
that ranked by running its own search could find a better row than the judge's
and cite a claim the judge never made. So the ranking is not a search:

```python
def ref_of(self, matches, *, rank=None) -> Optional[str]:
    accepted = [e for e in self._items if matches(e)]   # the judge decides WHO
    if not accepted:
        return None
    if rank is not None:
        accepted.sort(key=rank)                          # the ranking decides ONLY the order
    return self.ref_for(accepted[0])
```

`rank` orders the accepted. It cannot admit and it cannot refuse. `sort` is
stable, so where the ranking cannot separate two observations the earlier
record still wins — which is the same-step/tool fallback, and is exactly the
behaviour of every caller that passes no `rank` at all. Every other judge in
the file is unchanged and passes none.

---

## 3. THE RANKING AS IMPLEMENTED

The user's ladder is four rungs. As implemented it is one sort key of three
elements, because rungs 1 and 2 are one comparison:

```python
key(evidence) = (reading, distance, -subject_words_shared)
```

| rung | the user's words | as implemented |
|---|---|---|
| 1 | exact numeric match | `reading == 0` and `distance == 0.0` |
| 2 | rounded numeric match | `reading == 0`, `0 < distance <= _tolerance_for(token)` |
| 3 | semantic claim match | `-len(subject ∩ words(evidence))` — the claim's OWN sentence's nouns, stopworded through the file's existing `_ABSENCE_STOPWORDS`, against the observation's text |
| 4 | same-step / tool fallback | nothing above separates them, and `sort` is stable, so the earlier record wins |

Rungs 1 and 2 need no second threshold to calibrate: an exact hit is a distance
of zero, so one float orders both.

**`reading` is the load-bearing element and it is the whole fix.**
`_number_candidates` now returns `(value_in_the_figure's_units, value_as_recorded,
reading)` where reading is `0` when the observation carries the figure as
written and `1` when it only carries it after the percent/proportion swap.
That flag is returned from the function that OWNS the swap rule rather than
recomputed in the ranking, for the reason this file keeps rediscovering: a
second copy of "may this token be read the other way" is how a citation starts
disagreeing with the verdict attached to it.

**Ordering by distance alone does not fix the measured case — it reproduces
it.** The unit coincidence sits at distance 0.0 and the true producer at
0.00484. Only putting the reading ABOVE the distance moves the citation,
because *a coincidence in another unit is not a closer record than a rounding
in this one*. That is mutant 2 below, and it is the one worth having.

`_best_match` also replaced `_closest_observation` inside `_is_grounded_number`,
so the question "does this pool carry the figure" is asked in exactly one place
and the ranking reads its answer rather than asking again. The boolean is
unchanged: `_closest_observation` took the nearest candidate and tolerance-
tested it, and if the nearest fails tolerance every other candidate is further
away and fails too.

Wired at two call sites, both in `_judge_numeric`: the direct-containment
branch, and the sign-in-words branch — **the latter ranked on the token the
predicate actually matched (`"-" + negated`), not the bare magnitude the answer
wrote**, or every observation would score `_UNRANKED` and the branch would
silently fall back to position.

Not wired anywhere else. The derivation branch is untouched (§6), and the six
non-numeric judges rank by nothing because their predicates are already the
semantics — for them, rung 3 IS the predicate and rung 4 is the tie-break, and
that is what they already do.

---

## 4. THE LAST CLAUSE: NO OBSERVATION, NO GROUNDED VERDICT

> *"If no evidence actually contains/supports the figure, verdict should be
> unresolved, not grounded."*

Implemented as an invariant on the branch where "matches a recorded
observation" is a sentence about ONE observation:

```
GROUNDED (direct containment) and ref is None
  ->  UNVERIFIABLE, unresolved=True, supporting_ref=None
      "<figure> is carried by this run's recorded figures taken together but by no
       single recorded observation, so there is nothing to cite for it and
       nothing a reader could check"
```

**UNVERIFIABLE, not UNGROUNDED, and the distinction is the whole safety
argument.** The run has not been caught fabricating; it has been caught unable
to say where a figure came from. So `blocks` is False — an answer carrying 248
traced figures loses none of them — and certification is denied, which is
precisely *"all checkable claims traced to recorded evidence"* ceasing to be
claimable about a figure nothing traces.

**AND THE HONEST HALF: it has zero violators on today's ledger, by
construction, and I am not going to dress that up.** `EvidenceLedger.numbers()`
is `_numbers_in` over the concatenated content of exactly the items the
resolver walks, and the `"\n"` join cannot create or destroy a number, so a
pool match implies an item match. Measured too: of 994 GROUNDED verdicts in the
suite, **zero numeric ones carry no ref** (§5a).

It is shipped anyway, and as a guard rather than as a fix, because the
invariant it states is one this file has already seen broken in the other
direction. `learn_columns` teaches the ledger NAMES that live in no evidence
item — deliberately, so a refused file can still say what its columns are
called. The first pool that does the same for FIGURES refuses here instead of
citing at random, and `test_todays_ledger_cannot_reach_that_branch` is the
tripwire that says when that day arrives. The test that exercises the branch
subclasses the ledger to widen its pool, which is the shape `learn_columns`
already established.

---

## 5. THE MEASUREMENTS

### 5a. 1,663 verdicts judged TWICE, in one process, on the same ledger

Not two suite runs — those differ for a dozen reasons and six other files in
`app/` are being edited by other builders as I write. **The `b19bea2` module is
loaded out of `git show` into this same process under a second name, and every
judgement the gate suite makes is made twice: once by the new judge and once by
the old one, on the same `Claim` and the same ledger, ported field by field.**
47 test files, working tree.

```
verdicts judged by both                                  1,663
differing in VERDICT                                         0
differing in REASON                                          0
differing in UNRESOLVED                                      0
differing in SUPPORTING_REF                                 73
baseline construction errors                                 0

distribution: grounded 994 · ungrounded 379 · unverifiable 266 · contradicted 24
```

**Zero verdicts changed. 73 citations moved.** That is the claim this round has
to make and it is the strongest form of it available: the refusal distribution
cannot have moved, because no refusal moved.

### 5b. The 10,307 stored verdicts: how many change verdict

`.labrynn/labrynn.db`, read-only, all 483 gate rows classified by the reason
string, which names the branch that produced each verdict:

```
6,319   numeric grounded, direct-containment branch   <- RANKED (citation may move)
   63   numeric grounded, derivation branch           <- not ranked, untouched
1,273   grounded, entity        ] 
  355   grounded, relational    ] ranking not wired to these judges
  102   grounded, superlative   ]
   83   grounded, temporal      ]
   44   grounded, causal        ]
   15   grounded, universal     ]
2,053   not grounded — the resolver never runs
-----
10,307
```

**Verdicts that change: 0 of 10,307.** That is not an estimate and not a
projection. The ranking cannot change a verdict by construction — it runs after
the verdict is decided and only reorders evidence the verdict already rests on
— and the one branch that CAN change a verdict (§4) requires `ref is None` on
the direct-containment branch, which cannot occur on a ledger whose pool is its
items' numbers. The 6,319 are the population whose CITATION is now decided by
content instead of position; the other 3,988 are untouched.

The stored rows cannot be re-judged — they carry no ledger, and the previous
builder's §4b said so before I got here. What they can do is bound the blast
radius exactly, and they do: **nothing outside those 6,319 rows is reachable by
this change at all.**

### 5c. Where the moved citations went — 0 worse, and 3 real ones in the corpus

A second instrumented run, 48 files (the 47 plus this round's), scores both the
old and the new citation by walking each ref back with `by_ref` and asking
`_best_match` how well the cited observation actually carries the figure:

```
verdicts judged by both                                  1,699
differing in VERDICT / REASON / UNRESOLVED                   2   <- see the note below
differing in SUPPORTING_REF                                 83
baseline construction errors                                 0

of the 83 moves:   BETTER  11    EQUAL  72    WORSE  0
of which, moved OFF a unit coincidence ONTO a plain reading   9
```

**Zero moves made a citation worse. Nothing regressed.** The 72 "equal" moves
are ties the semantic rung broke; they mostly walk a citation from an
`add_profile` file-name ref (`d.csv`, `sales.csv`, `shipment_log.csv`) to the
step-scoped observation of the same profile, which carries the figure just as
exactly and reads better at the other end of the link.

**And the measured defect is in the existing corpus, not only in my fixture.**
Three verdicts in the pre-existing suite moved off a coincidence:

```
'0.03'   old  d.csv                  reading=UNIT-SWAP  distance 0.0
         new  step-0:profile_dataset reading=AS-WRITTEN distance 0.0
```

The old citation pointed at an observation that carries `0.03` only by reading
some other number as a percentage; the new one points at the observation that
literally records `0.03`. That is Agent A's `0.11` with different nouns,
sitting in this repository's own test corpus the whole time.

**The note on the 2 verdict differences, because it is a limitation and not a
result.** Both are this round's own
`test_a_figure_no_single_observation_carries_is_unresolved_not_grounded`, one
per domain. They differ because the baseline module cannot be handed the
subclassed ledger — the port rebuilds a plain `EvidenceLedger`, whose pool is
then narrow, so the `b19bea2` judge says UNGROUNDED where the new one says
UNVERIFIABLE/unresolved. It is a comparison the harness cannot make, not a
behaviour change it caught. **Over the 1,663 verdicts of the 47 pre-existing
files the difference is 0, in verdict, reason and `unresolved` alike** (§5a,
which is that run without this file in it).

---

## 6. WHAT I DECLINED TO CHANGE, AND THE NUMBER THAT DECIDED IT

The obvious next step from §0 is to stop treating a unit-swapped coincidence as
support at all: if the ONLY reading anywhere in the run is the swap, then
nothing "actually contains" the figure and §4 should fire.

**I measured it before building it, and it would have been wrong.** Over the
761 numeric GROUNDED direct-containment verdicts in the 47 pre-existing files,
**2 are swap-only — and both are written with a `%` sign**:

```
'12%'    cited to statistical_test#0
'29.6%'  cited to dataset_profile#0
```

Those are a recorded proportion reported as a percentage, which is the ordinary
convention and is the thing the swap exists for. A swap-only refusal would have
blocked 2 honest percentage claims and **0 real defects** — the
248-figures-lost-over-3-spans failure with a new cause, arriving dressed as
rigour. And the discriminator is not available: a recorded `23` under a claimed
`0.23` is indistinguishable from a recorded `23` under a claimed `23%`, because
it is the same integer.

So the swap is **demoted, not banned**: ranked below every plain reading, so it
can never again take a citation away from an observation that carries the
figure as written, and still able to carry one when it is all there is.
`test_a_percentage_still_grounds_on_the_proportion_that_was_recorded` is that
decision, kept, in both domains.

**The derivation branch is untouched for the same reason.** A derivation whose
two operands come from two different observations is grounded and cites
nothing, and that is 63 of the stored verdicts. It is tempting to call it
unresolved under the user's clause. It is not: two observations DO support it.
What is missing is an ADDRESS for a two-source citation, not support — and
FIELD.md PART IV Task 3 already records this detector being too strict, not too
loose. Widening `supporting_ref` to a list is a different round with its own
consumer.

---

## 7. THE TWO ID SHAPES — DIAGNOSED, NOT MINE TO FIX

Agent A's second note: `rank_signals` (bare) beside
`step-4:test_hypothesis:adjusted` (step-scoped). Located exactly.

```
app/engines/agent_loop.py:11003       ref_id="rank_signals"
```

That is the ONLY bare literal `ref_id` in `agent_loop.py`; every other mint in
the file is `f"step-{i}:{tool}"` or a suffixed form of it. There is also a
third shape, from my own file — `add_profile` mints `ref_id=fileName`
(`"d.csv"`, `"sales.csv"`), and `ref_for` falls back to `f"{kind}#{index}"`
for an item whose producer minted nothing.

**`agent_loop.py` is held by another builder, so I wrote nothing in it.** For
MASTER to route: the fix is one line, `ref_id=f"step-{step_index}:rank_signals"`,
and it is safe because `by_ref` is `ref_for`'s exact inverse — nothing parses
the string, so changing its shape changes no behaviour beyond the address. It
would also close BUILDER-2's §8.1 request to BUILDER-1, which needs one address
space for the `supports` edge.

Incidentally and not by design, this round moves citations TOWARD the
step-scoped space: several of the 73 moved from an `add_profile` file-name ref
to a `step-N:profile_dataset` ref.

---

## 8. THE GATES

**Gate 1 — the vocabulary scan.**
`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**,
working tree. No dataset, column or task noun enters `app/`; both test domains
are invented in the test file.

**Gate 2 — two domains sharing no vocabulary.** A bicycle-workshop repair log
(`repair_ref · wheel_size · bay · parts_cost_eur · return_visit`) and a
vineyard harvest export (`plot_code · brix_level · vine_row · yield_kg ·
replant_flag`). No noun appears in both, and neither shares one with the run
Agent A measured or with BUILDER-2's cold-chain/library pair. **13 assertions,
each run in both domains, 26 tests, all pass in both — and every mutant below
is killed in BOTH, never one.** Every mutant failure count is even, which is
the mechanical form of that claim.

The domains are not two skins on one fixture. Each carries the SHAPE of the
defect with its own numbers: an integer in the profile (`bay` max 7,
`vine_row` max 9) that the unit swap turns into the claimed figure at distance
zero, against a ranking that records it as written at distance 0.0016 and
0.0033 respectively. A fix tuned to one distance fails the other.

**Gate 3 — the three questions.** §1, before the verdict-changing code.

**Frequency before capability.** 10,307 stored verdicts, 6,319 on the affected
branch — 61% of the product's whole judgement history (§5b).

### The mutants, each applied to the working tree and reverted after

The file was restored from a byte copy taken by the mutant runner and verified
`cmp`-identical afterwards. No `git stash` / `checkout --` / `restore`.

| # | mutant | result |
|---|---|---|
| 1 | `ref_of` ignores the ranking — first match, the shipped defect | **killed, 10 tests** |
| 2 | rank by distance alone, drop the reading tier | **killed, 8** |
| 3 | reading tier inverted — a unit coincidence outranks a plain reading | **killed, 8** |
| 4 | semantic tie-break dropped | **killed, 2** |
| 5 | the ranking ADMITS as well as orders — sort every item, not the accepted | **killed, 2** |
| 6 | a grounded figure nothing carries stays GROUNDED (the §4 guard removed) | **killed, 2** |
| 7 | the order is no longer stable — later records win ties | **killed, 2** |

**Mutant 2 is the one worth having.** It is the fix a reasonable person writes
first — "cite the nearest recorded value" — and it reproduces the defect
exactly, because the coincidence sits at distance zero. 8 tests say so.

### Regression

* 48 gate-touching files, 1,036 tests, working tree: **2 failed, 1,034
  passed.** Both failures are `tests/test_integration_wiring.py`
  (`..._is_a_test_mismatch`, `..._refuses_the_first_finish...`) and both
  **fail identically at a clean `b19bea2` worktree** — F4/F9, pre-existing,
  confirmed by running them there rather than by citing ARCH.md.
* An earlier run showed 3 further failures
  (`test_behaviour_evals`, `test_engine_discovery` ×2); all 3 pass in the
  working tree without the double-judge plugin attached, so they are the
  plugin's own interference with a suite that introspects the engine class,
  not a regression. Named rather than dropped.
* `python -m app.run_health`: **ok**.
* `tests/test_precision_disclosure.py`, `test_certification_conjunction.py`,
  `test_frontend_gate_contract.py` — the three files nearest the changed
  helpers: **38 passed**.

---

## 9. WHAT A CITATION STILL CANNOT GUARANTEE

Eight things, and the first four are the ones a reader would actually be
misled by.

**1. That the figure is right.** The citation says the run recorded this
number. It does not say the run should have. A wrong measurement, correctly
cited, is still wrong — and now it is wrong with a link.

**2. That this is where the model got it.** The harness reconstructs the
source from content; nothing records what the model read. When two
observations carry the same number the ranking cites the one that carries it
BEST, which is the most defensible answer available and is not the same as the
true one.

**3. That a unit-swapped citation is a real source.** The swap is demoted, not
banned (§6). Measured, on the reproduction with the true producer removed:

```
profile + ranking   ->  grounded  ref=rank_signals            reading = AS WRITTEN
ranking + profile   ->  grounded  ref=rank_signals            reading = AS WRITTEN   (order-independent)
producer removed    ->  grounded  ref=step-0:profile_dataset  reading = UNIT SWAP
```

The third line is the residual. With no plain reading anywhere in the run,
`0.11` still binds to a profile holding `11`, and that is the weakest citation
the system can issue. It is honest about the verdict and silent about the
weakness: **the payload does not carry the reading.** Exposing it is the
cheapest next thing anyone could do here.

**4. A related pre-existing hole the reproduction turned up, verified at
`b19bea2` and NOT introduced by this round.** A figure whose sentence carries
the sign can be intercepted by the direct branch on a coincidence before the
sign-in-words branch ever runs:

```
answer  "...show 0.18 lower throughput..."   ranking records -0.1804211
profile records  bay max=18   ->  18/100 = 0.18 exactly
b19bea2:      grounded  ref=step-0:profile_dataset
working tree: grounded  ref=step-0:profile_dataset   (identical)
```

The ranking cannot reach the true producer because the direct branch's
predicate rejects it — it holds `-0.18`, not `+0.18` — and the resolver is not
allowed to overrule the predicate. Fixing it means reordering two branches of
`_judge_numeric`, which changes verdicts, which is a round with its own
evidence. **Reported, not fixed.**

**5. A derivation over two observations still cites nothing.** 63 of the
stored verdicts. `supporting_ref` is one address and half a derivation is a
citation that does not reproduce (§6).

**6. It is not a lineage.** `by_ref` returns the observation. It does not
return the file, the step's inputs, or the rows behind it. The run graph holds
all of that and — FIELD.md Task 1 — nothing can ask it.

**7. It says nothing on a refusal, deliberately.** A citation on a blocked
claim reads as evidence FOR the thing being refused. Mutant 6 of BUILDER-2's
table; still asserted here.

**8. Four address shapes are still in use** — `rank_signals`,
`step-N:tool[:suffix]`, a bare file name from `add_profile`, and
`kind#index` from `ref_for`'s fallback. Anything walking refs handles all
four. §7 has the one-line fix and whose file it is in.

---

## 10. FOR MASTER

* **One line, not mine:** `app/engines/agent_loop.py:11003`,
  `ref_id="rank_signals"` → `ref_id=f"step-{step_index}:rank_signals"`. Safe —
  `by_ref` is `ref_for`'s exact inverse and nothing parses the string. Closes
  Agent A's second note and BUILDER-2's §8.1 ask to BUILDER-1.
* **Residual 4 above** is a real defect with a reproduction, in
  `_judge_numeric`'s branch order. It is my file. It changes verdicts, so it
  is a routed decision, not something to slip in under a citation fix.
* **The payload does not carry the reading.** A one-field disclosure
  (`supporting_ref_reading: "as written" | "unit swap"`) would let a reader see
  residual 3 instead of having to know about it. Cheap, and it is a contract
  change to `to_dict`, so it is MASTER's call.
