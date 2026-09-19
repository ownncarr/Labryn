# THE TWO-AGENT LOOP

Given by the user, 2026-09-19. **This supersedes the nine-agent council.** The
council produced real findings and one honest negative result; it also drifted,
because nine seats with overlapping remits kept re-deriving each other's work and
the coordinator became the bottleneck and the largest single source of error.

Two agents. Hard separation of evidence from architecture.

---

## AGENT A — FIELD SCIENTIST / EVIDENCE COLLECTOR

Runs random benchmarks, messy user tasks, paper-reproduction tasks, adversarial
prompts, real research workflows.

**Treats benchmarks as SYMPTOM GENERATORS, not targets.**

Captures exact traces: objective, task, step number, tool chosen, args,
observation, files written/read, memory/state used, gate verdict, recovery
behaviour, stop reason, token/call cost.

Classifies every failure by LAYER:
`LLM adapter` · `planner` · `tool schema` · `engine capability` · `recovery` ·
`persistence` · `grounding` · `verification` · `UX/error message` ·
`architecture bloat`

Outputs ONLY evidence: what broke, where, why it matters for a real user, and
the smallest reproducible failure shape.

**Never proposes expected-answer patches. Never optimises for one benchmark item.**

## AGENT B — HARNESS ARCHITECT / GENERALIZER

Converts A's trace into a general product invariant. Asks: what real user
workflow fails the same way; is this deterministic enough to leave the prompt;
existing engine, new engine, or no engine; does this improve Labrynn without the
benchmark; does this reduce LLM dependence.

Chooses ONE architectural action: patch engine · add deterministic engine ·
remove dead engine · merge duplicates · split mixed-concern engine · move logic
from prompt to harness · fix tool schema/reachability · add persistence/replay
contract · add model-agnostic adapter contract.

**Synthetic regression tests with small fake data — never benchmark fixtures.**
Persistence/replay tests when durable research state is involved. Fixes the root
cause at the engine/harness boundary.

---

## ANTI-OVERFITTING — HARD GATES

- No benchmark ids, dataset names, expected answers, column names or
  task-specific constants.
- Synthetic tests over benchmark fixtures.
- Patch capabilities, contracts, validation, recovery, grounding, replay,
  persistence — **not final answers**.
- A fix must explain a likely REAL USER failure.
- A fix must improve Labrynn even if the benchmark disappears.
- **Longer prompts + no smarter harness = REJECT.**
- **Depends on one LLM behaving nicely = REJECT.**
- **Benchmark passes through narrow logic = REJECT.**

## ARCHITECTURE RULES

- Deterministic logic belongs in engines, not prompts.
- Repeated workflow friction = missing capability or bad reachability.
- Two engines sharing concepts = extract a shared contract.
- An engine that only wraps another = merge or delete.
- An engine mixing transformation, statistics, persistence and answer validation
  = split.
- A tool that works but cannot be found = schema, affordance or reachability bug.
- A run that succeeds but cannot be replayed = persistence incomplete.
- Evidence that cannot be cited = grounding incomplete.
- A failure that repeats after correction = recovery incomplete.

## ENGINE LIFECYCLE

**Add** when Labrynn repeatedly needs deterministic ownership (paper
reproduction, rule matching, statistical adjudication, experiment replay,
hypothesis testing, benchmark-independent verification). **Patch** when the
concept is right and the contract is weak. **Split** on mixed responsibilities.
**Merge** when two produce the same evidence type. **Remove** when it is prompt
decoration, duplicate, unreachable or unused. **Promote** when the code exists
and the agent loop cannot reach it.

## THE LOOP

1. A runs a benchmark / user / research task
2. A records the trace, classifies the layer
3. A extracts the smallest failing behaviour
4. B rewrites it as a general invariant
5. B decides patch / add / remove / split / merge / move
6. B writes the synthetic regression test
7. B adds a persistence/replay test if durable state is involved
8. B fixes the root cause
9. A reruns the original as a SMOKE TEST
10. A runs at least one real-user-style scenario
11. B rejects the fix if benchmark-specific or bloating
12. Accept only if Labrynn is more deterministic, persistent, grounded,
    replayable and LLM-agnostic

---

## WHAT THE COUNCIL LEARNED THAT THIS LOOP INHERITS

