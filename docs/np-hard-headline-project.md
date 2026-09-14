# The NP-hard project — parked until DABstep stabilises

Written 2026-09-14. Pick this up once DABstep gives a stable, repeatable number.

## The idea in one line

Do not try to SOLVE an NP-hard problem. Audit published SOLUTIONS to benchmark
instances, because verifying a solution is polynomial — that is what NP means —
and verification is precisely what Labrynn is built to do.

## Why the obvious framing is wrong

"Labrynn solves an NP-hard problem" is not a story. NP-hard problems are solved
daily by heuristics, and pointing Labrynn at TSPLIB makes it a wrapper around
Concorde: an existing solver does the work and Labrynn takes the credit. It is
also off-mission — Labrynn is not an optimiser and its differentiator is
grounded verification and principled refusal.

The asymmetry at the heart of NP is the opening:

    finding a Hamiltonian cycle   hard
    checking one                  a linear scan

Labrynn already does every step of the checking side: fetch the source, read
the document, recompute, and refuse when the numbers do not reconcile.

## The claim structure being audited

Optimisation papers assert "our method achieves objective value X on instance
Y". Reproducing that is hard. Checking it is not:

1. fetch instance Y from its public library
2. fetch the reported solution (or reconstruct it from the paper)
3. verify FEASIBILITY — capacities, time windows, degree constraints, clauses
4. recompute the OBJECTIVE and compare against X

Every step is mechanical, and step 3 is where errors hide.

## Why it would turn heads

* A found error is a story. "Automated system finds N unverifiable results in
  published optimisation literature" is a headline; "system solves a TSP
  instance" is not.
* It is falsifiable and cheap to re-check. Anyone can re-run the verification
  in seconds, which is what makes it credible rather than a claim about a claim.
* It is the same muscle as the three benchmarks already planned. CORE-bench is
  literally computational reproducibility, BLADE is analysis-decision
  justification, DABstep is grounded multi-step reasoning. This is that
  capability pointed at a domain where ground truth is mechanically checkable.

## Candidate libraries, cleanest verification first

| domain | why it fits |
| --- | --- |
| MIPLIB / SAT competition | instances and claimed values public; feasibility checking unambiguous |
| Vehicle routing (CVRP/VRPTW) | capacity and time-window violations trivially checkable; literature is enormous and messy |
| Graph colouring / Steiner tree (DIMACS) | decades of papers, some claimed bounds never independently confirmed |

## The honest risk

Most published values may check out. "We verified 200 results and they were
fine" is a much weaker story than a found error. SCOPE IT AS A PILOT on one
library before betting a launch on it — and decide in advance what a null
result gets published as, so the project has an honest exit either way.

## The alternative, if Labrynn should SOLVE rather than CHECK

Pick a problem where the hard part is constructing the instance correctly from
messy real data, not the search:

* Bayesian network structure learning (NP-hard)
* Maximum-parsimony phylogenetics (NP-hard)

Both have public datasets and published numbers to reproduce, and in both the
scientific value is in the methodology being right rather than raw search —
which is Labrynn's actual strength. Smaller headline than finding errors.

## Precondition before starting

DABstep stable and repeatable. As of writing, `match_rules` was ignored by
models six times in one session despite being named in the affordance block,
the tool description, and a measured note on the observation — and a 20B model
could not finish a two-condition fee calculation. A public benchmark push will
surface that class of thing at scale. The audit idea keeps; a weak public run
does not.
