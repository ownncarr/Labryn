# artifacts2 — a figure is one measurement

Probes for `ledgers/BUILD_ARTIFACTS2.md`. Nothing here is a test; nothing here
is imported by `app/`. Every script repoints `WORKSPACE_ROOT` at a fresh tmpdir
and writes nothing to the live store.

    domains.py   two fresh Gate-2 domains sharing no vocabulary:
                 SUGARBUSH (a maple sap house's tap register) and
                 PANTILE (a roof-tile kiln's firing register). Both carry a
                 DISTRACTOR numeric column that is also the `targetCandidate`.
                 `stage()` is imported from `../delivery/domains.py` by path —
                 one staging function, not two.

    figures.py   the PRE-REGISTERED corpus of BUILD_ARTIFACTS2 §G3.4, committed
                 before the rule existed. 10 sequences x 2 domains. Run it
                 against any tree and diff:
                     python scripts/benchmarks/artifacts2/figures.py > figures.json
                 `FIG_REPS=3` to replicate. Only the prose turns of the
                 eight-turn case cost a model call.

## THE VERDICT THE CORPUS IS SCORED ON

`pure`: every chart in the project scope is byte-identical to the chart ONE
single filed step supports on its own. A figure that is not pure was pooled out
of more than one measurement, and a pooled figure can show a cell no
measurement produced.

Scored at `6ae73d8`: 28 of 64 turns impure, 24 of 64 with the two scopes
disagreeing, both domains identical on every cell. The blank fourth row
`FIELD_04` saw appears on only TWO of the 28 — one per domain, on one
sequence — which is why the verdict is purity and not a search for `""`.

## THE TRAP, INHERITED FROM `../delivery/README.md`

`config.resolve_state_root()` puts the database at
`WORKSPACE_ROOT.parent / ".labrynn"`, so two workspaces made by
`tempfile.mkdtemp()` SHARE ONE STORE through `%TEMP%`. Every script here puts
the workspace one level down (`mkdtemp()/"workspace"`) so the sibling
`.labrynn` lands inside the unique directory.

## FOR THE BYTE-IDENTICAL PROOF, USE THE HARNESS THAT ALREADY EXISTS

`../delivery/replay.py` — 15 ask sequences x 2 domains = 46 live chart turns,
printed as a canonical record. Run it in two trees and `diff`.
