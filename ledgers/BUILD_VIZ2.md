# BUILD_VIZ2 — the fourth copy, and the literal the chart threw away

AGENT 2 (harness architect, instance B), 2026-09-25. Answering FIELD_02's
V1/V2/V3/V4 on `app/engines/visualization.py` + `app/api/projects.py`.
Base HEAD `2bc9cd1`. Model `openai/gpt-oss-20b`. Store pinned at
**runs 127 / projects 104 / steps 170** before any work.

**This section is GATE 3 and it is committed before the code**, per LOOP.md.
The corpus in §G3.4 is pre-registered here so the rule cannot be tuned to it
afterwards: it is written before the rule exists, and whatever it says is what
this ledger reports.

---

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

**V1 (heatmap axes).** "Heat map of X by A and B" draws neither A nor B. The
user is anyone with a two-factor table — a lab with plate × operator, a shop
with shift × line. They get a grid of an id column against a column they never
typed, titled as a measurement. Filed by the first person who reads their own
heatmap. No benchmark exists in that sentence.

**V3 (constraint follow-up).** The second half of every charting conversation:
*"now only the ones above 0.8"*, *"drop that region"*. Today either the
constrained field becomes the plotted field, or nothing happens and the harness
says **Done**. A user files this the first time they believe a filtered chart
that was never filtered.

**V2 (route gate).** Named, measured, and **not built** — see §G3.5.

**V4 (form vs data).** "Scatter of X by a three-valued column." The user asks
for a form they half-remember and gets three stripes of dots filed as grounded
evidence.

## G3.2 — What does this still REFUSE?

* It still refuses to **guess a constraint's polarity**. `only the walnut ones`
  and `drop the walnut ones` name the same value; nothing deterministic tells
  them apart, so neither is applied. Both are **named in the reply**. The
  relaxation is from *silent* to *spoken*, not from *refused* to *applied*.
* It still refuses to **parse a filter**. No `>`/`<` grammar ships. A literal
  the route cannot consume is reported, never approximated.
* It still refuses to **read a prior turn for a choice**. A field the current
  turn puts under a constraint is dropped from THIS turn's choices only; the
  prior turn keeps its meaning.
* It still refuses to **refuse a form**. V4's note never overrides the user's
  requested picture (FIELD_02: a refusal is worse than a scatter with a note).
* It still refuses to **change the filed tuple when it has nothing to say**.
  Every new key/sentence is absent when empty — the `formRequested` rule.

## G3.3 — Would this exist if the model were better?

**No, and that is the test.** Every defect here is in the DETERMINISTIC chart
path, which runs *before* the model and exists to stop the model improvising.
A better model never sees these turns. This is harness.

The one item that WOULD dissolve under a better model is V2's route gate —
which is exactly the one being refused, not built.

## G3.4 — THE PRE-REGISTERED CORPUS (V3), written before the rule

Two domains, no shared vocabulary, neither in `ledgers/` (grepped: 0 hits for
`sericultur*` and `horolog*` across all 90 ledger files).

**SERICULTURE** `rearing_id, mulberry_strain, cocoon_grade, leaf_kg,
filament_len_m, reel_speed` — prior turn *"bar chart of leaf_kg by
mulberry_strain"*.
**HOROLOGY** `movement_id, service_bench, escapement, jewel_count,
beat_error_ms, amplitude_deg` — prior turn *"bar chart of amplitude_deg by
service_bench"*. HOROLOGY carries the **heatmap** (V1 survived because no Gate-2
domain drew one).

Labelled by what the chart must PLOT. `CHOOSE` = the named field must win;
`CONSTRAIN` = the prior field must stay and the constraint must be applied or
named.

| # | domain | turn | label | must plot |
|---|--------|------|-------|-----------|
| 1 | seri | now filament_len_m | CHOOSE | filament_len_m by mulberry_strain |
| 2 | seri | by cocoon_grade instead | CHOOSE | leaf_kg by cocoon_grade |
| 3 | seri | same thing as a line chart | CHOOSE | leaf_kg by mulberry_strain |
| 4 | seri | what about reel_speed | CHOOSE | reel_speed by mulberry_strain |
| 5 | seri | top 5 strains by leaf_kg | CHOOSE | leaf_kg by mulberry_strain |
| 6 | seri | now only where reel_speed is above 0.8 | CONSTRAIN | leaf_kg by mulberry_strain |
| 7 | seri | actually only the Sujata rearings | CONSTRAIN | leaf_kg by mulberry_strain |
| 8 | seri | drop Kanva from that | CONSTRAIN | leaf_kg by mulberry_strain |
| 9 | seri | exclude anything under 30 kg | CONSTRAIN | leaf_kg by mulberry_strain |
| 10 | seri | only the ones with filament_len_m over 950 | CONSTRAIN | leaf_kg by mulberry_strain |
| 11 | horo | now beat_error_ms | CHOOSE | beat_error_ms by service_bench |
| 12 | horo | by escapement | CHOOSE | amplitude_deg by escapement |
| 13 | horo | heat map of amplitude_deg by escapement and service_bench | CHOOSE | escapement × service_bench |
| 14 | horo | scatter of beat_error_ms against jewel_count | CHOOSE | x=beat_error_ms y=jewel_count |
| 15 | horo | what about jewel_count | CHOOSE | jewel_count by service_bench |
| 16 | horo | only the lever escapements | CONSTRAIN | amplitude_deg by service_bench |
| 17 | horo | drop the detent ones | CONSTRAIN | amplitude_deg by service_bench |
| 18 | horo | exclude movements under 15 jewels | CONSTRAIN | amplitude_deg by service_bench |
| 19 | horo | only where beat_error_ms is below 0.5 | CONSTRAIN | amplitude_deg by service_bench |
| 20 | horo | limit it to amplitude_deg above 260 | CONSTRAIN | amplitude_deg by service_bench |

10 CHOOSE, 10 CONSTRAIN. Five CONSTRAIN turns carry a numeral, five carry a
data value; **two CHOOSE turns carry a numeral (#5, #13-adjacent) and one
carries a field whose name reads like a count (#15)** — those are the false
positives a constraint rule has to survive, and they are in the corpus before
the rule is.

**What this corpus cannot say:** how OFTEN a real chart follow-up constrains.
The store holds **128 recorded asks and 0 chat turns** (`messages` table: 0
rows), so the population this rule acts on is not recorded anywhere. This is
20 written sentences, not a frequency, and nothing here is evidence of a rate.

## G3.5 — WHAT IS REFUSED BEFORE IT IS BUILT (V2)

`MENTIONS_A_CHART` width + stickiness. Measured over the whole recorded
corpus, read-only: **128 asks, the gate fires on 2, one of which names no chart
at all** (`"...develop over growth in age across different cultural context"`).
The other half of the trade — what the model does when the gate declines —
**cannot be sampled from this corpus at all, because the corpus contains no
chat turns.** A 16-sentence fixture is below this system's own measured noise
floor (3 tasks). Per FIELD_02's own prohibition ("must not narrow it by asking
the model ... without measuring what the model costs here") and the repo's
standing rule (frequency before capability), **V2 is refused, not deferred.**
Full reasoning in §V2 after the build.
