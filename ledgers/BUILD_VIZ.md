# BUILD_VIZ — the chart vocabulary gets one owner, and precedence becomes real

AGENT 2 (harness architect), 2026-09-24. Gate 3 committed first at `6c27123`,
before any code, per LOOP.md. Model: `openai/gpt-oss-20b` via openrouter,
`is_mock: False`, verified by a real call before any measurement.

## 1. WHAT THE BRIEF ASKED FOR, AND WHAT IT GOT

Asked: a `visualization_engine` owning chart intent, schema, data validation,
chart selection, artifact persistence and a render contract over nine forms.

Shipped: `app/engines/visualization.py`, **244 lines**, owning the chart
VOCABULARY and the PRECEDENCE RULE, and nothing else. The 326-line block
builder stays in the route. See §5 for why, and §6 for the plan that moves it.

**Seven of the nine forms already existed.** bar, line, scatter, histogram,
heatmap, map and table all ship today; `network` and `timeline` do not, and
nothing measured says anyone asked for them. So the brief's own warning —
*promote before you add* — applied to the brief.

## 2. THE MEASUREMENTS, ALL RE-DERIVED

### The route is intelligence, not plumbing
47 `chart` references / 548 chart-owned lines in `app/api/projects.py`:

    intelligence + artifact persistence   37 refs   471 lines   79% / 86%
    HTTP plumbing + response shaping      10 refs    77 lines   21% / 14%
    auth                                   0 refs      0 lines

### The follow-up state is a blob
`_visual_context` joined the last four user turns to the current one and every
decision downstream read the join. **No typed state, no per-slot provenance,
no record of which turn a constraint came from.**

### The invariant the user wrote did NOT survive execution
`current explicit > prior explicit > inferred default` held in **one of three**
places. Live route, `WORKSPACE_ROOT` in a tmpdir, columns
`region / revenue / headcount`:

    turn 1  "bar chart of revenue by region"
    turn 2  "now headcount"
    reply   "Done - I measured `revenue` by `region` ... as a bar chart."

Grounded, rendered, correctly titled, and about the wrong column.

Mechanisms, each one line of code:
  * `_mentioned_column` returned `candidates[0]` in **profile column order**.
    Executed: `_mentioned_column("headcount and revenue")` and
    `_mentioned_column("revenue and headcount")` **both returned `revenue`.**
  * form read `message if _CHART_WORDS.search(message) else intent_text` — a
    switch on whether this turn held ANY chart word, not on whether it named a
    FORM. So "now show me a chart of headcount" after "show me a line graph"
    returned the inferred default and discarded the prior explicit style.
  * inside ONE turn, a flat regex cascade let an incidental word beat an
    explicit instruction: *"a bar chart ... where sales happened"* -> geo-map,
    *"a line graph of the distribution"* -> histogram.

### The render contract had no contract
`artifacts._grouped_bar_chart` ended `"line" if form == "line" else
"grouped-bar"`. Executed: `network`, `timeline`, `sankey` and
`totally-made-up` all returned **grouped-bar, silently**. The frontend agrees —
`BarChart.tsx` branches on scatter/heatmap/geo-map/line and falls to bars.

**That is why this needed an engine and the missing branches were not.** A form
was decided in FOUR places nothing kept in sync, and forgetting one of them
does not fail — it ships a bar chart with a confident title.

### The preamble
Re-derived through the real `tests/test_prompt_compression.alpha_reachable`
fixture: **9,244 / 9,280, headroom 36.** 31 tools in the enum, 53 schema
properties. **This build is +0**, asserted as EQUALITY in
`test_the_visualization_engine_costs_no_preamble`. No enum member, no schema
property, no declared tool, no `SYSTEM_RULES` sentence — the module is read by
the chat route and the artifact reader, neither of which the model sees.

## 3. WHAT SHIPPED

`resolve_form(current, prior) -> (form, how)` and
`resolve_mention(current, prior, names) -> (name, how)` implement the three
levels, and `how` is returned so a slot that silently inherited a previous turn
and one the user just typed are never the same fact. A HINT reports
`inferred_default`, because the invariant has exactly three levels and a hint
is the harness guessing.

`mentions_in_order(text, names)` is the ordering fix, in the TEXT's order, with
the longer name winning a tie so the caller's iteration order cannot decide it.
It replaced **three** independent copies of the same matching rule, one of
which (the scatter branch) put its axes in dataset order however the user
phrased it — the same defect showing up as a transposed picture.

