# BUILD_DISCLOSE — the fact dies at the verdict boundary

AGENT 2 (harness architect), charter DISCLOSE, 2026-09-25.
Files owned: `app/api/projects.py`, `app/engines/converse.py`,
`app/engines/antihallucination.py`, my own tests, this ledger.
Base HEAD **`671defa`**.

**§G3 is GATE 3 and it is committed BEFORE any code**, per the shared brief.
Everything below the `THE BUILD` rule was written after.

---

## G3.0 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**Q1. Are the two refusals the same BYTES today — or is one of them simply
ABSENT?** The charter's hypothesis says *"I can't verify this" is
indistinguishable from "I can't do this"*. That is a claim about two composed
strings. If the "could not certify" sentence already exists and already differs,
this build is refused with the bytes as the refusal. If it exists and is
identical, the build is a wording change. **If it does not exist at all, the
build is to create the missing half — and the answer must be stated as bytes,
not as a description.**

**Q2. Does anything read the typed channel?** The chat route already returns
`parts: [{kind, text}]` *"so a client can render a refusal as a refusal instead
of parsing it out of a paragraph"*. If no client reads it, adding a part kind
ships an inert channel — the eight-times failure. So: what makes the new fact
reachable, given that the only possible renderer is in `frontend/`, which this
seat does not own?

**Q3. Does the disclosure fire on the 94.8% population, and stay SILENT where
the reader is already told?** The measured blind spot is that 94.8% of runs
resolve no evidence ref and a bare categorical answer produces ZERO claims — so
a disclosure keyed on claims existing would almost never fire. The inverse
failure is equally real and my own previous ledger names it: *"a note that
always fires is noise."* Both have to be measured, on the same corpus.

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

Yes, and the sentence carries no benchmark noun:

> *"It answered my question about my spreadsheet with a number. There was no
> badge, no warning, nothing. Later I found out it had never opened the file —
> the number was invented. It looks exactly the same as the answers it gets
> right."*

The workflow is any product that answers a question about an attached file and
also verifies its own answers. A reader who is shown nothing concludes nothing
was wrong. Silence is the most expensive verdict this product can emit, because
it is the same verdict as success.

## G3.2 — What does this still REFUSE?

* It refuses to **change any verdict.** No `certifiable`, `safe`, `vacuous`,
  `blocking`, `confidence`, `summary` or `ClaimVerdict` moves. The diff to
  `antihallucination.py` must be checkable as zero lines.
* It refuses to **ask the model to classify its own failure.** Headroom is 36
  tokens and a prompt-only fix is forbidden where deterministic logic exists.
* It refuses to **add a fourth carrier.** `parts`, `gate` and `understanding`
  already hold every input; what is missing is a stated precedence and one
  reader of it.
