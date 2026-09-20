# BUILD_RECOVERY — Wave 3 item 8, the Failure-to-Recovery Map

BUILDER-W7. Files changed: `app/engines/recovery.py`, `app/engines/capabilities.py`,
`tests/test_the_recovery_map_hands_over_the_fact.py`, this ledger.

> The ask: *provider error → reroute · invalid expression → rewrite transform op ·
> missing artifact → inspect registry · non-binary target → derive binary target ·
> not identified → report confounding, not no-effect.* **Table-driven, not ad hoc
> prompt advice.**

---

# GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written before `recovery.py` was opened for edit.

**1. Delete both benchmarks from the world. Would a real user have filed this bug?**

Yes, twice, and neither sentence needs a benchmark noun.

*The user who mistypes a filename.* They attach `callouts.csv`, ask about it by
last quarter's name, and the run spends its entire step budget on the filename.
The harness knows what is in that directory — it resolved the path against the
project root two frames earlier — and tells the model only what is absent. The
bug report is "it said the file wasn't there and never said what was".

*The user computing a duration.* Two timestamp columns, a question in minutes.
`derive` reads date columns as **float days** (`data_engine._as_days`, built to
close an eleven-orders-of-magnitude error on a real 275-row study file) and this
is stated nowhere the model can see at the moment it guesses. So it writes
`(resolved_at - dispatched_at).total_seconds() / 60`, gets
*"Attribute is not allowed in an expression"*, and has no way to learn that the
subtraction it already wrote was correct and needed `* 1440`. The bug report is
"it told me what I can't write and not what I should".

**2. What does this still REFUSE?**

Everything it refused before, and one thing more that is worth naming.

- **It still refuses the call.** `capability_unavailable` is still raised, the
  step still fails, `recovery.assess`'s futility guard still refuses the repeat.
  Only the message gains a fact. A run asking for a file in a genuinely empty
  directory gets the same refusal with nothing appended.
- **It still refuses to guess.** The harness names what IS in the directory; it
  never substitutes a file for the one that was asked for. `recovery.py`'s own
  header states the reason — *"a recovery engine that silently fixed calls would
  hide the model's confusion instead of correcting it, and the next turn would be
  planned on a false picture of what the tools accept"* — and that argument does
  not stop applying because the fix is mine.
- **It still refuses to execute the rewrite.** The rewritten expression is
  printed, not run. Same reason.
- **New refusal:** the rewriter emits nothing unless the rewritten expression
  parses AND contains no node outside `derive`'s own allow-list. A rewrite it
  cannot show to be inside the grammar is not offered, and the error is left
  exactly as it is today. Case: `(a - b).rolling(3).mean()` gets no suggestion.

**3. Would this exist if the model were better?**

Yes for the second half, no-and-that-is-the-point for the first.

A better model would list the directory itself — which is precisely why this is
harness and not prompt. BUILD_EVAL measured the strongest model of three quitting
in one honest step and the weakest repeating one byte-identical call until the
futility engine stopped it, and **neither reached the file that was there**. A fix
that only names a fact lifts both, and removes an LLM dependency rather than
adding one.

The day-vs-second unit of a date subtraction is not something a better model
could know: it is this repository's own private convention, chosen in `_as_days`
for a measured reason. Stating it is the harness telling the caller what the
harness did — the same sentence `agent_loop.py:5645-5670` already wrote for the
`run_python` lane: *"the side that wrote the file is the only one that knows
where it went, so telling the caller is its job, not the model's to infer."*

# GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

`tests/test_the_recovery_map_hands_over_the_fact.py` is parameterised over two
domains that share no noun, no column name and no unit, and neither is on the
used-domain list:

| | domain A | domain B |
|---|---|---|
| subject | a locksmith's callouts | a bakery's dough proofs |
| file present | `callouts.csv` | `proofs.csv` |
| file asked for | `callouts_q3.csv` | `proofs_archive.csv` |
| entity | `technician` | `baker` |
| grouping | `lock_type` | `dough_style` |
| the two timestamps | `dispatched_at` / `resolved_at` | `mixed_at` / `baked_at` |
| the quantity | `hardware_cost` | `flour_grams` |

**A row that passes in one and fails in the other has learned a domain, not an
operation.**

---

*(results below — filled in after the build)*
