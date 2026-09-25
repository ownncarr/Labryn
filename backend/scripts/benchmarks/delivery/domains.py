"""Two fresh domains, no shared vocabulary. Gate 2.

NEONWORK   a neon sign bender's tube register
PAPERVAT   a hand-mould papermaker's vat register

Each carries a DISTRACTOR numeric column that is also the `targetCandidate`,
so falling through to the target is not a way to pass.
"""

NEONWORK = {
    "name": "tubes.csv",
    "columns": ["tube_id", "bending_bench", "gas_fill",
                "electrode_temp_c", "bend_radius_mm", "soak_seconds"],
    "axis": "bending_bench",
    "axis_levels": ["Bench Alder", "Bench Birch", "Bench Cedar"],
    "second_axis": "gas_fill",
    "second_levels": ["argon", "krypton", "xenon"],
    "measure": "electrode_temp_c",
    "other": "soak_seconds",
    "distractor": "bend_radius_mm",
    "rows": [
        ("T0001", "Bench Alder", "argon", 612.0, 18.0, 4.1),
        ("T0002", "Bench Birch", "krypton", 588.5, 22.0, 3.7),
        ("T0003", "Bench Cedar", "xenon", 641.2, 15.0, 4.8),
        ("T0004", "Bench Alder", "krypton", 604.0, 20.0, 3.9),
        ("T0005", "Bench Birch", "argon", 597.3, 25.0, 4.2),
        ("T0006", "Bench Cedar", "argon", 633.8, 17.0, 4.6),
    ],
}

PAPERVAT = {
    "name": "sheets.csv",
    "columns": ["sheet_id", "vat_room", "deckle_pattern",
                "grammage_gsm", "drain_time_s", "couch_load_kpa"],
    "axis": "vat_room",
    "axis_levels": ["Room North", "Room South", "Room West"],
    "second_axis": "deckle_pattern",
    "second_levels": ["chainline", "laid", "wove"],
    "measure": "grammage_gsm",
    "other": "couch_load_kpa",
    "distractor": "drain_time_s",
    "rows": [
        ("S0001", "Room North", "laid", 94.0, 31.0, 2.2),
        ("S0002", "Room South", "wove", 88.5, 27.0, 2.6),
        ("S0003", "Room West", "chainline", 101.2, 35.0, 1.9),
        ("S0004", "Room North", "wove", 90.6, 29.0, 2.4),
        ("S0005", "Room South", "laid", 86.1, 24.0, 2.8),
        ("S0006", "Room West", "laid", 98.3, 33.0, 2.1),
    ],
}

DOMAINS = [NEONWORK, PAPERVAT]


def stage(store, workspace_root, project_id, domain):
    from pathlib import Path
    path = Path(workspace_root) / project_id / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = domain["columns"]
    store.upsert_project(
        project_id,
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["name"],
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
    return path
