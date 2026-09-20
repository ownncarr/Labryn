# BUILD_FINISH.md — BUILDER-Z2: `finish_with_claims`, the declared binding

> The failure this closes: DABstep 2697 answered `F:8666.42` against a gold of
> `E:13.57` **and the gate certified it** — one claim, `numeric`, `grounded`,
> `measured`, `supporting_ref: step-8:inspect_rows`, `blocks: False`,
> `confidence 1.0`. Nothing malfunctioned. The figure is real and the run
> measured it. It is the wrong QUANTITY, and `BUILD_SUFFICIENCY` named the
> limit from the inside: *"nothing can decide whether a statable claim is the
> claim the objective asked for."*

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written first, committed first, and the code below was written after. The
order is the point: Gate 3 exists because the builder is also the reviewer.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the user is an analyst reading a report she did not run.**

She asks a consultant's agent: *"which of our oyster-hatchery tanks should we
move the spat into to keep the monthly running cost lowest, and what would that
cost?"* The run profiles the tank ledger, writes a per-tank cost file, sorts it,
and answers **"tank 4, at 8,666.42"**. Every figure in that sentence was
measured by the run. The number is in the file. The certification says
*grounded*.

What she cannot see, and what no part of the report tells her, is that the
column sorted was **lifetime** cost and she asked for **monthly** — or that the
sort was descending and she asked for the lowest. The report is *true about the
data* and *not an answer to her question*, and the two are printed identically.

That is a workflow complaint with no benchmark in it: **"the system told me it
was sure, and it was sure about a different number than the one I asked for."**
Every consultant who has ever received a correct table answering the wrong
question has filed this bug.

The reason the harness cannot see it today is structural, not linguistic. The
gate receives PROSE and has to *extract* what the run claimed. Extraction can
recover *a figure and where it came from*. It cannot recover *what the figure
was offered as*, because that was never stated — it was inferred by the reader.
`finish_with_claims` asks the model to state it.

### 2. What does this still REFUSE?

**It refuses nothing, deliberately, and that is the version that ships.**

This is the relaxation direction, so the question is really *what does it still
report*, and the honest answer must name what it now lets through:

* **It still lets a wrong answer finish.** A model that declares
  `{"slot": "cost", "ref": "step-8:inspect_rows", "value": "8666.42"}` on the
  hatchery question gets a run that finishes, with the answer intact. Nothing
  is blocked.
* **It still lets an unverifiable slot through as UNCHECKED**, never as
  satisfied — the `objective.check` rule, copied rather than reinvented.
* **The existing gate is untouched**, so everything it refused before, it
  refuses now, on the same text, with the same verdicts.

What it newly *refuses to do* is the thing that caused the failure: **it
refuses to let "the figure is real" and "the figure answers the question" be
read off one boolean.** After this, three facts are recorded separately and one
of them is openly unproven.

The case against blocking is measured, not cautious. BUILDER-Y2 scored
`dabstep_2697`'s coverage at 0.60 and named the right slots *for partly the
wrong reason*: the contract spells the subject the way the QUESTION does
("Authorization Characteristics Indicator"), the data spells it the way the
COLUMN does (`aci`), and coverage reports an abbreviation as an absence.
**A relevance gate wired to a veto would have refused a correct answer over a
synonym.** So: report, do not block. The rate comes first, the gate comes after
somebody has the rate.

### 3. Would this exist if the model were better?

**Yes — and it gets MORE useful as the model improves, which is the test.**

A better model still cannot make its own binding checkable by asserting it. The
harness is what resolves the ref, re-reads the observation, and compares the
figure with the same predicate the judge uses. That work is not advice and it
does not get cheaper with a smarter model.

And the direction of value inverts the usual argument. A weak model declares
bindings badly and the harness catches it. A strong model declares them well —
and then the declaration is *free structured supervision* the harness could
never have extracted from prose at any model strength, because the prose never
contained it. The failure being closed is not "the model was dumb": DABstep
2697's model measured six tanks correctly and read the right file. It answered a
question adjacent to the one asked, confidently, in good faith. A better model
does that less often and still does it.

---

## THE CORRECTION THAT DECIDED THE SHAPE: `claim_ids` ARE NOT CITABLE

The ask said the model should cite `claim_ids`. It cannot, and this is
mechanical rather than a matter of taste.

