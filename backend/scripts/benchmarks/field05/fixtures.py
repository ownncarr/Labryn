"""Two fresh domains for FIELD_05, and the live-route driver they share.

GATE 2. **CHARCOAL** (a collier's earth-kiln burns) and **PARCHMENT** (a
parchmenter's hide lots). Every noun grepped against all 88 files in `ledgers/`
BEFORE this file existed -- 0 hits each for `charcoal`, `collier`, `kiln_id`,
`billet`, `cordwood`, `char_yield`, `hearth`, `parchment`, `parchmenter`,
`lunellum`, `folio_count`, `scrape_hours`, `opacity_pct`, `hide_lot`,
`flesher`, `stretch_mm`, `hearth_site`, `wood_kind`, `char_yield_kg`,
`billet_count`, `moisture_pct`, `burn_date`, `flesher_shop`, `skin_grade`,
`limed_on`, `burns.csv`, `hides.csv`. REJECTED as spent (non-zero): turbary,
kelp, puppet, marionette, dovecote, icehouse, limekiln, thatch, millinery,
bookbinding, vellum, cider, orchard, creamery, coppice -- plus millwright and
lacquerware, which FIELD_04 spent.

Both domains carry:
  * a DISTRACTOR numeric column that is also the profile's `targetCandidate`,
    so a route that stops reading the turn and falls through to the target
    cannot pass by accident (the discipline FIELD_04 copied from
    `tests/test_the_chart_draws_what_the_turn_named.py`);
  * a DATE column spanning two years, because one of the four claims under test
    is a TIME RANGE and a domain with one year cannot tell a range that was
    honoured from a range nobody read;
  * a categorical whose levels are named, because filters and exclusions are
    checked by whether the run touched the field at all.

UNLIKE FIELD_04 this drives the route against a TMPDIR: `WORKSPACE_ROOT` and
`LABRYNN_STATE_DIR` are repointed by `isolate()` BEFORE `app.config` is
imported, so the live corpus is untouched and `scripts/benchmarks/field05/
corpus.py` can prove it.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

CHARCOAL = {
    "key": "charcoal",
    "name": "burns.csv",
    "columns": ["burn_id", "hearth_site", "wood_kind", "char_yield_kg",
                "billet_count", "moisture_pct", "burn_date", "lat", "lon"],
    "axis": "hearth_site",
    "axis_levels": ["Ardsley", "Bewcastle", "Calderthwaite"],
    "second_axis": "wood_kind",
    "second_levels": ["Alder", "Birch", "Hornbeam"],
    "measure": "char_yield_kg",
    "other": "moisture_pct",
    "distractor": "billet_count",
    "date": "burn_date",
    "filter_level": "Alder",
    "rows": [
        ("B0001", "Ardsley", "Alder", 41.2, 310, 18.4, "2023-04-11", 54.61, -2.13),
        ("B0002", "Bewcastle", "Birch", 37.8, 288, 21.1, "2023-07-02", 54.66, -2.21),
        ("B0003", "Calderthwaite", "Hornbeam", 46.5, 351, 15.9, "2023-09-19", 54.58, -2.08),
        ("B0004", "Ardsley", "Birch", 39.4, 297, 19.7, "2024-03-05", 54.62, -2.15),
        ("B0005", "Bewcastle", "Alder", 43.1, 326, 17.2, "2024-06-23", 54.67, -2.19),
        ("B0006", "Calderthwaite", "Alder", 44.9, 340, 16.5, "2024-10-08", 54.59, -2.10),
    ],
}

PARCHMENT = {
    "key": "parchment",
    "name": "hides.csv",
    "columns": ["hide_lot", "flesher_shop", "skin_grade", "scrape_hours",
                "folio_count", "opacity_pct", "limed_on", "lat", "lon"],
    "axis": "flesher_shop",
    "axis_levels": ["Durnow", "Estrey", "Faldgate"],
    "second_axis": "skin_grade",
    "second_levels": ["Coarse", "Middling", "Uterine"],
    "measure": "scrape_hours",
    "other": "opacity_pct",
    "distractor": "folio_count",
    "date": "limed_on",
    "filter_level": "Uterine",
    "rows": [
        ("H0001", "Durnow", "Uterine", 6.4, 48, 0.72, "2023-02-14", 51.31, 0.52),
        ("H0002", "Estrey", "Coarse", 9.1, 36, 0.58, "2023-05-30", 51.28, 0.47),
        ("H0003", "Faldgate", "Middling", 7.7, 42, 0.65, "2023-11-21", 51.35, 0.61),
        ("H0004", "Durnow", "Coarse", 8.8, 39, 0.60, "2024-01-09", 51.32, 0.55),
        ("H0005", "Estrey", "Uterine", 5.9, 51, 0.74, "2024-04-17", 51.29, 0.49),
        ("H0006", "Faldgate", "Uterine", 6.2, 50, 0.71, "2024-08-26", 51.34, 0.58),
    ],
}

DOMAINS = {"charcoal": CHARCOAL, "parchment": PARCHMENT}


def isolate(tag: str = "field05") -> pathlib.Path:
    """Repoint the workspace and the state root at a tmpdir. Call FIRST.

    Before `app.config` is imported: `WORKSPACE_ROOT` is resolved at import and
    `state_root()` follows it, so an import that beat this call would have
    written the real corpus.
    """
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
    if "labrynn-field05" not in str(db):
        raise SystemExit(f"NOT ISOLATED: store would be {db}")
    if "labrynn-field05" not in str(settings.WORKSPACE_ROOT):
        raise SystemExit(f"NOT ISOLATED: workspace would be {settings.WORKSPACE_ROOT}")
    return db


def real_model() -> dict:
    """Make a REAL call, then read `describe_active_model`. In that order.

    `describe_active_model()` says `is_mock: True` until a real call is made,
    in both trees, so reading it first proves nothing.
    """
    from app.engines.llm_factory import describe_active_model, get_llm

    llm = get_llm()
    out = llm.invoke("Reply with exactly: PONG-5051")
    text = getattr(out, "content", out)
    info = describe_active_model()
    info["probe_reply"] = str(text)[:60]
    return info


def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.router import api_router

    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def stage(domain: dict, prefix: str = "f05") -> str:
    """A fresh project in the TMPDIR workspace holding `domain`."""
    from app import store
    from app.config import settings

    pid = f"{prefix}-{uuid.uuid4().hex[:8]}"
    path = settings.WORKSPACE_ROOT / pid / "data" / domain["name"]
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
                {"name": cols[6], "type": "date"},
                {"name": cols[7], "type": "numeric"},
                {"name": cols[8], "type": "numeric"},
            ],
        },
    )
    return pid


def say(cl, pid: str, text: str, timeout: int = 420) -> tuple[int, dict]:
    r = cl.post(f"/api/projects/{pid}/chat", json={"message": text}, timeout=timeout)
    return r.status_code, (r.json() if r.status_code == 200 else {"detail": r.text[:600]})


def dump(name: str, payload) -> pathlib.Path:
    out = pathlib.Path(__file__).with_name(name)
    out.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    return out
