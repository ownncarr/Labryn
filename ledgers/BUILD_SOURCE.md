# BUILD — SOURCE (agent_loop.py)

Seat: AGENT 2, HARNESS ARCHITECT. Charter: SOURCE.
Start commit: `2ff5512`. Files owned: `backend/app/engines/agent_loop.py`,
tests this seat creates, this ledger.

---

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

**Q1. Does un-clipping a step's arguments cost prompt budget?**
If `Step.to_dict()` reaches any prompt path, reproducibility would be bought
with the 36 tokens of headroom under `ALPHA_RUN_CEILING`, which cannot pay for
it, and the right answer would be to refuse this build.
*Predicted:* no — the only in-engine consumer is `LoopResult.to_dict`, and every
client route drops `args` (`workflows.client_step` strips `_CODE_ARG_KEYS`;
`projects.redact_step` allow-lists `_INVESTIGATION_STEP_FIELDS`, which has no
`agentAction` at all). This must be pinned by a TEST, not by a grep, because a
grep goes stale and a test does not.

**Q2. What ceiling makes a persisted step reproducible without making a row
bigger than the record already accepts?**
*Predicted:* the repository's own existing answer for the same artifact.
`replay.Procedure.as_meta()` already clips the procedure SOURCE at 4,000
characters. And the persisted row already carries an UNCAPPED `observation` —
measured on the live corpus, max step payload 444,423 characters — so any
argument ceiling below that is strictly cheaper than what the record tolerates
today. Adding a second number for the same artifact would be the third spelling
problem this repo has been bitten by nine times.

**Q3. Was the registered-mismatch refusal RE-ORDERED, or was it BLINDED?**
The brief calls it an ordering regression. If the preflight still runs before
the fit, "restore the ordering" is the wrong repair: it would move code that is
already in the right place and leave the real fault alive.
*Predicted:* blinded, not re-ordered. `0d6a76e` added a `target` filter to
`_lookup_registration`, and one of that helper's two callers exists precisely to
detect a TARGET MISMATCH — so the filter can only ever hand it a registration
whose target already matches, and the mismatch branch became unreachable for
every registration that names its feature.

---

## GATE 2 — THE TWO DOMAINS

Invented here, grepped `-riw` against `ledgers/` AND `backend/tests/`, both zero.

* **GRAIN STORAGE** — `granary_id`, `granary_moisture_pct`, `thresher_hours`,
  `granary_loss_flag`
* **LOBSTER FISHERY** — `creel_id`, `lobster_landed_kg`,
  `creel_immersion_hours`, `berried`

No word is shared between them. (`silo_id`, `spoiled`, `soak_hours` and
`spoilage` were the first picks and were DROPPED after the grep found them
already spent — 2, 3, 7 and 5 files respectively.)
