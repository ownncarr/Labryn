# BUILD_CLIP2 — a clip chooses by what a sentence NAMES, not by where it sits

AGENT 2 (harness architect, instance C), 2026-09-25. **This section — Gate 3,
the three questions, and the deterministic measurement that chose the design —
is committed BEFORE any code in `app/`, per LOOP.md.**

Base: `c05abf6` on `main`. `app/engines/objective.py` md5
`76b60959690236b806d2ede62d9c959c` at the moment this was written; two other
Architects are in `agent_loop.py` and `antihallucination.py` and HEAD is
expected to move under me.

Model: `openai/gpt-oss-20b` via openrouter, verified REAL **before**
`describe_active_model()` — `invoke("Reply with exactly the word: PONG")`
returned `'PONG'` in **6.71 s**, then `{'provider': 'openrouter', 'model':
'openai/gpt-oss-20b', 'is_mock': False, 'reason': 'ok', 'max_input_tokens':
131072, 'capability_provenance': 'observed'}`.

---

## 0. WHAT I AM FIXING, AND WHY MY OWN LAST FIX WAS WRONG

`continuity_context` clips an ask that exceeds `CONTINUITY_CHARS`. It has now
been wrong twice, **in opposite directions**, and both times because the clip
selected on POSITION:

    ask[:CONTINUITY_CHARS]      head only    loses a requirement that sits LAST
    head + " [...] " + tail     both ends    loses a requirement that sits in the MIDDLE

AGENT 1 measured 6/6 separation against the first and 6/6 separation, inverted,
against the second. My commit message for the second said *"an ask names its
SUBJECT first and its CONSTRAINTS last"*. **That premise is measured false.**
A politely-closed ask ends with the courtesy, and the tail budget buys
*"thanks again for turning this round so quickly for us."*

Both clips are right on their own fixture and wrong on the other's, which is
the signature of a selector reading the wrong variable. **Position is the
wrong variable.** A requirement can sit anywhere in an ask. What it cannot do
is name nothing.

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?** Yes, and here is the user without a benchmark noun in the sentence: an
analyst opens a session with one long message — where the data is, which
source to trust, the one restriction that matters, how they want it laid out,
and a thank-you — then sends *"now break that down by crew as well."* The
restriction is dropped from the second turn's contract, the contract reports
`parsed=True`, and the finish gate certifies a run against a contract that
does not contain the only thing the user insisted on.

**Frequency, measured first, because that rule outranks the other three.**
Real corpus, `sqlite3 ... mode=ro`, 136 recorded asks over 111 projects:

    median ask                                  239 chars
    p90 / p99 / max                       320 / 805 / 805
    asks over CONTINUITY_CHARS (400)      10 of 136   (7.4%)
    asks INSIDE a multi-run project        46
      ...of those, over 400                 7 of 46   (15.2%)
    multi-run projects (conversations)     21 of 111

So the clip fires on about one ask in seven **of exactly the asks that get a
continuity context at all**. This is not a 2-3-failure capability.

**2. What does this still REFUSE?** Everything BUILD_CONTINUITY2 refused —
carry-forward, follow-up detection, the transcript, another project's
conversation — and on top of that:

* It refuses to raise `CONTINUITY_CHARS`. The bound does not move, so the
  measured 322 tokens at the ceiling, flat in turn count, is unchanged.
* It refuses to POOL the budget across asks, which was the other candidate and
  is measured below rather than dismissed.
* It refuses a word list. There is no lexicon, no pleasantry pattern and no
  constraint-phrase pattern; **the selector contains no alphabetic literal at
  all** and a test greps the implementation to keep it that way.
* It still refuses to carry answers (item 2/3 below), and it still drops
  something and marks the gap so a reader can see it.

**3. Would this exist if the model were better?** Yes. It is a budget
allocator: it decides which bytes are sent. No model can read text that was
never put in front of it.

## 2. MEASURE BEFORE YOU DESIGN — THE THREE-WAY, DETERMINISTIC

The last fix was designed from an intuition and cost a round, so this one is
chosen by execution before a line of `app/` moved. `backend/c3/selectors.py`
holds all three clips side by side; `backend/c3/fixtures.py` holds the asks.

