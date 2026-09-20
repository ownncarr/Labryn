# BUILD_CONTRACT.md — BUILDER-W10: Wave 3 item 5, Engine Output Contracts

**Code under test: `af057ec` (HEAD at the start of this round). Every test
measurement was taken in a detached worktree (`git worktree add --detach`,
removed after). No `git stash` / `checkout --` / `restore`, and no junction,
symlink or hardlink anywhere near `backend/.venv`, at any point.
`agent_loop.py`, `run_graph.py`, `antihallucination.py`, `capabilities.py`,
`recovery.py`, `app/llm/*`, `app/api/*`, `frontend/*` and `scripts/*` were READ
and never written.**

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Committed on its own, before `Declaration` existed, so the ordering is in
`git log` rather than asserted here. Not edited afterwards.)*

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"Your report shows me a verdict and a sentence. My reviewer asked two
> questions about it — what kind of evidence is that resting on, and which of my
> claims does it license — and the only way I could answer either was to open
> your source code and find out which engine wrote it."*

The workflow is any product whose outputs are assembled by a SECOND reader: a
report builder, a sufficiency gate, a run inspector, a router. A consumer that
has to know WHICH ENGINE produced an output in order to interpret it is not
composable — every new consumer grows the same per-engine switch, and the
switches drift. This codebase has already paid that bill twice in one file:
`run_health` and `run_graph` both read `gate["blocking"]`, a key the producer
has never emitted, in modules written a day apart.

**2. What does this still REFUSE?**

Five refusals, and the last two are the ones that matter most:

* **It refuses to DECLARE a claim kind the judge did not actually ground.** The
  declaration is MEASURED from `Conclusion.survives(ledger)` — the same
  `AntiHallucinationEngine.check` the model's own answer faces — and lists the
  kinds of the verdicts that came back GROUNDED. It is never an author's
  assertion of what an engine "should" support. An output whose statement is
  empty declares NO claim types, which is the honest answer and not a bug.
* **It refuses to declare an evidence type from a table keyed on its own name.**
  The kind comes from `ledger.by_ref(verdict.supporting_ref).kind` — the edge,
  traversed. A `ConclusionKind.STATISTICAL_TEST` whose statement was in fact
  grounded on a dataset profile declares `dataset_profile`, because that is what
  the judge cited.
* **It refuses to mint a single figure or a single sentence.** `Declaration`
  computes no prose. It reports `verdict` (already quoted from the producing
  engine) and `caveats` (already quoted) and adds nothing to either.
* **It refuses to carry a next recommended capability as a VALUE.** Two
  producers for that already exist at run level and a third would be the
  second-opinion defect this project keeps paying for. The field carries the
  ADDRESS of the producer that owns it, together with the accuracy that producer
  was measured at — a pointer a composer can follow, never an instruction it can
  obey.
* **It refuses to re-expose `answerable` per output.** `Sufficiency.answerable`
  stays where BUILDER-W9 put it: run level, and a VETO. `if not answerable:
  refuse` is supported; `if answerable: finish` is not, and republishing it as a
  positive per-output signal is exactly how that refusal would be undone. The
  field carries the address and the direction, not the bool.

**3. Would this exist if the model were better?**

Yes. Which claim kinds an output licenses is a joint property of the LEDGER and
the JUDGE, both of which the harness owns and neither of which the model can
see; a model asked to declare it would be grading its own homework against
evidence it only ever meets through its own summary of it. A better model writes
better prose and still cannot tell a reader whether the sentence it just wrote
rests on a dataset profile or on a statistical test. Both halves are harness,
and both REMOVE an LLM dependence rather than adding one.
