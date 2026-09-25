# timeaxis — what the ordering guard refuses, and how often a user asked for it back

Evidence for `ledgers/BUILD_TIMEAXIS.md`. Nothing here is imported by the app.

## `measure_refusals.py <snapshot.db>`

Replays `context_engine.order_columns` over every dataset profile in a store
snapshot and classifies every rejected column by the branch that rejected it,
then asks how many recorded objectives put one of those columns in a time role.

**Take a snapshot; do not point it at the live database.** Other agents write
to it mid-measurement, and this project has already had one measurement move
under it.

    python -c "import sqlite3; s=sqlite3.connect('file:///<state>/labrynn.db?mode=ro',uri=True); \
               d=sqlite3.connect('snap.db'); s.backup(d); d.close()"
    python scripts/benchmarks/timeaxis/measure_refusals.py snap.db

### The trap this probe had to work around, twice

1. **`data_engine._refused` is an `lru_cache`** — one sentence per process, by
   design (see its docstring). A probe that does not call
   `_refused.cache_clear()` per column sees only the first refusal of each
   wording, and an entire refusal class vanishes: the range refusals presented
   as "the detector made no key" until the cache was cleared.
2. **The logger is `labrynn.data_engine`, not `app.engines.data_engine`.**
   Attaching a handler to the module path catches nothing, and Python's
   last-resort handler prints the lines to stderr anyway — so the probe looks
   like it is working while collecting zero.

### Result at `26dc032` (store: runs 136 / projects 111 / steps 235)

    496 columns over 75 stored profiles
    355 refused:no_key     99 accepted     32 refused:out_of_range
     10 refused:min_distinct      0 refused:four_digit_id      0 refused:unearned_parse

    136 recorded asks with text; 1 uses temporal language;
      0 put a refused column in a time role.