`run_graph._bind_claims` is called from `record_result` (`run_graph.py:1037`).
`record_result` is called at `agent_loop.py:6319` — **the end of the run.** Its
input is `gate["verdicts"]`, and the gate produces those **by judging the
answer.** A claim node is therefore DERIVED FROM the answer. A model citing
`claim:run-123:8` inside `finish` would cite something that does not exist until
its own answer has been judged. Circular.

What exists mid-run is the EVIDENCE ref space — `step-{i}:{tool}`, stamped at
`agent_loop.py:5730/5944/5968` as observations are recorded, already the space
`Evidence.ref_id` fills and `supporting_ref` points into, and the space
`distill` resolved **73 of 73** refs against.

**So the citable unit is an evidence ref.** Claims are still minted afterwards,
unchanged — but now from a DECLARED binding rather than an extracted one.

---

## 1. THE MEASURED PREAMBLE COST — IT DOES NOT FIT, AND THE CEILING IS NOT MOVED

Measured with `agent_loop.preamble_tokens` on the alpha fixture
(`tests/test_prompt_compression.alpha_reachable` — a real workspace holding one
CSV, the affordance block the loop itself builds, 17 reachable tools), from the
same interpreter, working tree:

```
baseline (before any edit)                        9,244    ceiling 9,280
declared, NOT offered on this turn                9,338    (+94)
declared AND offered on this turn                 9,483    (+239)
```

**Headroom is 36. The branch does not fit, either way.** The ceiling is left
where it is and `ALPHA_RUN_CEILING` is untouched.

### THE +94 IS THE PART `reachable_tools` CANNOT NARROW AWAY

The ask's cost model — *"a new TOOL costs one branch, ~200 tokens"* — is right
about the branch and misses a fixed charge underneath it. `reachable_tools`
narrows which tool is DESCRIBED; it does not narrow the enum. Decomposed by
measurement:

| component | tokens | narrowed by `reachable_tools`? |
|---|---|---|
| the enum member, flat schema + catch-all branch | 10 | **no** |
| `cites` + `unanswered_slots` keys, flat schema | 15 | **no** |
| the same two on `_as_union`'s catch-all branch | 15 | **no** |
| the one-line TOOLS headline `_clip` ships | 24 | **no** |
| *(JSON structure around them)* | ~30 | **no** |
| the branch's full property specifications | +145 | yes |

`_as_union`'s `rest` branch carries **every property those tools own** — and it
must, because "a provider validating against this schema DROPS an undeclared key
silently, and four comments in `ACTION_SCHEMA` record what that cost". So a tool
that is declared and never offered still costs 94.

**Two trims were taken before reporting the number.** `caveats` was dropped from
the design outright: nothing in the harness consumes a caveat, and the rule this
project set for `escape` / `ask_user` / `critique` applies to it — *an action
type the harness cannot act on is worse than none.* And the TOOLS headline was
rewritten short, because `_clip` ships its FIRST SENTENCE on every turn the tool
is not offered. Together: 104 → 94.

### SO "A TOOL ONLY SOME PROFILES OFFER" IS MADE TRUE AT THE SCHEMA

`OFFER_FINISH_WITH_CLAIMS` (`LABRYNN_FINISH_WITH_CLAIMS`), **default off**.

Off, the withdrawal is total and happens in ONE place: the enum member, the two
properties, the TOOLS line and the `REQUIRED_ARGS` row go together, and
`_FINISH_ALIASES` is derived from the enum so the rewrite branch follows. The
measured preamble is **9,244 — the baseline, to the token** — and every ceiling
assertion in the suite holds.

**Both halves go together because they are one fact.** `_tool_catalogue` files a
line whose head is not a known tool under the tool ABOVE it, so withdrawing the
enum member alone would have handed this tool's headline to `summarise`: the
prompt would advertise a door the schema refuses. `REQUIRED_ARGS` had to follow
too, and `test_engine_discovery` caught that gap within the hour — an argument
contract for a tool the schema does not declare is a promise about a door that
is not there.

**The switch is the MEASUREMENT instrument, not caution.** Nothing in this
repository can yet say how often a declared binding is VALID, and the standing
rule is that a rate precedes a gate — 2-3 memorable failures is this system's
measured noise floor. Turn it on, collect `LoopResult.bindings`, report the
rate, and then argue about 94 tokens with a number in hand.

---

