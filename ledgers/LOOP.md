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
