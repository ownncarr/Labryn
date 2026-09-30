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

---

## JOB 1 — THE 400-CHARACTER CLIP

### THE MEASUREMENT

Live corpus at `%LOCALAPPDATA%\Labrynn\state\labrynn.db`, opened `mode=ro`.
Counts before and after identical and matching the brief: 274 projects / 291
runs / 426 steps / 557 messages / 4,004 run_nodes.

Read straight out of `steps.payload -> agentAction.args`:

    run_python steps carrying a `code` argument       69
    ... ending in the truncation ellipsis             54   (78%)
    length histogram, 100-char buckets      100:13  200:1  300:1  400:54
    the only other clipped argument     write_file `content`   1

Flat against the cap. The histogram IS the finding: nothing sits between 500
and the ceiling because there is no ceiling above 400 — every script longer
than 400 characters is recorded as the same 400 characters. 78% of all analysis
code this system has ever run is unreproducible from its own record.

### WHAT A PERSISTED STEP LOOKS LIKE

BEFORE — a REAL corpus row, `agentAction.args.code`, 401 characters, its last
bytes:

    ... the single column into multiple columns by tab
    cols = raw.iloc[:,0].str.split('	', expand=True)
    cols.columns = ['consignment_id','dwell_hours','ambient_c','sp…

The cut lands INSIDE a string literal, mid-token, so this is not merely
incomplete — it cannot be parsed, diffed or re-run in any partial form. That
step's real script was 1,064 characters.

AFTER — the whole 1,064, byte-identical to what the sandbox ran. Past 4,000 it
is still clipped and still carries the ellipsis.

### THE TRUE LENGTHS, RECOVERED — AND THE EXACT PRICE

`store.agent_step_record` writes the untruncated source beside the clipped copy
as `codeSnippet`, so the real distribution IS measurable on this corpus:

    run_python source length, characters
        n 69    min 102    median 807    mean 876    p90 1,614    max 4,949
        over 4,000:  1 of 69

So 4,000 keeps **68 of 69** scripts this system has ever run whole, and the one
it does not is the outlier at 4,949. The cost is not a bound, it is a count:
raising the clip from 400 to 4,000 adds **35,357 characters** across the entire
corpus — 35 KB on a 20.8 MB database, **0.17%**.

### WHAT WAS ACTUALLY LOST, STATED PRECISELY

`codeSnippet` means the source was not gone from the DATABASE. It was gone from
`agentAction.args`, which is what `handoff`, `run_ledger`, `partial_report`, a
replay and every future reader of a step read — and only `api/pipelines.py`
knows the `codeSnippet` column exists. The defect is therefore exactly the one
this round keeps finding: the fact was recorded, served to one surface, and the
readers who needed it were never told.

### THE CEILING: 4,000, AND ITS PRICE

Not a new number. `replay.Procedure.as_meta()` already clips the procedure
SOURCE at exactly 4,000 when it travels with the evidence, so this is the
repository's own existing answer for this artifact rather than a third opinion
about it. `api/pipelines._agent_step` independently measured the requirement:
*"real agent source is 1–3 KB"*. 4,000 covers that with room, and still stops a
model that pastes a dataset inline from becoming the row.

Priced against `steps` rows, measured on the same corpus:

    step payload, characters       median 2,748   mean 13,156   max 444,423

The row ALREADY writes an uncapped `observation` — twice, as `stdout` and
inside `agentAction` — which is what the 444,423 is. So an argument ceiling of
4,000 is strictly cheaper than what the record already tolerates, and the clip
was never what protected row size. The measured cost of the raise across the
whole corpus is 35 KB, 0.17% — see the recovered length distribution above.

Prompt cost: **zero**, and pinned by execution rather than by a grep.
`test_no_prompt_pays_for_the_widened_record` replaces `Step.to_dict` with a
function that raises and then drives a real `_next_action`; a caller appearing
on the prompt path fails it. The alpha preamble is asserted at EQUALITY, 9,244.

### WHY IT STAYED, AND WHY NOBODY NOTICED

Two consumers had already worked around it, each for itself:

* `_promote_to_pipeline` passes `s.args` rather than `s.to_dict()` — *"a
  pipeline saved from truncated source is a pipeline of syntax errors"*;
* `api/pipelines._agent_step` recovers the source from `codeSnippet`, which
  `store.agent_step_record` writes in full beside the truncated copy.

Two compensators, one per consumer that noticed. Every other reader of
`agentAction.args` — the persisted row itself, `handoff`, `run_ledger`,
`partial_report`, a replay — kept the 400 characters. Fixed once, at
`Step.to_dict`, so the compensators are now belt and braces rather than the
only copy.

### AND IT WIDENS NO CLIENT SURFACE

Asserted, not assumed, because a deny-list is how `agentAction.args.code`
leaked the first time: `workflows.client_step` strips `_CODE_ARG_KEYS` from
both step shapes, and `projects.redact_step` allow-lists
`_INVESTIGATION_STEP_FIELDS`, which contains no `agentAction` at all.
`test_the_widened_record_still_reaches_no_client` runs a 1.4 KB script through
both serialisers and checks neither its head nor its tail comes out.

---

## JOB 2 — IT WAS NOT RE-ORDERED. THE GUARD WAS BLINDED.

The brief calls this an ordering regression and Q3 asked whether that is what
it is. It is not, and the distinction changes the repair.

The preflight never moved. `_registered_test_mismatch` still sits above the fit
in the `test_hypothesis` branch, exactly where `262edac` put it. What `0d6a76e`
changed is `_lookup_registration`, which grew a `target` filter:

    -        if direct:
    +        if direct and (not target or not direct.get("target")
    +                       or str(direct.get("target")) == target):
                 return direct

That is RIGHT for the helper's other caller (`_record_test`, line ~8892), which
asks *"which registration is this test adjudicating"*. It is wrong for the
preflight, whose entire job is to catch a test whose target CONTRADICTS the
registration — a lookup filtered by target can only ever return a registration
whose target already matches, so the mismatch branch became unreachable for
every registration that names its feature.

Measured at `2ff5512`, executed rather than reasoned, with
`tickets -> churn_binary` registered and `tickets -> churn` tested:

    _lookup_registration("tickets", target="churn")   -> None
    _lookup_registration("tickets")                   -> the churn_binary one
    _registered_test_mismatch(None, ...)              -> ""     (no refusal)
    then the fit ran, and failed on collinear controls -> ExecutionFailed

`0d6a76e` added no test for the lookup change — it touched
`test_a_chart_names_the_bytes_it_was_drawn_from.py` and
`test_action_repair_generalises.py` only — so nothing caught it.

**`_normalise_action_args` is NOT the cause.** It was the named suspect and it
is exonerated by construction: it is called from the run loop at line ~5820,
and the failing test calls `loop._execute(...)` directly, so it never runs.

### THE DECISION: RESTORE THE REFUSAL, KEEP THE CAPABILITY

Not by reverting the filter — `0d6a76e` built it so one feature could carry two
registrations, and that is a real capability with a real caller. One ordered
fallback at the preflight call site instead:

        self._lookup_registration(feature, target=target)
        or self._lookup_registration(feature)

An exact target match still wins, so a project holding `feature -> A` and
`feature -> B` tests either without a refusal; when there is no exact match the
guard sees the feature's registration again and refuses, which is the `8e9cd4e`
behaviour. The verdict path's lookup is untouched.

The reason the ordering matters is the one the finish gate already documents:
*"a run with two problems heard about one. It then fixed exactly that one and
shipped the other."* Here both calls were refused either way — `ok` never
moved, `tests_run` stayed empty, the safety property always held. What moved
was WHICH sentence the model was handed, and a model can only fix what it is
told about. Told about the collinear control, it fixes the control and goes on
measuring an outcome it never registered.

---

## MUTATION TESTS — five, each killing only what it should

| mutant | tests killed |
|---|---|
| `_ARG_CEILING = 400` | 4 — both `keeps_the_whole_script`, both `same_source_the_promoter_gets` |
| the ellipsis dropped from the clip | 2 — both `still_clipped_and_still_says_so` |
| `_next_action` made to call `Step.to_dict` | 1 — `no_prompt_pays_for_the_widened_record` |
| the preflight fallback removed (`0d6a76e` behaviour) | 5 — 4 of mine + the user's `test_a_registered_target_mismatch_is_refused_before_testing` |
| the fallback ORDER reversed | 2 — both `exact_target_match_still_wins`, failing on my own assertion message |

`agent_loop.py` restored byte-identical after each (`diff -q`, verified).

---

## GATE 3 — DID THE THREE QUESTIONS PREDICT THE BUILD?

**Q1 — yes, and the pin changed shape.** `Step.to_dict` reaches no prompt; the
predicted route (`LoopResult.to_dict` only) held. What the question added was
insisting on a TEST rather than a grep, and that produced
`test_no_prompt_pays_for_the_widened_record`, which is the only artifact here
that will still be true in six months.

**Q2 — yes, and it found the number instead of choosing one.** Asking "what does
this repo already say" turned up `replay.Procedure.as_meta`'s 4,000 and
`_agent_step`'s independent "1–3 KB" measurement, so no new constant had to be
argued for. The half the question did not predict is the pricing fact that
settled it: the row already writes an UNCAPPED observation, so the clip was
never protecting anything.

**Q3 — yes, and it is why this seat did not ship the wrong repair.** The brief's
framing ("restore the ordering") would have moved code that is already in the
right place and left `_lookup_registration` blinded for every caller added
later. The question forced the check, and the check said the preflight never
moved.

---

## WHAT THIS SEAT REFUSED

* **Reverting `0d6a76e`'s target filter.** It has a correct caller. The fault
  was one call site borrowing a question it does not ask.
* **A second ceiling constant.** `replay` already holds 4,000 for this artifact.
* **A per-key ceiling** (`code`/`content` wide, everything else narrow). The
  measurement says only those two keys ever approach the cap; a key list would
  be a second vocabulary to keep in step with `_CODE_ARG_KEYS` and would
  silently re-truncate the next long argument anyone adds.
* **Removing the clip entirely.** The ellipsis is the record's honesty about
  its own limit; a record that stops mid-source without saying so is the defect.

---

## THREE COMMENTS IN OTHER SEATS' FILES NOW NAME A STALE NUMBER

Prose only -- nothing behavioural, so no `xfail` handover is owed. Each says
"400" where the ceiling is now `agent_loop._ARG_CEILING` (4,000). The sentence
around each stays TRUE; only the figure is out of date:

* `backend/app/api/pipelines.py:475` -- *"truncates every string argument at 400
  characters ... ANY sandbox step with more than 400 characters of source"*. The
  `codeSnippet` recovery it describes still works and should stay.
* `backend/app/api/runs.py:42` -- *"arguments at 400 characters a value"*.
* `backend/app/api/workflows.py:54` -- *"the same source, truncated to 400
  chars -- went out on every path"*. This one describes a LEAK THAT IS CLOSED;
  the allow-lists it goes on to name are what
  `test_the_widened_record_still_reaches_no_client` now pins from this side.

One more, in a test module this seat does not own:
`backend/tests/test_the_run_states_the_analysis_it_ran.py:352` --
*"`Step.to_dict` cuts an argument at 400 chars"*. The test itself builds its own
ellipsis-terminated string and does not depend on the number, so it stays green.

The bypass comment inside `agent_loop.py` -- the one that diagnosed this -- was
rewritten in this commit rather than left to outrun its code.