## 2. WHAT EACH VALIDATION CHECKS, AND WHICH EXISTING PREDICATE IT REUSES

Per cite, in `AgentLoop._declared_bindings`. **Every one reports; none blocks.**

| check | field | predicate reused |
|---|---|---|
| the ref resolves to a recorded observation | `refResolved` | `EvidenceLedger.by_ref` — the existing `supporting_ref` traversal, unchanged |
| **that one observation** carries the value | `grounded` | `antihallucination.text_carries` → `_is_grounded_number` over `_numbers_in` for a figure, `_printed_in` otherwise. **Both are the judge's own**: the first is what `check()` applies to an extracted figure at the precision it is written, the second is what `ref_of` uses to decide WHICH observation carries a word |
| what the cited observation is | `evidenceKind` + a note | `Evidence.can_ground` / `GROUNDING_KINDS` |
| the model's assertion, recorded as one | `slotDeclared` | — |
| the tier nothing can compute | `slotVerified` — **always None** | the `UNCHECKED` discipline from `objective.check`, copied not reinvented |
| the contract names a field this slot reaches | `slotInContract` | `objective._phrase_covered` — the LOOSER predicate, the one written for `order_value` / `Order Value` / `orderValue` |
| contract fields no cite reached | `uncitedContractFields` | same |
| a slot cited **and** listed unanswered | note | — (a contradiction inside one declaration) |
| the value never appears in the prose | note | `text_carries` again, asked of the answer |

`text_carries` is **one new public function in `antihallucination.py`** and the
only change to that file. It takes TEXT, not an `Evidence`, because the caller
asks it twice about two different things — does the cited observation carry
this, and does the ANSWER — and a second function for the second question is how
a citation starts meaning something slightly different from the prose attached
to it.

### THE THREE TIERS ARE PERSISTED SEPARATELY

`LoopResult.bindings`, serialised by `to_dict()["bindings"]`, settled at the ONE
return so every door — finished, uncertified, unanswerable, the ceiling, a spent
budget — files the same record. Computing it inside the finish branch would file
bindings for the answers that got past the gate and none for the answers that
did not, and a validity rate needs both halves of that population.

`None` where nothing was declared, which is a different fact from an empty
declaration — the same distinction `partial: None` already carries.

---

## 3. THE PROOF ON THE REAL `dabstep_2697` ARTIFACT

`backend/scripts/benchmarks/dabstep_2697_run.json`, with the run's own evidence
ledger rebuilt from the observations it recorded (`ref_id = step-{i}:{tool}`,
the space the loop stamps) and `WORKSPACE_ROOT` repointed at a tmpdir.

**First, the gate still says what it said**, re-judged on the rebuilt ledger:

```
answered : F:8666.42          gold: E:13.57       filed: complete / finished
gate     : safe=True certifiable=True confidence=1.0 claims_checked=1 blocking=0
verdict  : numeric '8666.42' -> grounded, measured, step-8:inspect_rows, blocks=False
re-judged: safe=True certifiable=True claims=1  ref=['step-8:inspect_rows']
```

**And the observation it points at, verbatim:**

```
sortedBy: total_fee
descending: true
columns[2]: aci,total_fee
rows[6]{aci,total_fee}:
  B,36665.5517   A,33009.3705   C,32471.29229999999
  D,12285.214800000002   E,9588.972999999998   F,8666.418300000001
```

Everything about `8666.42` is true. It is the smallest figure in a column the
run computed, read back by a grounding tool, at the precision the answer states
it. **It is a TOTAL where the question fixed a per-ACI fee, and the gate had no
way to say so.**

### THE SAME ANSWER, WITH THE BINDING DECLARED

```json
{"slot": "total_fee", "ref": "step-8:inspect_rows", "value": "8666.42",
 "refResolved": true, "evidenceKind": "replayed_derivation",
 "grounded": true, "slotDeclared": true, "slotVerified": null,
 "slotInContract": false, "notes": []}

"uncitedContractFields": ["Authorization Characteristics Indicator",
                          "merchant", "month"]
```

**One boolean became three reads, and they no longer agree.** `grounded` is
still true — the harness re-read step 8 and the figure is there. `slotVerified`
is `null`, stated rather than implied. And the run-level line says the contract
fixed a **merchant** and a **month** that no cite reached, on a question that
named both. The certification never covered the quantity; now the record says so
instead of leaving a reader to infer it.

