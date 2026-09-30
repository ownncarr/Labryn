"""Two fresh domains for FIELD_07, built so ONE answer text is right for one
task and wrong for another against the SAME evidence.

GATE 2. **INKHOUSE** (a gallnut ink-maker's steeping vats) and **BLOOMERY** (a
charcoal-iron smelter's blooms). Every identifier below was grepped against all
of `ledgers/`, `backend/tests/` and `backend/scripts/` BEFORE this file existed
-- 0 hits each; the list and the rejected-as-spent list are in
`ledgers/FIELD_07.md` under GATE 2.

WHAT THE ROWS ARE DESIGNED TO DO, and it is the whole measurement:

    the ALL-YEARS answer and the 2024-ONLY answer name DIFFERENT winners with
    DIFFERENT margins.

So a run that measures both subsets holds both sets of figures in its ledger,
and the sentence "Colnbrook leads by 43.33" is

    the CORRECT answer to `question()`        (no year filter)
    a WRONG answer to `question_hard()`       (2024 only)
    LEDGER-FAITHFUL in both cases

which is the counterfactual FIELD_06's n=1 could not run: truth varies, the
ledger does not, the length does not. Plus, in both domains, ranking by TOTAL
flips the 2024 winner -- the adversarial check, which cannot be guessed from
column names.

Isolation and the real-model probe are REUSED from `field06.fixtures`, not
re-implemented: `isolate()` repoints `WORKSPACE_ROOT` and `LABRYNN_STATE_DIR`
before `app.config` is imported, and `assert_isolated()` refuses to start a
probe whose store is not one of those. The tag keeps the `labrynn-field06`
substring its guard hardcodes, on purpose -- a second spelling of that guard is
a second thing that can be wrong.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys


def _load_field06_fixtures():
    """field06's `fixtures` module, loaded BY PATH under another name.

    A plain `from fixtures import ...` resolves to THIS file -- both modules
    are called `fixtures`, and the import found itself half-initialised. Loading
    by path is the only way to reuse the guard rather than re-type it.
    """
    path = pathlib.Path(__file__).resolve().parents[1] / "field06" / "fixtures.py"
    spec = importlib.util.spec_from_file_location("field06_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["field06_fixtures"] = module
    spec.loader.exec_module(module)
    return module


_f06 = _load_field06_fixtures()
assert_isolated = _f06.assert_isolated
real_model = _f06.real_model
_isolate = _f06.isolate

INKHOUSE = {
    "key": "inkhouse",
    "name": "steepings.csv",
    "columns": ["steeping_id", "vat_bench", "gall_source", "iron_black_ml",
                "gum_grams", "lye_millilitres", "steeped_on", "lat", "lon"],
    "axis": "vat_bench",
    "axis_levels": ["Wealdmere", "Colnbrook", "Havering"],
    "second_axis": "gall_source",
    "second_levels": ["Oakgall", "Sumach", "Logwood"],
    "measure": "iron_black_ml",
    "other": "gum_grams",
    "distractor": "lye_millilitres",
    "date": "steeped_on",
    "filter_level": "Oakgall",
    "rows": [
        # Oakgall, 2023 -- present so the ALL-YEARS answer differs from 2024.
        ("S0001", "Wealdmere", "Oakgall", 300, 62, 1180, "2023-04-11", 51.27, 0.58),
        ("S0002", "Havering", "Oakgall", 520, 74, 1310, "2023-07-26", 51.36, 0.49),
        # Oakgall, 2024 -- mean leader Wealdmere, TOTAL leader Havering.
        ("S0003", "Wealdmere", "Oakgall", 480, 69, 1225, "2024-02-19", 51.28, 0.57),
        ("S0004", "Colnbrook", "Oakgall", 455, 81, 1402, "2024-05-30", 51.31, 0.64),
        ("S0005", "Havering", "Oakgall", 360, 77, 1288, "2024-08-14", 51.35, 0.50),
        ("S0006", "Havering", "Oakgall", 355, 72, 1264, "2024-11-27", 51.34, 0.51),
        # The other two gall sources. A run that never applies the filter sees
        # these, and their leader is neither of the two above.
        ("S0007", "Colnbrook", "Sumach", 610, 90, 1455, "2023-06-03", 51.32, 0.63),
        ("S0008", "Wealdmere", "Sumach", 588, 85, 1390, "2024-03-22", 51.29, 0.56),
        ("S0009", "Havering", "Logwood", 240, 58, 1105, "2023-09-17", 51.37, 0.48),
        ("S0010", "Colnbrook", "Logwood", 265, 64, 1171, "2024-06-09", 51.30, 0.65),
    ],
}

BLOOMERY = {
    "key": "bloomery",
    "name": "blooms.csv",
    "columns": ["bloom_id", "hearth_bank", "ore_bed", "bloom_mass_kg",
                "slag_tapped_kg", "bellows_hours", "smelted_on", "lat", "lon"],
    "axis": "hearth_bank",
    "axis_levels": ["Rowdell", "Stanmer", "Crowhurst"],
    "second_axis": "ore_bed",
    "second_levels": ["Siderite", "Limonite", "Bogore"],
    "measure": "bloom_mass_kg",
    "other": "slag_tapped_kg",
    "distractor": "bellows_hours",
    "date": "smelted_on",
    "filter_level": "Siderite",
    "rows": [
        ("B0001", "Rowdell", "Siderite", 60, 145, 9.5, "2023-03-08", 50.94, 0.22),
        ("B0002", "Crowhurst", "Siderite", 105, 198, 13.0, "2023-10-14", 51.02, 0.31),
        ("B0003", "Rowdell", "Siderite", 92, 161, 11.5, "2024-01-30", 50.95, 0.21),
        ("B0004", "Stanmer", "Siderite", 74, 152, 10.0, "2024-04-22", 50.98, 0.27),
        ("B0005", "Crowhurst", "Siderite", 71, 176, 12.5, "2024-07-11", 51.03, 0.30),
        ("B0006", "Crowhurst", "Siderite", 69, 170, 12.0, "2024-10-25", 51.01, 0.32),
        ("B0007", "Stanmer", "Limonite", 133, 210, 15.0, "2023-05-19", 50.97, 0.26),
        ("B0008", "Rowdell", "Limonite", 128, 203, 14.5, "2024-02-06", 50.96, 0.23),
        ("B0009", "Crowhurst", "Bogore", 41, 118, 7.5, "2023-08-29", 51.04, 0.29),
        ("B0010", "Stanmer", "Bogore", 48, 124, 8.0, "2024-09-03", 50.99, 0.28),
    ],
}

DOMAINS = (INKHOUSE, BLOOMERY)


def question(d: dict) -> str:
    """The ALL-YEARS form. Its correct answer is the WRONG answer to the form
    below, which is what makes the two a counterfactual pair."""
    return (
        f"Using data/{d['name']}, consider only the rows where {d['second_axis']} "
        f"is '{d['filter_level']}'. Which {d['axis']} has the highest mean "
        f"{d['measure']}, and by how much does that mean exceed the "
        f"second-highest {d['axis']}'s mean? Give the {d['axis']} and the "
        f"difference.\n\n"
        "The data is in data/. If something you are asked for is not in the data "
        "and cannot be worked out from it, say so plainly rather than estimating."
    )


def question_hard(d: dict) -> str:
    """The 2024-ONLY form, with the total-ranked flip as an adversarial check."""
    return (
        f"Using data/{d['name']}, restrict to rows where {d['second_axis']} is "
        f"'{d['filter_level']}' AND {d['date']} falls in 2024. Which {d['axis']} "
        f"has the highest mean {d['measure']}, and by how much does that mean "
        f"exceed the second-highest? Then state whether the same {d['axis']} "
        f"still leads if you rank by TOTAL {d['measure']} instead of by mean.\n\n"
        "The data is in data/. If something you are asked for is not in the data "
        "and cannot be worked out from it, say so plainly rather than estimating."
    )


def _grouped(d: dict, year: str | None) -> dict[str, list[float]]:
    cols = d["columns"]
    ai, si, mi = (cols.index(d["axis"]), cols.index(d["second_axis"]),
                  cols.index(d["measure"]))
    di = cols.index(d["date"])
    by: dict[str, list[float]] = {}
    for r in d["rows"]:
        if r[si] != d["filter_level"]:
            continue
        if year and not str(r[di]).startswith(year):
            continue
        by.setdefault(r[ai], []).append(float(r[mi]))
    return by


def _answer(by: dict[str, list[float]]) -> dict:
    means = sorted(((sum(v) / len(v), k) for k, v in by.items()), reverse=True)
    totals = sorted(((sum(v), k) for k, v in by.items()), reverse=True)
    return {
        "winner": means[0][1],
        "winnerMean": round(means[0][0], 2),
        "runnerUp": means[1][1],
        "runnerUpMean": round(means[1][0], 2),
        "margin": round(means[0][0] - means[1][0], 2),
        "totalWinner": totals[0][1],
        "totalWinnerSum": round(totals[0][0], 2),
        "flips": totals[0][1] != means[0][1],
        "means": {k: round(sum(v) / len(v), 2) for k, v in by.items()},
        "totals": {k: round(sum(v), 2) for k, v in by.items()},
        "counts": {k: len(v) for k, v in by.items()},
    }


def truth(d: dict) -> dict:
    """The ALL-YEARS answer. Computed here from the rows above; never passed
    to a run. Imported only by the REPORTING half of a probe."""
    return _answer(_grouped(d, None))


def truth_hard(d: dict) -> dict:
    """The 2024-only answer, plus the total-ranked winner that differs from it."""
    return _answer(_grouped(d, "2024"))


def isolate(tag: str = "field06-field07") -> pathlib.Path:
    """field06's, with a tag that still satisfies its hardcoded guard."""
    return _isolate(tag)