`render_form(requested, supported)` — `supported` has **no default**, because a
renderer that cannot state what it draws is the condition the silent downgrade
came from. It still draws bars; it now emits `formRequested` saying what was
asked for, and that key is **absent** on every path where nothing was lost,
including the empty form an ordinary measurement block carries.

## 4. THE SYNTHETIC REGRESSION, AND THE ASYMMETRY THAT PROVES IT

`tests/test_a_chart_answers_the_turn_that_asked_for_it.py`, 21 tests.
**GATE 2: PHILATELY** (a perforation-gauge register) and **SCRIPTORIUM** (a
vellum quire register). No shared noun, no shared column, no shared unit;
neither appears anywhere in `ledgers/` (grepped: 0 hits each).

Every fixture carries a **distractor** — a second plausible numeric column,
which is also the `targetCandidate`, so a fix that stops reading the blob and
then falls through to the target is still caught.

Replayed at base `e2b5b13` in a detached worktree, with the module-free subset:

    4 failed, 7 passed

**And `[scriptorium]` PASSED at base while `[philately]` failed.** That is not
noise, it is the design: SCRIPTORIUM's follow-up column sorts EARLIER in its
dataset, so profile-order happened to be right. One domain would have shipped a
green suite over a live defect. **The two-domain rule earned its keep on its
own test.**

## 5. WHAT I DID NOT BUILD, AND WHY

  * **The 326-line extraction of `_direct_chart_step`.** A live chat route,
    with Agent 1 running against this tree. A mechanical move needs a
    byte-identical proof on the recorded asks and must not travel with a
    behaviour change, or neither is reviewable.
  * **`network` and `timeline`.** Zero measured demand. `KNOWN_FORMS` is what
    makes adding one cheap, and `formRequested` is what makes forgetting a
    renderer loud.
  * **Typed conversation state.** The two-string split (`prior_text`,
    `message`) is what the precedence rule actually needs, and it is 7 lines.
    A per-slot state object is the shape to reach for when something wants a
    slot the current turn's TEXT cannot carry — which nothing measured does.

## 6. THE EXTRACTION PLAN, FOR WHOEVER TAKES IT

One commit, no behaviour change, provable:
  1. Move `_direct_chart_step`'s six form branches into
     `visualization.blocks_for(form, df, profile, ...)`, returning the same
     list of result blocks. The route keeps the guards, the pandas read, the
     store write and the response.
  2. Prove it by replaying every recorded ask under `workspace/*` through both
     the base and the new route in one process and diffing the emitted blocks
     byte-for-byte. `_direct_chart_step` is pure up to the store write, so
     this is cheap.
  3. Only then consider a seventh form.

## 7. WHAT A VISUALIZATION ENGINE STILL DOES NOT FIX

  * **`MENTIONS_A_CHART` is wide and I left it wide.** Executed: *"what does
    this map to in the schema?"*, *"give me a view of the data"* and *"what was
    the growth rate?"* all trigger the deterministic chart path, because
    `map`, `view` and `growth` are in it. Narrowing it trades a chart nobody
    wanted for the model improvising one, and nothing measured says which is
    worse. **Named, not fixed.**
  * **Nothing validates the DATA against the form.** A scatter over a column
    with three distinct values, a line over an unordered category, a heatmap
    over a 400x400 grid — all render. That is the "data validation" half of the
    brief's target and it wants its own frequency measurement first.
  * **The agent inside a run has no chart affordance and did not get one.**
    It can emit a chart only by printing a result block from `run_python`, and
    nothing tells it that. A tool would cost +94 preamble tokens against 36 of
    headroom, so this stays closed until the preamble does.
  * **`formRequested` reaches the API and no renderer reads it.** The frontend
    is another repo's concern and was not touched.
  * **THE CHART CORPUS IS FOUR BLOCKS.** Scanned every `.json`/`.labrynn`
    under `workspace/`: **4 result blocks carrying a chart form, and all four
    are EMPTY.** So `formRequested` appears on nothing recorded — the filed
    output of every stored run is byte-identical, which is the "nothing blocks"
    proof — and equally, **no frequency for the silent downgrade can be claimed
    from this corpus.** The argument for the registry is the cost of being
    wrong (zero bytes when silent, one key when not) and the four-places
    coupling, not a rate. Same shape as item 2b.
  * **The title is still built from the block, not the request.** A chart whose
    form was downgraded still carries a title asserting the measurement, which
    is correct — the measurement IS right. Only the picture is a fallback.