* It refuses to **wire a renderer.** `frontend/` is not this seat's.
* It refuses to **fire on a turn that is already disclosed** (Q3's second half).

## G3.3 — Would this exist if the model were better?

**No.** A better model writes a better answer; whether the harness could check
that answer against a recorded measurement is a property of the HARNESS's
record, not of the answer. The three states this build separates —
the harness never got there / the harness answered and nothing could check it /
the harness answered and a measurement traced — are three facts about what the
run RECORDED. No model has access to them, and asking one to report them is
asking it to certify itself.

## G3.4 — GATE 2: two domains, invented here, grepped before the code

Neither noun set occurs in `ledgers/`, `backend/app/` or `backend/tests/`.
Counts taken at `671defa`, before this file existed:

    blank_id 0 · bitting_code 0 · pin_stack 0 · shear_line_um 0 ·
    ward_clearance_um 0 · keybench 0
    stake_id 0 · permafrost_zone 0 · thaw_depth_cm 0 · frost_heave_mm 0 ·
    augering_minutes 0 · thawsite 0

**REJECTED AS SPENT, having grepped non-zero in `ledgers/`:** `puppet`(14),
`funicular`(7), `saltpan`(7), `locksmith`(8), `borehole`(3), `marionette`(2),
`haul_rope`(2), `string_tension`(1), `probe_id`(1 ledger / 3 app).

**KEYBENCH** — a key-cutting bench register:
`blank_id, bitting_code, pin_stack, shear_line_um, ward_clearance_um`.
**THAWSITE** — a permafrost sounding register:
`stake_id, permafrost_zone, thaw_depth_cm, frost_heave_mm, augering_minutes`.

No word is shared between them, and neither shares one with grain elevator /
dental practice, NEONWORK / PAPERVAT, or any pair in `ledgers/`. The two carry
different shapes: KEYBENCH's measure is sub-unit (micrometres, values under 1),
THAWSITE's is tens-to-hundreds — so a rule that keyed on magnitude fails one.

**The assertions are on what the HARNESS does with the model's report**, never
on model prose: every test stubs `converse.reply` with a fixed string and
asserts on `parts[].kind`, on the composed `reply` bytes, and on `gate`.
A test of the model would be a test of the model.

---

# THE BUILD

## 1 — WHAT THE TWO REFUSALS ARE TODAY, IN BYTES

Measured by driving `POST /api/projects/{id}/chat` through `TestClient` with
`understanding.understand` and `converse.reply` stubbed, at `671defa`, in an
isolated `temp_workspace`. Five terminal states, and these are the composed
bytes of each:

```
A. NOT ATTEMPTED — no model read the turn
   reply   "I couldn't read that turn — my language model didn't answer — so
            I'm not writing anything up until I can.\n\nThat matters here for one
            reason: the analysis method doesn't leave this harness, and I can't
            tell whether you just asked me for it. Rather than guess in the
            direction that hands it over, I'll say nothing and you can send it
            again.\n\nI couldn't reach my language model for this turn
            (connection refused)."
   parts   [refusal, status]
   gate    None
   u       method=unavailable readable=False

B. ANSWERED, NOTHING IN THE WORKSPACE COULD CHECK IT
   reply   "The average is 41.7 across the rows."
   parts   [prose]
   gate    None                      <-- the same null as A
   u       method=model readable=True

C. ANSWERED, GATE RAN, NOTHING CHECKABLE WAS SAID
   reply   "The association is robust."
   parts   [prose]
   gate    safe=True certifiable=False vacuous=True claims_checked=0
           summary="no checkable claims found in this text"

D. ANSWERED, GATE RAN, A CLAIM WAS REFUTED
   reply   "The mean glaze_hours is 87.4 hours."
   parts   [prose]
   gate    safe=False certifiable=False claims_checked=1 blocking_count=1
           verdicts=[numeric '87.4' ungrounded]

E. ANSWERED, GATE RAN, A FIGURE TRACED
   reply   "There are 3 rows and 2 columns in d.csv."
   parts   [prose]
   gate    safe=True certifiable=True claims_checked=2 confidence=1.0
```

**ANSWER TO Q1, AND IT IS NOT THE ANSWER THE CHARTER PREDICTED.** The two
refusals are not the same sentence. **One of them does not exist.**
`grep -rn "could not verify|cannot verify|unable to verify|can't verify" app/`
returns **three hits, none of them a user-facing sentence** — two comments and a
guarantee string in `verification_engine.py:111`. There is no composed byte
anywhere in `app/` that tells a reader the harness measured something and could
not certify it. States **B and C carry no disclosure at all.**

**So the collapse is not two sentences that read alike. It is one sentence and
a silence** — and a silence is indistinguishable from success, which is strictly
worse than being indistinguishable from a refusal.

### 1a. THE SECOND COLLAPSE, AND IT IS IN A FIELD, NOT IN PROSE

`gate: null` is the composed value for **A and B alike**, and the DTO's own
docstring (`projects.py`, the `gate` key) says *"None is never a pass — the UI
must show no badge."* So a client that obeys the contract renders A and B
identically. `null` today carries THREE different facts:

* the turn was never read, so nothing was composed (A);
* an answer was composed and **nothing in this workspace could check it** (B);
* the gate was called and **threw** (`_gate_reply`'s `except` returns `None`).

`_has_measured_evidence(project_id, profile)` — 20 lines above the call site, in
this seat's own file — already distinguishes the second from the third, and its
value was discarded.

### 1b. WHAT THE ONLY RENDERER DOES WITH IT — ANSWER TO Q2, HALF ONE

`frontend/components/workspace/ChatPanel.tsx:928` gates the "not verified" chip
on **`gate && !gate.certifiable && gate.claims_checked > 0`**. So:

    A  gate null           -> no chip
    B  gate null           -> no chip
    C  claims_checked = 0  -> NO CHIP        <-- the 94.8% population
    D  blocking            -> "N unsupported claims - answer withheld"
    E  certifiable         -> green chip

**B and C render exactly like an ordinary answer**, and the charter's own
measurement says B+C is where nearly all traffic lives: 94.8% of runs resolve no
evidence ref, and a bare categorical answer produces zero claims. The badge
logic is correct — `claims_checked: 0` must not wear a "not verified" chip that
implies claims were examined — and the fact still dies, because nothing else
says anything.

### 1c. `parts` IS TYPED AND UNREAD — ANSWER TO Q2, HALF TWO

`frontend/lib/api.ts:1421` declares `parts?: { kind: string; text: string }[]`.
Grepped across `frontend/components`, `frontend/lib` and `frontend/app`:
**zero components read it.** The only `.parts` hits are
`ReproductionPanel.tsx:239` (`claim.parts`, a different object) and
`verdict.ts:98` (a local array).

**So the typed channel exists, is declared, and has no reader.** Adding a fourth
top-level key would be that defect a second time.

**WHAT MAKES THE NEW FACT REACHABLE ANYWAY**, and this is the whole reason the
build takes the shape it does: **a `Part`'s text is concatenated into `reply`**
(`reply = "\n\n".join(p.text for p in parts if p.text.strip())`), and `reply` is
what every client renders, what `store.append_message` persists, and what a
reload reads back. So one `Part` carries **both** halves at once — the typed
shape in `kind`, for the client that will one day read `parts`, and the sentence
in `text`, which is reachable today with no frontend change at all. This is the
same conclusion BUILD_DELIVERY §G3.5 reached by measurement and for the same
reason: *the reachable channel is the sentence.*

## 2 — THE PRECEDENCE, STATED ONCE

Three carriers already hold every input. This build adds none. It states which
one wins:

```
1. `parts`          did this turn compose anything at all?
                    NOTHING COMPOSED beats everything below it.
2. `gate`           where it RAN, it is the authority on whether the answer
                    was certified. `certifiable`, never `safe`.
3. `_has_measured_evidence`  where the gate did NOT run, this says whether it
                    COULD have — nothing recorded to check against, or a gate
                    that threw. It is the fact `gate: null` was throwing away.
4. `understanding`  only refines WHY nothing was composed (turn unread vs.
                    composer returned nothing). It never decides the state.
```

**One reader**, `_conclusion()` in `app/api/projects.py`, and it is the only
place these four are combined.

## 3 — THE DETERMINISTIC RULE

Computed from exactly the four things the charter names — whether a step ran,
whether an observation was produced, whether a claim was raised, whether the
gate reached a verdict — and from nothing else. No model is asked anything.

```
                                              state            sentence
no prose part composed                        NOT_ATTEMPTED    ""   (A already
                                                                     says it)
prose, gate ran, certifiable                  MEASURED         ""   (the green
                                                                     chip says it)
prose, gate ran, claims_checked > 0           UNVERIFIED       ""   (the chip
                                                                     says it)
prose, gate ran, claims_checked == 0          UNVERIFIED       NEW SENTENCE
prose, no gate, no recorded evidence          UNVERIFIED       NEW SENTENCE
prose, no gate, evidence exists (gate threw)  UNVERIFIED       NEW SENTENCE
```

The state is always emitted, as `Part.kind`. The sentence is emitted **only
where the reader is told nothing today** — which is the answer to Q3 in both
directions: it fires on the whole 94.8% population (zero claims, or no evidence
at all), and it is silent on D and E, which already render a chip.

## 4 — WHAT THE TWO REFUSALS LOOK LIKE AFTER

See §6 for the measured bytes.

## 5 — WHAT I REFUSED

See §7.
