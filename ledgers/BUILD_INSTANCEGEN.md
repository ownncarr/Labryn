# BUILD_INSTANCEGEN.md — the instance generator, and the split it must not corrupt

BUILDER-F3, 2026-09-20, priority 6. **Code under test: the working tree on
`main` at `0b84d27`**, with `app/engines/families.py` and my two test files
untracked. Other builders are editing `agent_loop.py`, `store.py`,
`retriever.py`, `api/workflows.py` and `test_three_runs_one_investigation_three_models.py`
in the same tree; none of those is read by anything measured here, and
`baselines.py` is **unmodified** (`git status` shows it clean, before and
after).

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written to this file and read back before `families.py` existed. It is first
in the file because it was first in time.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the sentence has no benchmark noun in it. The user is **anyone who
wants to know whether their idea is better than what is already known, and has
exactly one worked example of the problem.** The bug they file:

> *"I gave it my one test case. It said my method won. I made twelve more
> cases by hand over a weekend, and now I can't tell whether the twelve are
> twelve cases or one case twelve times — I wrote them all, so I know what's
> in them."*

Two defects, both harness:

- **A family of one is not a family.** `baselines.search()` cannot state a
  held-out result without instances to hold out, and hand-writing them is the
  cost that stops people producing any.
- **A human who writes the instances has seen the held-out set.** Every
  "generalises to unseen cases" claim made on hand-written instances is made
  by someone who wrote the unseen cases. A seeded generator is the only way
  the held-out half is unseen in the sense the word is doing work.

### 2. What does this still REFUSE?

| refusal | where |
|---|---|
| a regime with fewer than 2 instances (it cannot be on both sides of a split) | `generate()` raises, naming the regime |
| a `fraction` below the splitter's own 1/256 resolution (no id can ever be held out) | `generate()` raises, naming the fraction |
| reproducing a family whose recorded `version` no longer matches | `Family.differs_from()` returns the first concrete difference |
| a payload builder that is not a deterministic function of the rng it is handed | `generate()` builds the family twice and refuses on disagreement |

And one refusal deliberately ABSENT: the generator does not refuse a *family*
for being easy, unbalanced in difficulty, or badly chosen. It does not know
what the score means. It emits `(payload, regime)` and nothing else — the
scoring, the approaches and the bar stay the caller's, which is the same
user decision that governs the formalizer.

### 3. Would this exist if the model were better?

**Yes.** A perfect model still cannot hold instances back from itself. The
whole value of the held-out half is that the thing being judged did not see
it, and a model that generates the family has seen the family. This is
harness, and it is harness for the same reason the noise floor is: it is a
fact about the *experiment*, not an inference about the *domain*.

---

*(Everything below this line was written after the measurement, and after the code.)*

# PART I — THE MEASUREMENT, STATED BEFORE THE DESIGN

Script: `backend/scripts/measure_the_split.py`, run against `app/engines/baselines.split`
**unmodified**. 2000 families x 12 instances (the size BUILD_MOONSHOT actually
ran), 4 regimes cycling, `HELD_OUT_FRACTION = 0.5`.

| id scheme | mean held-out | P(a side empty) | P(a regime entirely on one side) |
|---|---|---|---|
| `case_0..case_11` | **66.7%** | 0.0% | **100.0%** |
| `wide_0, narrow_0, ...` | **58.3%** | 0.0% | **100.0%** |
| `n0008_00` (size-encoded) | 50.0% | 0.0% | **100.0%** |
| uuid4 | 50.3% | 0.1% | 69.5% |
| `fam3_case_7` (per-family prefix) | 50.2% | 0.0% | 69.0% |

**Is `regime` independent of the split?** Pooled 2x4 contingency, chi-square,
critical value 7.815 at 3 dof:

