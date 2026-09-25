# delivery — one word decided whether the data existed

Probes for `ledgers/BUILD_DELIVERY.md`. Nothing here is a test; nothing here is
imported by `app/`. Every script repoints `WORKSPACE_ROOT` at a fresh tmpdir and
writes nothing to the live store.

    domains.py   two fresh Gate-2 domains sharing no vocabulary:
                 NEONWORK (a neon sign bender's tube register) and
                 PAPERVAT (a hand-mould papermaker's vat register). Both carry a
                 DISTRACTOR numeric column that is also the `targetCandidate`.

    corpus.py    the PRE-REGISTERED corpus of BUILD_DELIVERY §G3.4, committed at
                 35c426f before the rule existed. 14 turns x 2 domains. Run it
                 against any tree and diff:
                     python scripts/benchmarks/delivery/corpus.py > corpus.json
                 `CORPUS_REPS=3` to replicate. Turns 4-10 cost a model call.

    replay.py    15 ask sequences x 2 domains = 46 live chart turns, printed as
                 a canonical record (reply, artifacts, filed step stdout, step
                 description). Run in two trees and `diff` — this is the
                 byte-identical proof a mechanical extraction needs.

## THE TRAP THAT COST ME AN HOUR, WRITTEN DOWN

`config.resolve_state_root()` puts the database at
`WORKSPACE_ROOT.parent / ".labrynn"`. Two workspaces made by `tempfile.mkdtemp()`
therefore **SHARE ONE STORE**, because they share `%TEMP%` as their parent.
Measured: the same project accumulated 1, then 2, then 3 steps across three
separate processes, and a before/after diff showed changes that were only the
previous run. Every script here puts the workspace ONE LEVEL DOWN
(`mkdtemp()/"workspace"`) so the sibling `.labrynn` lands inside the unique
directory. `tests/conftest.py` is already safe — `tmp_path_factory` gives each
session its own parent.