Five orders, each written after we committed the defect it describes:

2. **The comment is the specification — verify it.** In this codebase the prose
   is usually right and the code drifted. Prefer execution over reading.
3. **Cite the producer, not the peer.** A figure quoted from another agent is
   hearsay. The ledger became the fastest-drifting copy of a constant in the
   project.
4. **A measurement names the code it ran** — a commit, or "working tree". Three
   agents once verified a capability by executing one agent's uncommitted edit.
5. **643 MB of gitignored state lives in `backend/`** and no diff shows it. Scope
   every grep.

**And the measurement that governs step 9, which matters more than all of them:**

```
tasks correct on one run and wrong on another : 3/10
median step-count spread within a task        : 47%
runs PER TASK to detect a +10pp change        : ~400
```

**Three tasks is the noise floor.** Step 9 is a SMOKE TEST — it can show a fix
crashed, never that it helped. Agent A may not claim an improvement from a
re-run, and Agent B may not accept a fix because a re-run passed. The only
admissible evidence for a fix is the invariant it establishes.

---

# THE GENERALIZATION GATE — mechanical, because judgement has failed here

User instruction, restated as a standing gate: **keep everything generalized; do
not overfit Labrynn.** Agreeing with that is worth nothing. These are the checks.

## THE HOLE IN A TWO-AGENT LOOP, NAMED

Step 11 says *"B rejects the fix if benchmark-specific"*. **B is also the
builder.** That is reviewer-who-builds — the exact conflict MASTER removed from
the nine-agent council by separating ADVERSARY from every seat that wrote code.

So the veto falls to MASTER, and **MASTER has been wrong seven times this
session, every one by relaying a claim instead of running it.** A veto that
depends on MASTER's judgement is the weakest link in this loop.

**Therefore the gate is mechanical wherever it can be, and where it cannot be,
it is a question B must answer IN WRITING BEFORE building.**

## GATE 1 — THE VOCABULARY SCAN (mechanical, runs in CI)

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`. Extended today, ahead
of A's BLADE work rather than after it: +7 tokens (`panda_nuts`, `amtl`, the
four `fertility` schema names, `yearsmarried`). **Still green.**

**What it deliberately does NOT ban, and why that matters:** BLADE's other
datasets are ordinary English — boxes, fish, reading, soccer, mortgage, affairs,
toy, hurricane. A tariff engine may legitimately say "boxes". **Banning a general
noun makes the guard fire on correct code, and a guard that cries wolf is deleted
by the next person it annoys.** The test is whether a general codebase could hold
the token, not whether a benchmark happens to use it.

**What it CANNOT see, stated so nobody trusts it too far:** a fitted threshold, a
special-cased branch, a benchmark-shaped default, or a capability built only
because a benchmark demanded it. Those need Gates 2 and 3.

## GATE 2 — THE SECOND-DOMAIN TEST (mechanical, and it is the real one)

**Every capability B builds ships with a test in a second domain that shares no
vocabulary with the first.** Same semantics, different nouns.

**Pass on one and fail on the other means it learned a domain, not an
operation.** This is the only structural proof of generality available, and it is
cheap: the last two builds both did it unprompted — an ACL grant table beside a
rules table, and an HR export beside a sales export.

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

B writes these in `ARCH.md` before building, not after:

1. **Delete both benchmarks from the world. Would a real user have filed this
   bug?** Name the user and the workflow. If the only sentence available contains
   a benchmark's noun, the capability is that benchmark's.
2. **What does this still REFUSE?** Any relaxation names what it still refuses
   and shows the case. A gate that no longer refuses anything has not been
   improved, it has been removed.
3. **Would this exist if the model were better?** If yes, it is harness. If no,
   it is a prompt wearing a function's clothes.

## THE RULE THAT OUTRANKS ALL THREE

**Frequency, measured, before capability.** The council came within one round of
building a derivation engine for a class that measurement put at **zero
occurrences in 273 runs**, whose flagship case Labrynn had already solved four
days earlier. B invoked this himself last round and declined a build on it.

**A capability justified by 2-3 memorable failures is a benchmark-specific fix,
because 2-3 tasks is this system's measured noise floor.** Ten tasks flip three
of them on identical code. Nothing below that threshold is evidence of anything.
