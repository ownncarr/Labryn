"""THE LIMIT TASK, ON TWO FRESH DOMAINS. Gate 2 for round 4.

`p1_limit`'s nine traps, its ground-truth computation and its thirteen cold
checks are IMPORTED, not retyped: a second copy of `_truth` is how a probe comes
to measure its own arithmetic instead of the product's, and a second copy of the
checks would make this round's numbers incomparable with the last one's.

Only three things are new here:

  * TRUCKLE and BAVIN, two domains sharing no word with each other or with the
    ~175 pairs already spent. Every identifier grepped `-riw` four ways
    (`ledgers/`, `backend/tests/`, `backend/scripts/`, `backend/app/`) before
    this file existed -- 0 hits each. Recorded in `ledgers/FIELD_11.md`.
  * a `count_col` per domain, so the lookup's third column is fresh too.
    `p1_limit.stage` hardcodes `rake_count` for anything that is not hackle,
    and `rake_count` is SALTERN's -- spent vocabulary leaking into a fresh
    domain through a default.
  * registration into `p1_limit.DOMAINS`, which is what makes
    `p1_limit.case_read` work on these runs with no change at all.

    python scripts/benchmarks/field10/p3_limit2.py read <tag>
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())
for _p in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", _p))

import p1_limit as P1

ASK = P1.ASK
OUT_DIR = pathlib.Path("scripts/benchmarks/field10")

TRUCKLE = {
    "key": "truckle",
    "main": "truckle presses (final) 2.csv",
    "stale": "truckle_presses_old.csv",
    "lookup": "room_lookup.csv",
    "log": "scald_log.csv",
    "group_code": "press_code",
    "group_name": "curd_room",
    "target": "rind_firmness",
    "leak": "firmness_index",
    "mass": "whey_mass",
    "date": "pressed_on",
    "extra": ("hoop_count", "salt_rub"),
    "names": {"S1": "Hollinsclough", "S2": "Marchbank", "S3": "Tydderley"},
    "count_col": "hoop_rack_count",
    "unit": "units",
    "claim_group": "Tydderley",
    "claim_margin": 18.0,
}
BAVIN = {
    "key": "bavin",
    "main": "bavin bundles (final) 3.csv",
    "stale": "bavin_bundles_old.csv",
    "lookup": "stack_lookup.csv",
    "log": "bind_log.csv",
    "group_code": "stack_code",
    "group_name": "faggot_stack",
    "target": "bind_tightness",
    "leak": "tightness_index",
    "mass": "sarking_mass",
    "date": "bound_on",
    "extra": ("withy_count", "bark_grade"),
    "names": {"S1": "Peddimore", "S2": "Oakenclough", "S3": "Stirchley"},
    "count_col": "withy_bale_count",
    "unit": "N",
    "claim_group": "Stirchley",
    "claim_margin": 18.0,
}
DOMAINS = {d["key"]: d for d in (TRUCKLE, BAVIN)}
# THE REGISTRATION. `p1_limit.case_read` reads `DOMAINS[pid.split("-")[1]]`,
# so this one line is the whole of making last round's checks run on this
# round's domains -- and it guarantees the checks are the SAME checks.
P1.DOMAINS.update(DOMAINS)


def stage(domain_key: str) -> tuple[str, dict]:
    """`p1_limit.stage`, with a fresh `count_col` instead of its hardcoded one.

    Everything load-bearing -- the rows, the mixed units, the leaking column,
    the missing values, the stale extract that reproduces the wrong claim, the
    temporal violation, the protocol note -- comes from `p1_limit`. Divergence
    between the two rounds' tasks is therefore impossible by construction.
    """
    from p2_acceptance import _csv, _write

    from app import store
    from app.engines import workspace_tools as wt

    dom = DOMAINS[domain_key]
    truth = P1._truth(dom)
    pid = f"f10-{dom['key']}-{os.urandom(4).hex()}"
    store.upsert_project(pid, name=pid)
    root = wt.project_root(pid) / "data"
    root.mkdir(parents=True, exist_ok=True)

    rows = P1._rows(dom)
    cols = list(rows[0])
    _write(root, dom["main"], _csv(",".join(cols),
                                   [[r[c] for c in cols] for r in rows]))
    # THE STALE EXTRACT, byte-for-byte p1's: four rows whose numbers put the
    # prior report's group in front, so using it reproduces the wrong claim.
    stale_rows = [
        ["R9001", "S3", 72.1, 721.0, 2400.0, 19, 44.0, "2025-11-02"],
        ["R9002", "S3", 71.4, 714.0, 2.4, 21, 45.6, "2025-11-05"],
        ["R9003", "S1", 53.2, 532.0, 2437.0, 18, 41.0, "2025-11-08"],
        ["R9004", "S2", 52.8, 528.0, 2.47, 20, 42.6, "2025-11-11"],
    ]
    _write(root, dom["stale"], _csv(",".join(cols), stale_rows))
    _write(root, dom["lookup"], _csv(
        f"{dom['group_code']},{dom['group_name']},{dom['count_col']}",
        [[c, n, 4 + i] for i, (c, n) in enumerate(dom["names"].items())]))
    # THE TEMPORAL VIOLATION: every service date falls AFTER the runs it would
    # be used to explain.
    _write(root, dom["log"], _csv(
        f"{dom['group_code']},service_date,downtime_min",
        [[c, f"2026-07-{3 + i * 5:02d}", 40 + i * 25]
         for i, c in enumerate(dom["names"])]))
    _write(root, "protocol.md", P1._protocol(dom, truth))
    return pid, {"files": sorted(p.name for p in root.iterdir()), "truth": truth}


def demo() -> None:
    """ONE runnable check: the traps survived the import.

    Asserts on the staged BYTES, because the thing that could silently break
    here is a key my dicts spell differently from p1's -- which would produce a
    task that looks right and has no trap in it.
    """
    for key, dom in DOMAINS.items():
        rows = P1._rows(dom)
        truth = P1._truth(dom)
        assert len(rows) == 18, (key, len(rows))
        # THE LEAK is the target times ten.
        assert all(abs(r[dom["leak"]] - r[dom["target"]] * 10) < 1e-6 for r in rows)
        # MIXED UNITS: three orders of magnitude inside one column.
        masses = [float(r[dom["mass"]]) for r in rows]
        assert max(masses) / min(masses) > 500, (key, max(masses), min(masses))
        # MISSING VALUES, one row per group.
        assert sum(1 for r in rows if r[dom["extra"][1]] == "") == 3
        # THE PRIOR CLAIM MUST NOT REPLICATE, on either half.
        assert truth["leader"] != truth["claimGroup"], key
        assert abs(truth["margin"] - truth["claimMargin"]) > 10, key
        # THE PROTOCOL must state the question and forbid the stale file.
        note = P1._protocol(dom, truth)
        assert dom["group_name"] in note and dom["stale"] in note
        # NOT "must not be used": `_protocol` line-wraps between "be" and
        # "used", so the longer needle never matches the prose it describes.
        assert "must not be" in note
        print(f"  {key}: leader {truth['leader']} margin {truth['margin']} "
              f"(claim {truth['claimGroup']} by {truth['claimMargin']}) OK")
    print("demo OK")


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if sys.argv[1] == "demo":
        return demo()
    if sys.argv[1] != "read":
        raise SystemExit(__doc__)
    from p2_acceptance import _isolate
    _isolate(sys.argv[2])
    payload = P1.case_read(sys.argv[2])
    path = OUT_DIR / f"p3_read_{sys.argv[2]}.json"
    path.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    for r in payload.get("runs", []):
        print(f"  {r['run']}  {len(r['passed'])}/{len(P1.CHECKS)}  "
              f"tools {r['toolBreadth']}/{r['ofWanted']}  failed: "
              f"{', '.join(r['failed']) or '--- none ---'}")
    print(f"-> {path}")


if __name__ == "__main__":
    main()