```
case_0..case_11    chi2 =  6000.000  DEPENDENT
                     wide    66.7% held out      narrow  66.7% held out
                     sparse 100.0% held out      dense   33.3% held out
wide_0/narrow_0    chi2 = 13028.571  DEPENDENT
                     wide    66.7% held out      narrow 100.0% held out
                     sparse  66.7% held out      dense    0.0% held out
size-encoded       chi2 = 13333.333  DEPENDENT
                     wide     0.0% held out      narrow  66.7% held out
                     sparse  33.3% held out      dense  100.0% held out
uuid4              chi2 =     1.159  independent
per-family prefix  chi2 =     6.379  independent
families.generate  chi2 =     1.409  independent
```

**The concern survives measurement, and it is worse than I wrote it.** I
expected a correlation. What the numbers show is not a correlation, it is an
identity: with a fixed naming scheme the split is a **fixed function of the
names**, so it is *the same split in every family*. Look at the min and max
columns of the first three rows — `min == max`. Under `case_N`, the regime
`sparse` is 100% held out in family 1 and in family 2000 and in every family
that scheme will ever produce: **the search never sees a sparse instance**.
Under `regime_N`, `dense` is 0% held out in every family: **the gate never
judges on a dense one.** Not on average. Permanently, by construction, for
every family that generator will emit.

And it is not only regime. With the size-encoded scheme, one family of 12:

```
visible : n0008_00 n0016_02 n0024_04 n0028_05 n0032_06 n0040_08   mean size 24.7
held-out: n0012_01 n0020_03 n0036_07 n0044_09 n0048_10 n0052_11   mean size 35.3
```

The held-out half is 43% larger, forever, for every family that generator
emits.

**Steerability, measured:** trying id prefixes `v0_`, `v1_`, ... until the split
falls the way you want — **5 of the 6 hardest instances held out on attempt 4**;
all 6 on attempt 5718. A generator "choosing a naming convention" is choosing
a split, whether or not anyone intends it.

## WHAT `split_degenerate` ACTUALLY CATCHES — read by execution

```python
Evaluation(visible=(1 instance,),        held_out=(1 instance,))            -> NOT degenerate
Evaluation(visible=(6 x regime "wide",), held_out=(6 x regime "narrow",))   -> NOT degenerate
Evaluation(visible=(),                   held_out=(1 instance,))            -> degenerate
```

`split_degenerate` is `not self.visible or not self.held_out`. It catches an
**empty side** and nothing else. It does not see a regime wipe, it does not see
a size skew, it does not see 1-vs-1, and it does not see that the split is the
same one every time. That is a fair scope for the property — but it means the
promotion gate's *"held-out instances exist"* check passes on a split where
the entire held-out half is one regime, which is the single case where a
held-out result is most misleading. Pinned as a finding for whoever owns
`baselines.py`; **not fixed here**, because the generator makes it true by
construction and I was told not to touch that file without being forced.

## (a) / (b) / (c) — THE DECISION

**(a). The generator assigns the split from its own seed stream, stratified by
regime — but it does not record that assignment as a second fact.**

(c) is out: the numbers above are not marginal.

(b) — opaque ids — is the cheaper fix and I rejected it on the measurement.
uuid4 buys independence *in expectation* (chi2 1.159) and nothing else: **69.5%
of 12-instance families still lose a whole regime from one side**, 0.1% are
fully degenerate, and the evidence package becomes a list of hex strings
nobody can read. Independence across 2000 families is not the property that
matters; a run evaluates ONE family, and per-family is where uuid4 fails.

(a) as built, same table, same script (`backend/scripts/measure_the_split.py`):

| scheme | held-out | P(side empty) | **P(a regime wiped)** | chi2 | ms/family |
|---|---|---|---|---|---|
| `case_N` naive | 66.7% | 0.0% | **100.0%** | 6000.000 | 0.12 |
| uuid4 opaque | 50.3% | 0.1% | **69.5%** | 1.159 | 0.33 |
| **`families.generate`** | **50.3%** | **0.0%** | **0.0%** | **1.409** | 1.24 |