**GATE 2 domains: KELP** (a cutter's landing sheet — beds, fronds, holdfasts)
and **ESPALIER** (a trained-fruit wall book — cordons, rootstocks, scions).
Grepped across `ledgers/`, `app/`, `tests/`, `scripts/` before use: `kelp`,
`frond`, `holdfast`, `stipe_`, `espalier`, `cordon`, `rootstock`, `scion`,
`grafting` — **0 hits each**. Neither is among the ~80 domains this effort has
spent (`sericulture` and `luthier` were checked first and are both spent —
BUILD_VIZ2 and BUILD_SUFFICIENCY). The two share no noun, no column, no unit.

**The same sentences, the requirement moved.** One subject sentence, one
provenance sentence, one stability sentence, one closing courtesy, and one
requirement naming a field and a threshold — assembled three ways, 640 and 653
characters, both over the 400-char bound. Every fixture also carries a
DISTRACTOR numeric field the requirement does not name.

    case               HEAD   MID    SENT      <- SENT is the proposal
    kelp/head          KEEP   KEEP   KEEP
    kelp/middle        KEEP   LOST   KEEP
    kelp/tail          LOST   KEEP   KEEP
    espalier/head      KEEP   KEEP   KEEP
    espalier/middle    KEEP   LOST   KEEP
    espalier/tail      LOST   KEEP   KEEP
    wordless/tail      LOST   KEEP   KEEP
    wordless/middle    KEEP   LOST   KEEP
    basketry/tail      LOST   KEEP   KEEP      <- the shipped suite's own fixture
                        5/9    6/9    9/9

**HEAD and MID are each wrong on a third of the positions, in opposite
thirds.** That is AGENT 1's two measurements in one table, re-derived here
rather than quoted.

## 3. WHAT I SELECTED ON INSTEAD OF POSITION

**A sentence's claim on the budget is what it NAMES.** Two rules, in order:

1. **Evidence.** Count the tokens in the sentence that contain a digit or an
   underscore — `holdfast_score`, `4`, `bed_a_cuts`, `2031`. A requirement
   names a field or a value or both. *"thanks again for turning this round so
   quickly for us"* names nothing and scores 0. This is a SHAPE, not a word:
   the regex is `\w*[\d_]\w*` and it has no letters in it.
2. **Cost.** At equal evidence, keep the CHEAPEST sentence first, because the
   clip's job is to retain as much of the ask as the budget allows and the
   sentence that costs most per unit of named content is the first thing that
   should go.

Then the survivors are put back in the ASK'S OWN ORDER and every gap is marked
` [...] `. Nothing is reordered, nothing is rewritten, nothing is inserted.

Rule 2 is not decoration — it is measured. With order alone as the tie-break
the selector scores 8/9; the `wordless/tail` row (a requirement that names
neither a field nor a value, placed last, against equally wordless filler) is
the one it loses, and cheapest-first recovers it. Both tie-breaks are in the
table above under SENT = cheapest-first.

**Why this is not "keep the sentences that look like constraints", which
AGENT 1 forbade.** That prohibition is about matching constraint PHRASING —
*exclude*, *only*, *at least* — which is a lexicon in a false beard. This rule
never reads a word. It keeps the SUBJECT sentence too (`frond_kg`,
`stipe_len_cm` are names), and it would keep a sentence naming a file or a
year with no constraint in it anywhere. It ranks sentences by how much of the
data vocabulary they carry, which is the same thing `ObjectiveContract` is
made of — a field and a value — expressed as a shape rather than as words.

## 4. THE CANDIDATE I DECLINED, AND THE NUMBER THAT DECLINED IT

**Pool the budget: bound the whole block at `CONTINUITY_ASKS *
CONTINUITY_CHARS` = 1,200 characters instead of bounding each ask at 400.**
The ceiling is identical, so it is free, and measured against the real corpus
it is dramatic: **no recorded ask reaches 1,200 characters (max 805), and
only 1 of 21 real conversations has a last-three-asks total over 1,200.** It
would delete the clip from 20 of 21 conversations outright.

**Declined, and this is the measurement that declined it.** Pooling pays for a
long ask by dropping an OLDER ask whole. BUILD_CONTINUITY2 measured what one
prior ask instead of two costs: **K=1 was wrong 6 of 6** — it recovers the
near turn and invents the quantity the far one named. So pooling trades a
failure measured at 15% of in-conversation asks for one measured at 0/6 when
it fires, and the shipped suite already pins the direction
(`test_one_enormous_ask_is_clipped_rather_than_dropped`: *"skipping an
over-long ask entirely turns the bound into a silent loss of exactly the turn
most likely to carry the requirements"*). **And it does not remove the
selector anyway** — 1 of 21 conversations still overflows a pooled budget, so
the within-ask choice still has to be made, and made correctly. Pooling is
therefore an optimisation on top of a fix, not the fix. It is not built.

## 5. THE PLAN

One function, `_elide` in `app/engines/objective.py`, rewritten; no signature
anywhere changes; `agent_loop.py` is not touched. `CONTINUITY_ASKS` and
`CONTINUITY_CHARS` do not move. The two tests that pin the clip are amended
with the reason in the docstring and no assertion weakened.
