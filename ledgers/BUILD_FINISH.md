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