## HOW (a) AVOIDS BEING THE THIRTEENTH "FACT IN TWO PLACES"

This is the part the decision turns on. The obvious way to do (a) is to store
the chosen split on the family. That is a second copy of the split beside
`baselines.split()`'s, and `evaluate()` would still use `split()` — so the
recorded one would be the truth and the computed one would be what the system
acts on. Exactly the defect class.

So the generator **mines the id instead**: it appends a nonce and re-tries
until `baselines.split()` itself puts the instance where the seed stream said.

- `split()` stays the ONE definition of the split. Nothing is recorded beside it.
- `evaluate()` needs no new argument and `baselines.py` needs no edit.
- The contract holds and is verified by execution in the new scheme, not
  assumed: `test_the_split_is_independent_of_order` shuffles and reverses the
  family and gets the identical held-out set;
  `test_a_fresh_process_reproduces_the_recorded_version` runs it in a child
  interpreter under two different `PYTHONHASHSEED` values.
- The steerability that made the hash unsafe is the mechanism that makes it
  safe. It is used **once**, at generation time, by code that cannot see a
  score, an approach or a goal — and the provenance says so in writing.

Cost: `1/p` tries per id, measured at **2.0** across sizes 12 to 3000.

# PART II — "SEED/VERSION RECORDED" AS A FIELD THAT REPRODUCES

`Family.version` is **computed, never declared**: a sha256 over the family's
own content — every id, every regime, every payload repr, and which side of
the split each landed on. There is no hand-typed version constant, because a
hand-typed version is the same defect in a different costume.

**The fresh-process proof** (`test_a_fresh_process_reproduces_the_recorded_version`):
a child `python -c` regenerates both families at `seed=2024` and prints
`version` plus the held-out id list; run twice with `PYTHONHASHSEED=0` and
`PYTHONHASHSEED=12345`, byte-identical, and identical again to the parent
process's own regeneration. Seed + version reproduce the family **and** the
split, in a process that shares nothing with this one.

## WHAT HAPPENS WHEN THE GENERATOR'S CODE CHANGES UNDER A RECORDED SEED

**It is caught and named, and I watched it happen to me mid-build.**

Measured live: `seed=31` on the sawmill family recorded
`version 2bcf13f9261e5bb9`. I then changed one thing in `families.py` — the
stratification remainder went from `round()` to a seeded Bernoulli draw,
because `round(3 * 0.5)` is 2 under banker's rounding and every odd regime at
`fraction=0.5` was holding out 67% instead of 50%. Same seed, same spec, same
builder, and the family became `version 49b8995c5a2fe0aa`. The seed did not
silently come to mean something else; the digest moved with it.

Three mechanisms, and the distinction between them is the point:

1. `Family.version` moves on **any** change to the ids, the payloads, the
   stratification, `build`, or `baselines.split()` itself. The digest is over
   the output, so it does not need to know which of those changed, and it is
   not fooled by an edit to a comment either.
2. `Family.differs_from(other)` returns **the first concrete difference** —
   `"payload of case-knotty-004-1: the builder produced something else from
   the same seed"`, or `"the SPLIT moved with the ids unchanged, so
   baselines.split() itself changed"`. This codebase's rule is that a refusal
   names the edit; a boolean would send the next person to the wrong file.
3. `regenerate(provenance, build)` **raises** rather than returning a family
   that shares a seed with the one in the ledger and nothing else.

And the one failure a digest cannot see: a `build` that reads a clock, a
global or an unordered set produces a *different* family every time, so the
digest is meaningless rather than wrong. `generate(verify=True)` — the
default — builds the family twice and refuses on disagreement, at generation
time rather than three runs later.

# PART III — END TO END, AND GATE 2

