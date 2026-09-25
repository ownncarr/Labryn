"""Two fresh domains, no shared vocabulary. Gate 2 for BUILD_ARTIFACTS2.

SUGARBUSH  a maple sap house's tap register
PANTILE    a roof-tile kiln's firing register

Each carries a DISTRACTOR numeric column that is also the `targetCandidate`,
so falling through to the target is not a way to pass. `stage()` is imported
from the `delivery` probes rather than copied: one staging function, and a
second copy walking fewer steps is the bug class this round is about.
"""

SUGARBUSH = {
    "name": "taps.csv",
    "columns": ["tap_id", "sap_house", "tubing_grade",
                "sap_density", "thaw_hours", "boil_minutes"],
    "axis": "sap_house",
    "axis_levels": ["House Ridge", "House Hollow", "House Saddle"],
    "second_axis": "tubing_grade",
    "second_levels": ["mainline", "lateral", "dropline"],
    "measure": "sap_density",
    "other": "boil_minutes",
    "distractor": "thaw_hours",
    "rows": [
        ("P0001", "House Ridge", "mainline", 2.4, 31.0, 48.0),
        ("P0002", "House Hollow", "lateral", 1.9, 27.0, 55.0),
        ("P0003", "House Saddle", "dropline", 3.1, 35.0, 41.0),
        ("P0004", "House Ridge", "lateral", 2.8, 29.0, 52.0),
        ("P0005", "House Hollow", "mainline", 2.1, 24.0, 58.0),
        ("P0006", "House Saddle", "mainline", 3.3, 33.0, 44.0),
    ],
}

PANTILE = {
    "name": "tiles.csv",
    "columns": ["tile_id", "kiln_shed", "clay_body",
                "camber_mm", "bake_hours", "glaze_load"],
    "axis": "kiln_shed",
    "axis_levels": ["Shed Marl", "Shed Chalk", "Shed Flint"],
    "second_axis": "clay_body",
    "second_levels": ["terracotta", "stoneware", "earthenware"],
    "measure": "camber_mm",
    "other": "glaze_load",
    "distractor": "bake_hours",
    "rows": [
        ("K0001", "Shed Marl", "terracotta", 14.2, 18.0, 0.62),
        ("K0002", "Shed Chalk", "stoneware", 11.8, 22.0, 0.71),
        ("K0003", "Shed Flint", "earthenware", 16.5, 15.0, 0.55),
        ("K0004", "Shed Marl", "stoneware", 13.4, 20.0, 0.68),
        ("K0005", "Shed Chalk", "terracotta", 12.6, 25.0, 0.74),
        ("K0006", "Shed Flint", "terracotta", 17.1, 17.0, 0.59),
    ],
}

DOMAINS = [SUGARBUSH, PANTILE]
