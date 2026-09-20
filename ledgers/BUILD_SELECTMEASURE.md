# BUILD_SELECTMEASURE — BUILDER-F1: the per-group measure, measured before it is built

> The brief: `BUILD_AGGCHECK` §3 named the two-slot form (`select` / `measure`)
> as the top item and refused to build it, because the rule that outranks the
> three gates says **frequency before capability** — and the frequency that
> matters here is not "how often is a superlative asked" but **"how often does
> the extractor fill a two-slot form correctly"**. This round holds that number.
>
> **The number is in §2 and it is stated before the design, because the design
> is conditional on it.**

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written into this file and committed before `objective.py` was opened to edit,
and before the probe schema existed. The builder is also the reviewer, so the
order is the whole point.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** A beekeeper asks *"which
hive had the lowest varroa count at the August inspections?"*. The run reads the
inspection log, groups by hive, **averages** the varroa count per hive, picks
the lowest row and answers with a hive name. Every figure is real, measured and
cited. It is the hive with the lowest MEAN mite load; she asked which hive
recorded the single lowest count, and those are different hives the moment one
hive is erratic — which, with mites, is the normal case and the reason she asked.

The answer is grounded, cited, certified and wrong, and the wrongness is
**arithmetic one level above the cited table**: the run selected correctly from
a table it should not have built. The harness wrote down "a minimum was asked
for" and then had nowhere to write down "and of the raw column, not of a
per-group average" — so the two questions, which want different answers, left
identical records.

That is a workflow, not a benchmark. *Lowest / highest / cheapest / shortest*
appears in most questions a working analyst asks, and roughly half of those
questions are about a group.

### 2. What does this still REFUSE?

This is a **new slot**, so the honest form of the question is: what does the
contract still decline to say, and what does the check still decline to fire on?

* **It refuses to infer the measure from the data.** If the question does not
  say whether it means the raw values or a per-group summary of them, the slot
  is UNCHECKED, not guessed. A guessed measure is a false requirement, and a
  false requirement on a slot wired to a relevance gate refuses correct work.
* **It refuses to fire on prose.** Same as `aggregation`: the check compares
  NUMBERS and ROW LABELS, never the answer's words.
* **It refuses to read anything.** `objective.py` opens no file, resolves no
  ref, and this round does not change that. The caller hands in the text.
* **It refuses to BLOCK.** `check()` returns findings. Pinned by Z3 and A2 and
  re-executed here, not quoted.
* **And — the outcome this round is genuinely open to — it refuses to EXIST if
  the extractor cannot fill it.** A slot filled wrongly on a check wired to
  report violations manufactures violations on correct answers. `choices` was
  deleted on 0.4% frequency; deletion is a legitimate outcome and it is on the
  table until §2 says otherwise.

### 3. Would this exist if the model were better?

**Yes, and this is the sharpest case in the family.** The whole failure is that
one run cannot tell whether another run's table was the right table. A better
model builds the right table more often; it cannot check the one it built,
because the check is *did the question fix a per-group summary, and does the
value you reported live in the column you say it came from* — and only a harness
that wrote the question's shape down BEFORE the table existed can ask it. A
minimum is an ELEMENT of its column. A mean is not. That is arithmetic, not
judgement, and it is available to a harness and unavailable to the model that
produced both.

### GATE 2 — the two domains, named before the code

Neither is on the excluded list (the ~35 pairs across `ledgers/`: lighthouse
watch roster / taxidermy studio ledger, paragliding flight log / foley studio
session log, tea-estate plucking roster, saffron drying-shed ledger,
submarine-cable splice log, numismatic auction ledger, cuneiform tablet archive,
aerial ropeway, stained-glass studio, grain elevator, campanology peal register,
cold-chain temperature log, ACL grant table, HR/sales export, retail/ward,
R genomics / Node payments, ...). They share no noun:

* **an apiary inspection log** — `hive`, `apiary`, `frames_capped`,
  `varroa_count`, `inspector`; rows named Clover / Heather / Linden / Borage
* **a rally stage timing sheet** — `car`, `stage`, `split_seconds`, `co_driver`,
  `service_park`; rows named Kestrel_2 / Vanta / Orbis / Tarn

Different magnitudes and different decimal shapes on purpose (0–40 integers
against 11.2–480.9 decimals), so a check that had absorbed a scale from the
first fails the second.