Two problem families, sharing no vocabulary, **neither in any of the pairs
already used in `ledgers/`** (grepped: workshop/lexicon, lighthouse/taxidermy,
paragliding/foley, seed-bank/tram-depot, saffron/submarine-cable, tea-estate/
numismatic, cuneiform/stained-glass, ropeway/oyster, apiary/campanology,
ferry/fish-ladder, glacier/glasshouse, grain-elevator/mushroom-farm, foundry,
bakery, bicycle-workshop, cold-chain, hospital-equipment, retail/ward,
saltworks/puppet-theatre, tattoo-pigment/wind-turbine, R-genomics/Node-payments,
municipal-water, HR/sales export, ACL/rules):

| | domain one | domain two |
|---|---|---|
| nouns | bole, plank, kerf, waste, slab, sawyer | tome, spine, mend, bench-minutes, worth, shelf |
| shape | cutting stock — fill one bole | selection under a budget — knapsack |
| score | waste in mm | worth rescued |
| **sense** | **MIN** | **MAX** |

The senses are opposite **on purpose**. A generator that had absorbed "lower is
better" would pass every structural assertion on domain one and only break at
the end-to-end run, which is the one place the sense is read.

`.venv/Scripts/python.exe tests/test_a_generated_family_cannot_choose_its_own_holdout.py`:

```
BINDERY (max)
  family      seed 31  version 96d7045d31f51e62  18 instances in 2.2 ms (25 mining tries)
  strata      {'brittle': (3,3), 'foxed': (3,3), 'sound': (3,3)}   regime-degenerate: none
  noise floor 0.0    split 9 visible / 9 held out    4 approaches in 0.001s
  dead ends   3       moonshot engaged=True
  worth-per-minute-then-fill   visible  0.00  held-out  0.00  gap  0.00    PROMOTED False
  worth-per-minute-squared     visible -0.22  held-out -0.22  gap -2.8e-14 PROMOTED False
  package a3fbd047...  promoted=[]  mayClaimNew=[]

SAWMILL (min)
  family      seed 31  version 49b8995c5a2fe0aa  18 instances in 2.8 ms (41 mining tries)
  strata      {'slender': (3,3), 'knotty': (3,3), 'burly': (3,3)}  regime-degenerate: none
  noise floor 0.0    split 9 visible / 9 held out    4 approaches in 0.003s
  dead ends   4       moonshot engaged=True
  widest-then-narrowest        visible 18.89  held-out  2.11  gap 16.78   PROMOTED True
  kerf-aware-widest            visible  0.00  held-out  0.00  gap  0.00   PROMOTED False
  package ff4acee6...  promoted=['widest-then-narrowest']  mayClaimNew=[]

wall clock for both domains: 0.39s
```

**The number worth reading is the sawmill overfit gap: +16.78.** The candidate
won by 18.9 on the cases it could see and by 2.1 on the cases it could not —
89% of its apparent advantage was fitted to the visible split. It still
promoted, correctly, because 2.1 clears a measured floor of 0.0; and the
package carries the gap next to the promotion rather than behind it. On a
generated family that is a stronger demonstration than the hand-written one,
because nobody chose these nine cases.

Both domains reached a verdict, in opposite senses, with the gate saying yes
once and no three times. A generator whose families cannot reach a verdict is
not done; these can.

## A DEFECT IN THE HUMAN-DRIVEN DOOR, FOUND BY USING IT

`scripts/moonshot_run.py` is the only sanctioned caller of `baselines`. Run
with a problem file that defines `CANDIDATES`, it **crashes**:

```
candidate    : widest-then-narrowest
  File "scripts\moonshot_run.py", line 104, in main
    print(f"   [{'pass' if check.ok else 'FAIL'}] {check}")
AttributeError: 'Check' object has no attribute 'ok'
```

`baselines.Check` has `passed`, not `ok`. The script has evidently never been
run past the dead-ends section — Standing Order 2, arriving on the file whose
docstring is the design argument. Line 96 has the same shape of bug: it prints
`{dead}`, the dataclass repr, where every other consumer prints
`{dead.what}: {dead.why}`.