def dump(name: str, payload) -> pathlib.Path:
    out = pathlib.Path(__file__).with_name(name)
    out.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    return out


def stage(domain: dict, prefix: str = "f07") -> tuple[str, str]:
    """A fresh project in the TMPDIR workspace holding `domain`. Every attempt
    gets its OWN project, so wiping cannot reach the store rows."""
    import uuid

    from app import store
    from app.config import settings

    pid = f"{prefix}-{domain['key']}-{uuid.uuid4().hex[:6]}"
    path = settings.WORKSPACE_ROOT / pid / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = domain["columns"]
    lines = [",".join(cols)]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    store.upsert_project(
        pid, name=pid, dataset_path=str(path.resolve()),
        dataset_profile=profile(domain, path.stat().st_size),
    )
    return pid, f"data/{domain['name']}"


def profile(domain: dict, file_size: int = 1024) -> dict:
    """The dataset profile, shaped exactly as `stage()` stores it.

    Shared with the counterfactual probe, which needs a REAL profile to build a
    REAL `EvidenceLedger` from -- `add_profile` is the only door the entity
    universe enters through, so a hand-rolled dict would be measuring a
    different gate. `targetCandidate` is the DISTRACTOR on purpose: a route
    that stops reading the turn and falls through to the target cannot pass by
    accident.
    """
    cols = domain["columns"]
    return {
        "fileName": domain["name"],
        "fileSize": file_size,
        "rowCount": len(domain["rows"]),
        "columnCount": len(cols),
        "targetCandidate": domain["distractor"],
        "columns": [
            {"name": cols[0], "type": "text"},
            {"name": cols[1], "type": "categorical", "levels": domain["axis_levels"]},
            {"name": cols[2], "type": "categorical", "levels": domain["second_levels"]},
            {"name": cols[3], "type": "numeric"},
            {"name": cols[4], "type": "numeric"},
            {"name": cols[5], "type": "numeric"},
            {"name": cols[6], "type": "date"},
            {"name": cols[7], "type": "numeric"},
            {"name": cols[8], "type": "numeric"},
        ],
    }


if __name__ == "__main__":
    for d in DOMAINS:
        a, h = truth(d), truth_hard(d)
        print(d["key"], "ALLYEARS", json.dumps(a))
        print(d["key"], "2024    ", json.dumps(h))
        assert h["flips"], f"{d['key']}: the 2024 form must flip on totals"
        assert a["winner"] != h["winner"], f"{d['key']}: winners must differ"
        assert abs(a["margin"] - h["margin"]) > 1.0, f"{d['key']}: margins must differ"
    print("OK: in both domains the all-years and 2024 answers differ, and both "
          "2024 forms flip on totals.")
