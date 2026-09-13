# Labrynn — the day we nearly dropped it

**2026-09-12.** Written after a full day of competitive research, market
reading, and one external benchmark. It records why the idea looked dead by
lunchtime, what changed, and why it is worth submitting to YC now — with an
MVP, and with nobody using it but us.

---

## 1. The morning: the idea looked taken

Labrynn began as a friction problem. Switching between Claude, GPT, a Jupyter
notebook and four other tools to answer one question about a dataset, and
wanting that to be one place instead of six.

Researching the field properly for the first time produced an uncomfortable
list. Every one of these is real, funded, and shipping:

| | batch | what they do |
|---|---|---|
| **Aemon** | YC W26 | Autonomous R&D. Give it a technical problem and a way to measure success; it generates and evolves thousands of approaches. Beat a DeepMind record on an NP-hard optimisation for under $10 of compute. |
| **Aster** | YC S26 | 1,000 research agents in parallel. World record on ProteinGym in 30 minutes; also took the record on Karpathy's NanoChat. |
| **Synthetic Sciences** | YC W26 | AI co-scientists running the full loop — literature, hypotheses, experiments, GPU jobs, LaTeX paper. |
| **Alkera** | YC S26 | Data engineering and data science agents. #1 on Berkeley's DataAgentBench. |
| **rekursiv.ai** | YC | "Autonomous systems of models that hypothesise, design experiments, run tests, interpret results." |
| **Discovered Materials** | YC S26 | AI scientists for semiconductor materials. $9M seed led by Lightspeed. |

And above them, the incumbents on the same shape: **Domino Data Lab** (an
FDA-qualified research system of record, running in pharma for a decade),
**Databricks** (Genie Agent Mode does research plans, hypotheses, iteration),
**Palantir Foundry**.

Read as a one-line description, Labrynn is indistinguishable from six of these.
*"Give it an objective, it investigates autonomously and returns results"*
describes all of them. That is a genuinely bad position, and it is worth
writing down plainly rather than talking past it.

---

## 2. The thing that changed everything

The competitors do not share one property that Labrynn does not have. They
share one **requirement** that Labrynn does not impose.

> **Every one of them needs a measurable objective.**

Aemon's own framing says it: a problem *and an eval*. Aster points at
ProteinGym and NanoChat — benchmarks with scores someone else already defined.
Synthetic Sciences optimises ML metrics. Discovered Materials verifies
candidates in a physics simulator.

Their loop is **propose → score → keep the best → repeat.** That is *search*,
and search needs a fitness function.

Labrynn's input is a dataset and a question. *"Is support-ticket volume
associated with churn?"* has no score to maximise, no candidate to rank, no
benchmark to climb.

Which produces a different verb:

| | they | Labrynn |
|---|---|---|
| needs | an eval function | a dataset and a question |
| does | generates candidates, ranks them | profiles, pre-registers, tests, gates |
| succeeds when | a number goes up | a claim is admissible |
| output | the best candidate found | a finding, **or a refusal** |

**They optimise. Labrynn adjudicates.**

And that is why none of them has built a verification layer, and why none of
them will: their loops run where the answer checks itself. A ProteinGym score
verifies itself. An optimisation result verifies itself. An evidence ledger
would be dead weight to them.

Labrynn operates in the case where **nothing checks the answer** — which is
most real analysis, and the only place where a gate is the product rather than
overhead.

This is not a midpoint between competitors. It is orthogonal to all of them.
That distinction matters commercially: a midpoint can be squeezed from both
sides, an orthogonal position cannot. Alkera moving "up" does not give it
epistemic verification — its safety is operational by design, about not
breaking a dbt model. Aemon moving "down" means abandoning the eval function
its entire loop depends on.

---

## 3. The second shift: local-first

Every company on that list is cloud-delivered. Domino deploys into a VPC.
Alkera lives in Snowflake and dbt. Aster runs a thousand parallel agents.
Synthetic Sciences dispatches GPU jobs to serverless compute.

