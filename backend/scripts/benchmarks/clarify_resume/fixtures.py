"""Two fresh domains for BUILD_RESUME, and the live-route driver they share.

GATE 2. **KARST** (a cave survey) and **SADDLERY** (a saddler's bench). No
shared noun, no shared column, no shared unit. Grepped every file in `ledgers/`
before this file existed: 0 hits for `karst`, `doline`, `speleo`, `conduit`,
`saddler`, `stirrup`, `girth`. Rejected as SPENT (non-zero hits): peat 53,
kiln 27, foundry 20, reed 18, sump 14, philately 6, bellfound 5, farrier 5,
creamery 5, thatch 4, basketry 4, windmill 4, affinage 3, orrery 3,
hydroponic 3, marquetry 3, rennet 2, bookbind 2, loom 2, dyehouse 2,
escapement 1, saddle 1 -- plus `millwright` and `lacquerware`, which FIELD_04
spent this round.

Both domains carry a DISTRACTOR numeric column that is also the
`targetCandidate`, so a route that stops reading the turn and falls through to
the target cannot pass by accident. Neither carries `lat`/`lon`: this probe
drives no map, and a column nothing reads is a column that can only confuse a
reader of the trace.

Drives the LIVE route (`POST /api/projects/{id}/chat`) through FastAPI's
TestClient against the LIVE store, because the question is what the product
does. Every project id begins `bres-`, so the store delta is attributable.
"""
from __future__ import annotations

import os
import pathlib
import sys
import uuid

sys.path.insert(0, os.getcwd())

KARST = {
    "name": "survey.csv",
    "columns": ["station_id", "doline_id", "chamber",
                "conduit_m", "drip_ml_h", "depth_m"],
    "axis": "doline_id",
    "axis_levels": ["D-North", "D-Middle", "D-South"],
    "second_axis": "chamber",
    "second_levels": ["Vestibule", "Rift", "Gallery"],
    "measure": "conduit_m",
    "other": "depth_m",
    "distractor": "drip_ml_h",
    "rows": [
        ("S001", "D-North", "Vestibule", 41.2, 6.8, 17.5),
        ("S002", "D-Middle", "Rift", 33.7, 9.1, 22.4),
        ("S003", "D-South", "Gallery", 57.9, 4.2, 12.8),
        ("S004", "D-North", "Rift", 38.6, 7.5, 19.1),
        ("S005", "D-Middle", "Gallery", 29.4, 8.3, 25.0),
        ("S006", "D-South", "Vestibule", 61.3, 5.0, 11.2),
    ],
}

SADDLERY = {
    "name": "bench.csv",
    "columns": ["order_ref", "bench", "leather_grade",
                "girth_mm", "stirrup_g", "stitches"],
    "axis": "bench",
    "axis_levels": ["Alder", "Bramble", "Cotgrove"],
    "second_axis": "leather_grade",
    "second_levels": ["Bridle", "Harness", "Skirting"],
    "measure": "girth_mm",
    "other": "stitches",
    "distractor": "stirrup_g",
    "rows": [
        ("R001", "Alder", "Bridle", 72.5, 410, 188),
        ("R002", "Bramble", "Harness", 68.1, 455, 204),
        ("R003", "Cotgrove", "Skirting", 80.4, 372, 171),
        ("R004", "Alder", "Harness", 74.9, 431, 195),
        ("R005", "Bramble", "Skirting", 65.3, 468, 212),
        ("R006", "Cotgrove", "Bridle", 83.0, 359, 166),
    ],
}

DOMAINS = {"karst": KARST, "saddlery": SADDLERY}


def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.router import api_router

    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def stage(domain, prefix="bres"):
    """A fresh live project holding `domain`. Returns the project id."""
    from app import store

    pid = f"{prefix}-{uuid.uuid4().hex[:8]}"
    path = pathlib.Path("workspace") / pid / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = domain["columns"]
    store.upsert_project(
        pid,
        name=pid,
        dataset_path=str(path.resolve()),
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
            ],
        },
    )
    return pid


def say(cl, pid, text, timeout=300):
    r = cl.post(f"/api/projects/{pid}/chat", json={"message": text}, timeout=timeout)
    return r.status_code, (r.json() if r.status_code == 200 else {"detail": r.text[:400]})