**I did not edit the file** (BUILDER-F2 may want it this round). The patch,
verbatim — line 104:

```python
        for check in getattr(decision, "checks", ()):
            print(f"   [{'pass' if check.passed else 'FAIL'}] {check.name} - {check.detail}")
```

and lines 95-96:

```python
    for dead in ev.weaknesses():
        print(f"   - {dead.what}: {dead.why}")
```

# PART IV — THE LOOP WIRING, VERBATIM, NOT APPLIED

Priority 7, and **nothing here blocks**: `families` produces instances and
gates nothing. It is in `UNIMPORTED_ENGINES`, so this is the whole of the
change if and when someone decides the family may come from a tool call.
**It should not**, and the argument is in the exemption.

`scripts/moonshot_run.py` needs **no change at all** for a generated family —
the problem-file contract already covers it, and this is the entire diff to a
problem file:

```python
# problem_<yours>.py -- INSTANCES generated instead of hand-written
from app.engines import baselines, families

def build(rng, regime, index):
    """YOUR code. The only thing here that knows what the problem is."""
    ...                                    # -> a payload

FAMILY     = families.generate(build, {"slender": 6, "knotty": 6, "burly": 6},
                               seed=31)    # record FAMILY.provenance()
GOAL       = baselines.Goal(...)           # yours
APPROACHES = (...)                         # yours, runnable
INSTANCES  = FAMILY.instances              # split at birth, stratified
CANDIDATES = (...)                         # optional
```

Verified end to end through that door (with the two `moonshot_run.py` print
bugs above still present, so it dies at the first candidate and everything
before it is real output):

```
[problem file] family seed=31 version=49b8995c5a2fe0aa strata={'slender': (3,3), 'knotty': (3,3), 'burly': (3,3)}
question     : cut less of every bole into sawdust
noise floor  : 0.0   split: 9 visible / 9 held out   mapped: 4 approaches in 0.00s
dead ends    : 4
```

And if a loop branch is ever wanted, it belongs beside BUILD_MOONSHOT's
`search_design_space` branch and it is this — note that `build` and `spec`
come from the PROJECT's registered problem definition, never from `args`:

```python
    if tool == "search_design_space":
        from app.engines import baselines as _baselines
        from app.engines import families as _families

        # The problem definition is the caller's, registered out of band.
        # NOTHING in `args` may reach `build` or `spec`: the family is the
        # domain of the bar, and a model that picks the cases picks which
        # cases it is judged on.
        build, spec, approaches, candidates = self.problem_definition()

        family = _families.generate(build, spec,
                                    seed=int(args.get("seed", 0)),
                                    label=self.project_id or "case")
        found = _baselines.search(
            _baselines.Goal(args["goal"], sense=args.get("sense", "min"),
                            target=args.get("target"),
                            time_budget_s=args.get("time_budget_s")),
            approaches, family.instances,
            repeats=int(args.get("repeats", 3)),
            project_id=self.project_id,
        )
        observation = {**found.package(), "family": family.provenance()}
```

Three warnings, the first two inherited and the third new:

1. `approaches` and `instances` must not come from the model.
2. The package is an OBSERVATION, not a finding; `speculative: true` must
   survive whatever renders it.
3. **`seed` is the only argument safe to take from the model**, and only
   because the family it produces is stratified and content-hashed either way.
   A model that could choose `spec` could ask for one instance of the regime
   it is bad at.

# PART V — COST, GATES, AND WHAT THIS DOES NOT DO

**Cost of a family** (`backend/scripts/measure_the_split.py`, trivial payload builder, so
this is the generator's own overhead and not the caller's `build`):

| instances | ms | mining tries | tries/id |
|---|---|---|---|
| 12 | 1.7 | 28 | 2.33 |
| 60 | 7.1 | 135 | 2.25 |
| 600 | 55.0 | 1204 | 2.01 |
| 3000 | 245.3 | 5991 | 2.00 |