### THE CHECK BITES, ON THE SAME ARTIFACT

| declared | result |
|---|---|
| gold `13.57` against `step-8:inspect_rows` | `grounded: false` — that observation does not carry it |
| `8666.42` against `step-7:run_python` | `grounded: false` — **the figure is in the ledger and not in the observation cited.** Step 7 WROTE `fraud_fee_totals.csv`; step 8 READ it back. A misaddressed ref is caught even though the same run measured the same number one step later |

That second row is the whole argument for citing ONE observation rather than the
ledger, and it is a failure mode a prose gate cannot have: `check()` asks
whether ANY grounding evidence carries the figure, so both of these pass it.

### AND THE FALSE NEGATIVE, REPORTED RATHER THAN HIDDEN

`slotInContract: false` above is **wrong**, and it is wrong by exactly the trap
named in advance. `objective._phrase_covered` falls back to words of at least
`_DISTINCTIVE_CHARS = 4`; `fee` and `aci` are three characters, so the
contract's `fee` cannot be reached from a slot called `total_fee`, and the
data's own `aci` cannot be reached from the question's "Authorization
Characteristics Indicator". **The diagnostic reads a real match as an absence,
on this artifact, today.**

It is reported and it changes nothing, because it is a diagnostic. **Had it been
wired to a veto it would have refused a correct answer for a three-letter column
name.** That is the case for "report, do not block", made on the artifact rather
than in the abstract. `objective.py` is read-only here and lowering that floor is
a tuning change needing its own measurement; it is left for whoever takes item 2.

---

## 4. THE DOUBLE-JUDGE DIFF

`antihallucination.py` was touched, so every judgement the gate suite makes was
made TWICE: the baseline module loaded from a **detached worktree at `f613b03`**
(the ledger-only commit; code identical to `83ee372`) with
`importlib.spec_from_file_location` into the SAME process, on the same text and
the same ledger OBJECT.

```
57 gate-touching test files + this round's own
1,766 paired judgements

field                 differing judgements
--------------------  --------------------
verdict                              0
reason                               0
supporting_ref                       0
unresolved                           0
blocks                               0
provenance                           0
safe                                 0
certifiable                          0
confidence                           0
claims_checked                       0
blocking_count                       0
summary                              0
verdict_count                        0
```

**Zero differences, in every field, including the two that moved last time.**
The change is one new function `check()` does not call. The bar was 1,190 paired
judgements with zero verdict-level differences; this is 1,764 with zero
differences of any kind. An answer with 248 grounded figures and 3 unsupported
spans keeps all 248 and all 3.

```
the suite those judgements came from:
    2 failed, 1,327 passed in 124 s
```

Both failures are `tests/test_integration_wiring.py`, and both fail identically
in the detached worktree at `f613b03` with none of this round's code in it.

---

## 5. `finish` IS UNCHANGED

Asserted mechanically in
`tests/test_a_declared_binding_is_not_a_verified_one.py`:

* `REQUIRED_ARGS["finish"] == ("answer",)` — unchanged;
* `finish` is still in `_ALWAYS_REACHABLE` and still in the enum;
* the `answer` property's description is byte-identical;
* with the switch off, `preamble_tokens` on the alpha fixture is **9,244** — the
  same number measured before the first edit.

Structurally the stricter door **is** `finish`: `_FINISH_ALIASES` rewrites it
before anything else looks at the action, so the grounding gate, the ten
adjudications, the rate clash, the reading clash and the anti-hallucination gate
all run on the code path they ran on yesterday. There is no second finish
branch, because a second place for those refusals to live is a second place for
them to drift.

**The downgrade of prose-only `finish` to uncertified is NOT in this round.** It
is verdict-moving and needs its own evidence.

---

## 6. GATE 2 — THE SECOND-DOMAIN PROOF

`tests/test_a_declared_binding_is_not_a_verified_one.py` — **28 tests, 14
behaviours, each asserted in both domains, green with the switch OFF and ON.**

**An oyster hatchery** (tanks, spat, running cost) and **a stained-glass studio**
(panels, lancets, metres of solder). No shared noun, no shared column name, no
shared unit. The failure shape is rebuilt in each: a sorted table, a figure that
is real, and a question whose answer is a different reading of the same column.