Not one of them can credibly go local, and it is not a roadmap gap — it is
structural. **Databricks' revenue *is* compute on their platform. Snowflake
charges for storage and compute. Domino sells managed infrastructure.** A
local-first tool cannibalises all three. This is Adobe and Figma: Adobe did not
miss the browser, they could not afford to see it.

Three consequences follow, and they compound:

**Your data never leaves your machine.** The profiling, the transforms, the
statistics, the models — all of it runs on the laptop. Compare with the
incumbents, where the entire dataset lives in their infrastructure.

**With a local model, nothing leaves at all.** Not the data, not the column
names, not the question. In pharma, finance, legal and defence, that single
sentence gets past the objection that ends every cloud vendor's conversation.
Nobody on the list above can say it.

**Near-zero cost of goods.** Local compute plus a user-supplied model key means
no per-user cost floor. Every competitor prices above their compute bill. We
can price at $20 and keep nearly all of it — or go free and not bleed — and
they cannot follow us down without destroying their own margins.

This is the same pattern that made Cursor, Codex and Claude Code work: the
artifact stays where the work already is, and only reasoning goes out as text.
It has not been done for data, because data tooling has always lagged developer
tooling by a cycle, and because the people who own the data cannot build it.

---

## 4. Why the competition is no longer the argument against

Reframed, the list from section 1 stops being a threat and becomes evidence:

- **Six teams independently built the same loop**, each pointed at one domain.
  That is a market validating itself. If nobody were attempting this, that
  would be the worrying signal.
- **None of them competes for the same user.** They need customers who already
  have an eval function, a benchmark, or a simulator. That is a small, expert
  population. Anyone with a CSV and a question is not it.
- **Aemon's own name is the tell** — *Forward-Deployed* AI Research Engineer.
  That is Palantir's model: high touch, few customers, engineer-hours per
  account. Excellent business; not a distributed one.
- **The incumbents are structurally disqualified** from the local-first
  position, and the startups all chose cloud because parallel search demands
  it.

---

## 5. Why this is worth submitting now

**The position is unoccupied, and it is the constraint the market says is
binding.** Not our claim — the published numbers: 64% of organisations report
that hallucinated responses limit their trust in AI; only 8.4% say their data
is trustworthy enough for production AI; and *Nature*, this year, published
"Evaluating large language models for accuracy incentivizes hallucinations" —
the finding being that accuracy metrics reward models that guess over models
that abstain. That is Labrynn's entire thesis, independently published, in
2026.

**Refusal is something a foundation model cannot ship.** OpenAI cannot turn on
"sometimes I won't answer" globally. It is a product decision available to a
focused tool and to nobody else.

**The engine exists and is measured.** Not a deck. A working agent loop that
pre-registers hypotheses, tests them, refuses to certify conclusions the
evidence does not support, reports when its own false-discovery rate is
understated, and says when the plan diverged from what actually ran. Run today
against DABstep — a public benchmark we did not write, on financial data we had
never seen — and it returned a correct answer through grounded tools on the
first attempt.

**And the honest part: no users yet, except us.** That is the gap, it is named
here deliberately, and it is a two-week question rather than a six-month one.
Everything above is architecture and market structure — necessary, not
sufficient. The next artifact is not more code. It is five people who work with
files and have to defend a number to somebody else.

---

## The sentence

> **Labrynn investigates a question in your data, and every figure in the
> answer traces back to something it measured. When the evidence isn't there,
> it tells you — instead of writing a confident paragraph.**
>
> It runs on your machine. Your data never leaves it.

Internal north star: *the Claude Code of R&D* — one environment where the
question, the data, the experiments, the evidence and the pipeline all live and
persist. Useful for deciding what to build. Not the external pitch, because
naming a competitor as your own template invites the only question you cannot
answer.

We start with data-intensive analysis, where the whole loop is computational.
We earn the rest by owning the case nobody else can enter: **the one where you
cannot check the answer.**