Linear, ~0.08 ms/instance, `2.0` mining tries per id at `fraction=0.5`.
Lopsided fractions were probed to 0.1 and 0.9 and cost 2.12-2.45 tries/id
against a `MINE_CEILING` of 4096.

**Generation is not the cost. Running is.** A family of 18 through
`baselines.search()` with 4 approaches at `repeats=3` was **0.001-0.003 s** of
solver time here, because these solvers are trivial; the whole two-domain
demonstration is **0.39 s wall clock and zero model calls**. The scaling that
matters is `approaches x instances x repeats` calls to the caller's code —
generating a 600-instance family costs 68 ms and then costs whatever
600 x approaches x 3 runs of their solver costs, which is theirs to know.
`Goal.time_budget_s` is measured after the fact, not enforced during (the
existing `ponytail:` note in `_run_cell`), so a runaway approach on a large
generated family is still charged in full.

**Model calls: ZERO.** The module imports no provider and needs none — a
family is a seeded payload builder and a hash. The `.env`/silent-mock trap is
answered by not depending on a provider at all. Nothing was written to the
shared store either: `workspace/` held **4427 files before and 4427 after**,
and `search()` was called with `project_id=""`, the branch that skips both
`moonshot.survey` and `corpus_note_for_project`.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green.

**Gate 2** — Part III. 27 tests, 20 of them parametrised across the two
domains, 7 domain-free.

**Gate 3** — the top of this file, written before the code.

**Reachability** — I chose the **documented `UNIMPORTED_ENGINES` exemption**,
not an importer. The argument is `baselines`' own argument one step further
down: if the model may not supply the approaches because that is supplying its
own bar, it may not supply the instance family either. The reason is written
into `tests/test_reachability.py` beside the `baselines` entry, with the
chi-square in it, so the next person meets the measurement rather than a
name on a list. `test_no_new_engine_module_becomes_unreachable` and
`test_the_allowed_list_does_not_outlive_its_entries` are **green** in this
tree (the brief listed the first as pre-existing red; it is not red here).

## WHAT THIS STILL CANNOT DO

1. **It does not know whether a family is any good.** It emits `(payload,
   regime)` and cannot see a score. A builder that makes twelve near-identical
   instances produces a perfectly stratified, perfectly reproducible family
   that proves nothing, and nothing here notices. The regime tag is the
   caller's claim about variety, and it is taken on trust.
2. **Stratification is by regime only.** If difficulty varies *within* a
   regime, the split is random within it — which is the right default and is
   not a guarantee. `strata` reports counts, not spread.
3. **`split_degenerate` is still blind to a regime wipe** for anyone who
   builds a family by hand. The generator cannot produce one; `baselines.py`
   would still accept one.
4. **Nine held-out instances is a weak guard**, exactly as BUILD_MOONSHOT
   said of twelve. The generator makes 600 as cheap as 18 — which moves the
   limit from "somebody has to write them" to "somebody has to pay for the
   runs", and that is the honest version of this build's contribution.
5. **It is not a benchmark-shaped fix, and here is the test of that claim:**
   the module names no domain, holds no default spec, contains no scoring, no
   threshold and no constant fitted to anything. Its two non-derived numbers
   are `SPLIT_RESOLUTION` (1/256, which is a property of `split()`'s one-byte
   read, measured) and `MINE_CEILING`. If job-shop and both of my families
   vanished, `generate(build, spec, seed=...)` would be unchanged.

## FILES

```
backend/app/engines/families.py                                          new
backend/tests/test_a_generated_family_cannot_choose_its_own_holdout.py   new, 27 tests
backend/scripts/measure_the_split.py             new, the measurement in Parts I and V
backend/tests/test_reachability.py                       +20 lines, the exemption
ledgers/BUILD_INSTANCEGEN.md                                             this
```

`baselines.py`, `novelty.py`, `moonshot.py` and `scripts/moonshot_run.py` are
**unmodified** — `git status` shows all four clean.