Both domains assert: a cite to the observation that carries the figure is
grounded · a figure present in the LEDGER but not in the CITED observation is
not · an unresolvable ref is reported and does not block · citing an observation
that grounds nothing is its own finding, kept apart from "your number is not
there" · `slotVerified` is never True · a grounded cite to a slot no contract
names stays grounded while `uncitedContractFields` names what was missed · no
contract gives `None` and not `False` · an abbreviation is not read as an
absence · a slot both cited and listed unanswered is reported · a value the
prose never states is reported · nothing declared is `None`.

---

## 7. THE HASH, ASSERTED RATHER THAN ASSUMED

`_IDENT_RE` caps an identifier at 48 characters and a sha256 is 64, so an answer
whose content is a digest returns `safe=True, claims_checked=0` — worse than a
refusal, because it looks like a pass. **The test asserts that hole directly**,
in both domains, and then asserts the declaration is not blind to it: a declared
`value` is never extracted from prose — it arrives as its own field, and
`_printed_in` has no upper bound. A wrong 64-character digest binds
`grounded: false`; the right one binds `grounded: true`.

This is why "can a `ref` or `value` be an identifier the extractor mangles" had
to be checked rather than reasoned about.

---

## 8. WHAT A DECLARED CITATION STILL CANNOT PROVE

1. **That the figure answers the question.** This is the point, and it is worth
   stating as the limit rather than the achievement. The binding moves "does
   this answer the slot" from an INFERENCE nobody could examine to an ASSERTION
   anybody can. An assertion is not a proof. `slotVerified` is `null` on every
   row this round produces.
2. **That the SLOT is the right slot.** `total_fee` and `fee` are different
   quantities, and on `dabstep_2697` that difference is the entire failure. A
   model that misnames the quantity it measured declares a binding that is
   internally consistent and externally wrong — grounded, coherent, and not the
   answer.
3. **That the run APPLIED the filters.** `uncitedContractFields` reports that no
   cite reached `merchant` or `month`. It cannot report that the merchant filter
   was applied and wrong, and `objective.check` already states why: this layer
   cannot see rows.
4. **That the aggregation is the one asked for.** `contract.aggregation` is
   recorded by nobody and consumed by nobody — item 18's input. On 2697 the
   contract says `minimum` over a per-ACI fee and the run reported a total, and
   **no check in this repository fires on that**, this one included.
5. **That a declaration is honest at all.** A model can cite a real ref and a
   real value and a plausible slot for an answer it reached some other way. What
   the harness gets is not honesty — it is a claim that can be checked, filed
   where a rate can be measured over it.
6. **A rate.** Nothing here says how often a declared binding is valid. That
   measurement is what the switch is for, and it is the next round's work, not
   this round's conclusion.

---

## 9. FILES

* `app/engines/agent_loop.py` — the enum member, two properties, the TOOLS line,
  `REQUIRED_ARGS`, `OFFER_FINISH_WITH_CLAIMS` and the one-place withdrawal,
  `_FINISH_ALIASES`, `_declared_bindings`, `LoopResult.bindings` + `to_dict`.
* `app/engines/antihallucination.py` — **one** new public function,
  `text_carries`. Nothing else. `check()` neither calls it nor is called by it.
* `tests/test_a_declared_binding_is_not_a_verified_one.py` — new, 28 tests.
* `tests/test_engine_discovery.py`, `tests/test_reachability.py` — one name each:
  `finish_with_claims` added to `CONTROL`, the existing class of *"loop control
  rather than capabilities: these end a turn, they do no work"*. Declared here
  because it is somebody else's guard: this is a class gaining a member that
  meets the definition already written above it, not an exemption being widened.
  Both guards still fire on a genuinely undispatched tool.

**Not touched:** `objective.py` and `run_graph.py` (read-only, consumed only),
and nothing in `context_engine.py`, `llm/`, `prompt_compiler.py`, `conclude.py`,
`partial_report.py`, `distill.py`, `capabilities.py`, `recovery.py`, `api/`,
`frontend/`, `scripts/`.

**Pre-existing red, attributed in a detached worktree at `f613b03`:**
`test_prompt_compression::test_every_schema_property_survives_compression`
(`KeyError: 'type'`), `test_reachability::test_no_new_engine_module_becomes_unreachable`
(`distill` imported by nothing), and two in `test_integration_wiring.py`. All
four fail identically at the pinned baseline.
