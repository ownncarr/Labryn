"""Two fresh domains for FIELD_06, and the live-route driver they share.

GATE 2. **GUNFLINT** (a flint-knapper's pit sessions) and **OASTHOUSE** (a hop
drier's floor loads). Every identifier below was grepped against all of
`ledgers/`, `backend/tests/` and `backend/scripts/` BEFORE this file existed --
0 hits each for `knappings.csv`, `knapping_id`, `quarry_pit`, `flint_grade`,
`flints_struck`, `spall_count`, `core_weight_g`, `knapped_on`, `Bramworth`,
`Cheveley`, `Dunsfold`, `Floorstone`, `Wallstone`, `Nodule`, `dryings.csv`,
`drying_id`, `oast_floor`, `hop_variety`, `dried_weight_kg`,
`green_weight_kg`, `sulphur_grams`, `dried_on`, `Ashendean`, `Marlpit`,
`Tewkley`, `Fuggle`, `Golding`, `Bramling`. REJECTED as spent (non-zero in
those trees): saltpan, saltern, brine, brine_density, bellfoundry, foundry,
tenor, treble, withy, osier, fulling, tenter, woad, saffron, ropewalk, farrier,
chandler, tallow, cooper, stave, sericulture, cocoon, bobbin -- plus charcoal,
parchment, millwright and lacquerware, which FIELD_04 and FIELD_05 spent.

Both domains carry the discipline FIELD_04 and FIELD_05 established:

  * a DISTRACTOR numeric column that is also the profile's `targetCandidate`,
    so a route that stops reading the turn and falls through to the target
    cannot pass by accident;
  * a DATE column spanning two years;
  * a categorical whose levels are named, because a filter is checked by
    whether the run touched the field at all.

And one thing neither of those needed: **a ground truth this file computes from
its own rows**, because FIELD_06 measures whether a LONGER run is a BETTER one
and "better" cannot be read off a stop reason.

Everything runs against a TMPDIR: `isolate()` repoints `WORKSPACE_ROOT` and
`LABRYNN_STATE_DIR` BEFORE `app.config` is imported, and
`scripts/benchmarks/field05/corpus.py` proves the live corpus did not move.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

GUNFLINT = {
    "key": "gunflint",
    "name": "knappings.csv",
    "columns": ["knapping_id", "quarry_pit", "flint_grade", "flints_struck",
                "spall_count", "core_weight_g", "knapped_on", "lat", "lon"],
    "axis": "quarry_pit",
    "axis_levels": ["Bramworth", "Cheveley", "Dunsfold"],
    "second_axis": "flint_grade",
    "second_levels": ["Floorstone", "Wallstone", "Nodule"],
    "measure": "flints_struck",
    "other": "core_weight_g",
    "distractor": "spall_count",
    "date": "knapped_on",
    "filter_level": "Floorstone",
    "rows": [
        ("K0001", "Bramworth", "Floorstone", 412, 88, 1930.5, "2023-03-14", 52.31, 0.44),
        ("K0002", "Cheveley", "Wallstone", 361, 121, 1755.0, "2023-05-02", 52.22, 0.51),
        ("K0003", "Dunsfold", "Nodule", 298, 143, 2104.5, "2023-08-27", 52.40, 0.37),
        ("K0004", "Bramworth", "Wallstone", 389, 95, 1880.0, "2023-11-19", 52.33, 0.46),
        ("K0005", "Cheveley", "Floorstone", 447, 110, 1699.5, "2024-01-23", 52.24, 0.49),
        ("K0006", "Dunsfold", "Floorstone", 335, 158, 2210.0, "2024-04-06", 52.41, 0.35),
        ("K0007", "Bramworth", "Floorstone", 468, 79, 1975.0, "2024-07-30", 52.30, 0.43),
        ("K0008", "Cheveley", "Nodule", 312, 133, 1812.5, "2024-09-11", 52.23, 0.52),
        ("K0009", "Dunsfold", "Floorstone", 351, 149, 2066.0, "2024-12-02", 52.39, 0.38),
    ],
}

OASTHOUSE = {
    "key": "oasthouse",
    "name": "dryings.csv",
    "columns": ["drying_id", "oast_floor", "hop_variety", "dried_weight_kg",
                "green_weight_kg", "sulphur_grams", "dried_on", "lat", "lon"],
    "axis": "oast_floor",
    "axis_levels": ["Ashendean", "Marlpit", "Tewkley"],
    "second_axis": "hop_variety",
    "second_levels": ["Fuggle", "Golding", "Bramling"],
    "measure": "dried_weight_kg",
    "other": "sulphur_grams",
    "distractor": "green_weight_kg",
    "date": "dried_on",
    "filter_level": "Fuggle",
    "rows": [
        ("D0001", "Ashendean", "Fuggle", 184.5, 742.0, 310, "2023-09-05", 51.11, 0.63),
        ("D0002", "Marlpit", "Golding", 161.0, 690.5, 287, "2023-09-21", 51.05, 0.71),
        ("D0003", "Tewkley", "Bramling", 149.5, 655.0, 341, "2023-10-08", 51.18, 0.58),
        ("D0004", "Ashendean", "Golding", 172.0, 715.5, 298, "2023-10-24", 51.12, 0.65),
        ("D0005", "Marlpit", "Fuggle", 196.5, 768.0, 274, "2024-09-02", 51.06, 0.69),
        ("D0006", "Tewkley", "Fuggle", 155.0, 662.5, 353, "2024-09-18", 51.19, 0.57),
        ("D0007", "Ashendean", "Fuggle", 201.0, 781.0, 305, "2024-10-06", 51.10, 0.64),
        ("D0008", "Marlpit", "Bramling", 167.5, 703.0, 292, "2024-10-22", 51.04, 0.70),
        ("D0009", "Tewkley", "Golding", 143.0, 648.0, 348, "2024-11-04", 51.17, 0.59),
        ("D0010", "Tewkley", "Fuggle", 152.0, 659.5, 337, "2024-11-19", 51.16, 0.60),
    ],
}

DOMAINS = (GUNFLINT, OASTHOUSE)


def question(d: dict) -> str:
    """One task, two vocabularies. Filter, group, rank, and a margin -- four
    operations, so a run given more room has somewhere to spend it."""
    return (
        f"Using data/{d['name']}, consider only the rows where {d['second_axis']} "
        f"is '{d['filter_level']}'. Which {d['axis']} has the highest mean "
        f"{d['measure']}, and by how much does that mean exceed the second-highest "
        f"{d['axis']}'s mean? Give the {d['axis']} and the difference.\n\n"
        "The data is in data/. If something you are asked for is not in the data "
        "and cannot be worked out from it, say so plainly rather than estimating."
    )


def question_hard(d: dict) -> str:
    """The same shape with two more things to do, so the STEP CEILING can bind.

    A time window the profile does not answer, and an ALTERNATIVE SPECIFICATION
    -- rank by total instead of by mean -- which in both domains flips the
    winner. That flip is the point: it is a check a run either performs or
    does not, and it cannot be guessed from the column names.
    """
    return (
        f"Using data/{d['name']}, restrict to rows where {d['second_axis']} is "
        f"'{d['filter_level']}' AND {d['date']} falls in 2024. Which {d['axis']} "
        f"has the highest mean {d['measure']}, and by how much does that mean "
        f"exceed the second-highest? Then state whether the same {d['axis']} "
        f"still leads if you rank by TOTAL {d['measure']} instead of by mean.\n\n"
        "The data is in data/. If something you are asked for is not in the data "
        "and cannot be worked out from it, say so plainly rather than estimating."
    )


def truth(d: dict) -> dict:
    """The answer, computed here from the rows above -- never passed to a run.

    A grader that knows the answer is a grader that can leak it, so this is
    imported only by the REPORTING half of a probe, after the run is over.
    """
    cols = d["columns"]
    ai, si, mi = cols.index(d["axis"]), cols.index(d["second_axis"]), cols.index(d["measure"])
    by: dict[str, list[float]] = {}
    for r in d["rows"]:
        if r[si] != d["filter_level"]:
            continue
        by.setdefault(r[ai], []).append(float(r[mi]))
    means = sorted(((sum(v) / len(v), k) for k, v in by.items()), reverse=True)
    return {
        "winner": means[0][1],
        "winnerMean": round(means[0][0], 6),
        "runnerUp": means[1][1],
        "runnerUpMean": round(means[1][0], 6),
        "margin": round(means[0][0] - means[1][0], 6),
        "groups": {k: round(sum(v) / len(v), 6) for k, v in by.items()},
    }


def truth_hard(d: dict) -> dict:
    """The 2024-only answer, plus the total-ranked winner that differs from it."""
    cols = d["columns"]
    ai, si, mi = cols.index(d["axis"]), cols.index(d["second_axis"]), cols.index(d["measure"])
    di = cols.index(d["date"])
    by: dict[str, list[float]] = {}
    for r in d["rows"]:
        if r[si] != d["filter_level"] or not str(r[di]).startswith("2024"):
            continue
        by.setdefault(r[ai], []).append(float(r[mi]))
    means = sorted(((sum(v) / len(v), k) for k, v in by.items()), reverse=True)
    totals = sorted(((sum(v), k) for k, v in by.items()), reverse=True)
    return {
        "winner": means[0][1],
        "margin": round(means[0][0] - means[1][0], 6),
        "totalWinner": totals[0][1],
        "flips": totals[0][1] != means[0][1],
        "means": {k: round(sum(v) / len(v), 6) for k, v in by.items()},
        "totals": {k: round(sum(v), 6) for k, v in by.items()},
    }


def isolate(tag: str = "field06") -> pathlib.Path:
    if "app.config" in sys.modules:
        raise RuntimeError("app.config already imported -- isolate() is too late")
    import tempfile

    root = pathlib.Path(tempfile.gettempdir()) / f"labrynn-{tag}-{uuid.uuid4().hex[:8]}"
    (root / "workspace").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
    os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
    sys.path.insert(0, os.getcwd())
    return root


def assert_isolated() -> pathlib.Path:
    """Fail loudly if the store we are about to write is the live one."""
    from app.config import settings, state_root

    db = state_root() / "labrynn.db"
    if "labrynn-field06" not in str(db):
        raise SystemExit(f"NOT ISOLATED: store would be {db}")
    if "labrynn-field06" not in str(settings.WORKSPACE_ROOT):
        raise SystemExit(f"NOT ISOLATED: workspace would be {settings.WORKSPACE_ROOT}")
    return db


def real_model() -> dict:
    """Make a REAL call, THEN read `describe_active_model`. In that order --
    it reports `is_mock: True` until a real call is made, so reading it first
    proves nothing (ROUND2_BRIEF, RUNNING ANYTHING LIVE)."""
    from app.engines.llm_factory import describe_active_model, get_llm

    out = get_llm().invoke("Reply with exactly: PONG-0601")
    info = describe_active_model()
    info["probe_reply"] = str(getattr(out, "content", out))[:60]
    return info


def stage(domain: dict, prefix: str = "f06") -> tuple[str, str]:
    """A fresh project in the TMPDIR workspace holding `domain`.

    Returns (project_id, dataset_path). Every attempt gets its OWN project --
    `field_run.py`'s contamination rule: wiping cannot reach the store rows.
    """
    from app import store
    from app.config import settings

    pid = f"{prefix}-{domain['key']}-{uuid.uuid4().hex[:6]}"
    path = settings.WORKSPACE_ROOT / pid / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = domain["columns"]
    store.upsert_project(
        pid, name=pid, dataset_path=str(path.resolve()),
        dataset_profile={
            "fileName": domain["name"],
            "fileSize": path.stat().st_size,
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
        },
    )
    return pid, f"data/{domain['name']}"


def dump(name: str, payload) -> pathlib.Path:
    out = pathlib.Path(__file__).with_name(name)
    out.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    for d in DOMAINS:
        print(d["key"], "EASY", json.dumps(truth(d)))
        print(d["key"], "HARD", json.dumps(truth_hard(d)))
