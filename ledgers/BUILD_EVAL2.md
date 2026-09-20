# BUILD_EVAL2 — Wave 4 item 20, and why Wave 5 item 7 was not run

BUILDER-Y2. **Wave 4 item 20 (Harness Eval Upgrade)** — score groundedness,
answer relevance, recovery use, router obedience and duplicate-thrash rate, not
only correctness. It extends `BUILD_EVAL.md`'s instrument
(`scripts/benchmarks/harness_eval.py`); it does not replace it.

**Wave 5 item 7 was NOT run, and that is the finding it is owed.** Item 7 asks
whether compact/single-tool prompt profiles narrow the weak-vs-strong spread.
**The profiles do not exist.** BUILDER-Y1 is building Wave 5 items 1, 2, 5 and
6 in this same round, and `prompt_compiler` is still not wired into
`_next_action` — `ROADMAP.md` says so in its own words: *"`prompt_compiler` is
not wired in. `_next_action` still builds the prompt from inline strings; the
compiler proves byte-identity against it and nothing calls it."* A comparison
run today would compare `full_harness` against `full_harness`.

Writing my own profiles to have something to compare would have been **the
second description of a profile** — this project's dominant defect class, found
at least nine times in two days. So item 7 gets an instrument and a stated
precondition list, and no numbers it has not earned.

---

# GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written first, per `LOOP.md`. The code came after; `git log` orders them.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and there are two users, neither of whom needs a benchmark noun.

**The first is the operator who has to decide whether a change was worth it.**
`BUILD_EVAL.md` ships one number that decides everything — `correct` — and its
own measurement says that number **cannot see a change smaller than 2.2 tasks**
at the sample anyone can afford. It then names the columns that *can* move at
n=3 and they are all counts of steps. So the operator's actual question —
*"this release changed something; did it change anything I care about?"* —
is answerable today only for tool-call volume. Everything the product claims to
be about (is the answer traceable, is it about what I asked, did the harness
help when a call failed, did the run go where the harness pointed, did it redo
work) is unmeasured.

**The second is the person who has to trust one answer.** `correct` is
exact-value agreement. A run that reaches the right number by thrashing 36
steps and restating the question scores identically to one that measures it in
three and cites the step. `BUILD_EVAL.md` FINDING 1 is exactly that user being
misled: `certified` came out **12% for the weakest model and 0% for the middle
one**, inverted against correctness, because a sentence that quotes one noun
from the question certifies. A single boolean cannot separate those two runs.
Five metrics along five axes can, and the reason they are five and not one is
that they disagree — which is the whole content of FINDING 1.

Neither sentence contains a benchmark's noun. Both describe an operator of a
research harness with a fixed budget and a choice of models.

## 2. What does this still REFUSE?

Six refusals, each with its case. This is an instrument, so every refusal is a
number it declines to print.

- **It refuses to report a delta on a metric whose own noise it has not
  measured.** Not the correctness band inherited from somewhere else — *that
  metric's* noise, measured over repeats of identical cells. A metric with no
  measured floor prints its reading and the literal token
  `NOISE UNMEASURED - no delta admissible`. Case: groundedness over the 17
  artifacts on disk today. There are no repeated cells among them, so the
  reading is printed and the delta is refused.
- **It refuses to let an absent key read as a zero.** This is the defect that
  produced this build (see THE WRITER). Every one of the five metrics returns
  `None` when its producer did not reach the artifact, and `None` never
  averages, never sums and never prints as `0.0`.
- **It refuses to invent a second notion of any of the five.** Groundedness is
  the gate's own verdict list. Relevance is `objective.check`. Recovery is
  `recovery.RECOVERY_MAP`'s triggers. Obedience is `LoopResult.route_log`
  against the steps. Thrash is byte-identical `(tool, args)`, which is
  `BUILD_READPATH.md`'s definition and `_repeat_of_an_earlier_step`'s key. Not
  one of the five is defined here.
- **It refuses to fold `UNCHECKED` into satisfied.** `objective.py` states this
  as its own first-class rule and the relevance metric obeys it: the
  denominator is checked slots, and `aggregation` — UNCHECKED by design — is
  never in it. A contract whose unexaminable slots came back green is
  decoration.
- **It refuses to score a rate over an empty denominator.** A run that never
  failed has no recovery rate; a run offered no route has no obedience rate.
  `n/a`, never 100%. `BUILD_EVAL.md` set this rule for the recovery column and
  it binds all five.
- **It refuses to report a profile comparison that was not run.** Stated here
  because it is the live temptation this round, and the table it would have
  filled is printed empty with its preconditions instead.

## 3. Would this exist if the model were better?

Yes, and more so. Four of the five metrics are about **what the harness did**,
not what the model said: recovery use asks whether the harness's own fact was
supplied and acted on, router obedience asks whether the harness's own route
was followed, thrash asks whether the harness let the run redo answered work,
groundedness asks what the harness's own gate concluded. A perfect model would
make the *correctness* column a constant and leave all five of these exactly as
informative — they would then be the only thing left that could distinguish two
versions of the harness.

It is harness, not prompt, and it is the one thing that can never be a prompt
wearing a function's clothes: **it never speaks to the model at all.** The only
model call anywhere in this build is `objective.parse`, and that is a call the
product already makes for its own reasons, invoked as a consumer.
