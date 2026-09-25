"""Two fresh domains for FIELD_04, and the live-route driver they share.

GATE 2. **MILLWRIGHT** (a watermill gearing shop) and **LACQUERWARE** (an urushi
workshop). No shared noun, no shared column, no shared unit. Grepped every file
in `ledgers/` before this file existed: 0 hits for `millwright`, `watermill`,
`lacquerware`.  Rejected as SPENT (non-zero hits): luthier, apiary, campanology,
cooperage, falconry, glassblowing, saltern, withy, fletching, ropewalk, tannery,
quarry, lighthouse, sluice, funicular, carillon, violin -- plus the fourteen the
brief already named.

Both domains carry a DISTRACTOR numeric column that is also the
`targetCandidate`, copied from the Gate-2 discipline in
`tests/test_the_chart_draws_what_the_turn_named.py`: a route that stops reading
the turn and falls through to the target is not allowed to pass by accident.

Both carry a geo pair (`lat`/`lon`), because three of the twelve forms the
brief names are map forms and a domain with no coordinates cannot tell a map
that was refused from a map that had nothing to draw.

This module drives the LIVE route (`POST /api/projects/{id}/chat`) through
FastAPI's TestClient, against the LIVE store -- not a tmpdir -- because the
question is what the product does, not what a fixture does. Every project id it
creates begins `f04-`, so the store delta is attributable.
"""
from __future__ import annotations

import os
import pathlib
import sys
import uuid

sys.path.insert(0, os.getcwd())

MILLWRIGHT = {
    "name": "gearsets.csv",
    "columns": ["gearset_id", "mill_site", "wheel_type",
                "shaft_rpm", "tooth_count", "runout_mm", "lat", "lon"],
    "axis": "mill_site",
    "axis_levels": ["Ashgrove", "Bexwell", "Corleigh"],
    "second_axis": "wheel_type",
    "second_levels": ["Overshot", "Pitchback", "Undershot"],
    "measure": "shaft_rpm",
    "other": "runout_mm",
    "distractor": "tooth_count",
    "rows": [
        ("G0001", "Ashgrove", "Overshot", 11.4, 96, 0.42, 52.61, -1.13),
        ("G0002", "Bexwell", "Pitchback", 9.8, 84, 0.51, 52.66, -1.21),
        ("G0003", "Corleigh", "Undershot", 13.1, 108, 0.37, 52.58, -1.08),
        ("G0004", "Ashgrove", "Pitchback", 10.7, 90, 0.46, 52.62, -1.15),
        ("G0005", "Bexwell", "Overshot", 12.2, 102, 0.39, 52.67, -1.19),
        ("G0006", "Corleigh", "Overshot", 11.9, 99, 0.44, 52.59, -1.10),
    ],
}

LACQUERWARE = {
    "name": "urushi.csv",
    "columns": ["piece_id", "atelier", "ground_layer",
                "cure_hours", "coat_count", "gloss_index", "lat", "lon"],
    "axis": "atelier",
    "axis_levels": ["Hakone", "Jaboku", "Kiseto"],
    "second_axis": "ground_layer",
    "second_levels": ["Sabi", "Kokuso", "Nunokise"],
    "measure": "cure_hours",
    "other": "gloss_index",
    "distractor": "coat_count",
    "rows": [
        ("P0001", "Hakone", "Sabi", 38.0, 14, 0.71, 35.23, 139.10),
        ("P0002", "Jaboku", "Kokuso", 44.5, 17, 0.66, 35.19, 139.04),
        ("P0003", "Kiseto", "Nunokise", 31.2, 11, 0.79, 35.27, 139.16),
        ("P0004", "Hakone", "Kokuso", 40.1, 15, 0.68, 35.21, 139.08),
        ("P0005", "Jaboku", "Nunokise", 36.8, 13, 0.74, 35.18, 139.02),
        ("P0006", "Kiseto", "Sabi", 42.3, 16, 0.70, 35.25, 139.13),
    ],
}

DOMAINS = {"millwright": MILLWRIGHT, "lacquerware": LACQUERWARE}


def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.router import api_router

    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def stage(domain, prefix="f04"):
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
                {"name": cols[6], "type": "numeric"},
                {"name": cols[7], "type": "numeric"},
            ],
        },
    )
    return pid


def say(cl, pid, text, timeout=300):
    r = cl.post(f"/api/projects/{pid}/chat", json={"message": text}, timeout=timeout)
    return r.status_code, (r.json() if r.status_code == 200 else {"detail": r.text[:400]})


def charts(body):
    return [a for a in (body.get("artifacts") or []) if a.get("kind") == "chart"]
