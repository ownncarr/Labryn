"""Forge metrics 8/9/10: drive DatasetSynthesisEngine on TWO real published
files that genuinely need merging on (country, year)."""
import io, json, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
from app.engines import acquire
import app.engines.workspace_tools as wt

PID = "scout01-forge"
wt.project_root(PID).mkdir(parents=True, exist_ok=True)
URLS = [
    "https://ourworldindata.org/grapher/co-emissions-per-capita.csv?v=1&csvType=full",
    "https://ourworldindata.org/grapher/gdp-per-capita-worldbank.csv?v=1&csvType=full",
]
for u in URLS:
    try:
        path, prov = acquire.download(u, PID)
        print("DOWNLOADED", path, "bytes=", prov.sizeBytes, "licence=", repr(prov.licence),
              "lastMod=", repr(prov.lastModified))
        print("  verify:", json.dumps(acquire.verify(path), default=str)[:300])
    except Exception as e:
        print("FAILED", u, type(e).__name__, str(e)[:200])

from app.engines.dataset_synthesis_engine import DatasetSynthesisEngine as E
print("\n== discover_sources ==", [p.name for p in E.discover_sources(PID)])
OBJ = ("Build a dataset of annual CO2 emissions per capita and GDP per capita per "
       "country from 1990 to 2023, one row per country-year.")
try:
    res = E.synthesize_dataset(OBJ, project_id=PID)
    lin = res.lineage
    print("\n== LINEAGE ==")
    print(" rows=", lin.total_records, "cols=", lin.total_columns)
    print(" sources=", [s.model_dump() for s in lin.sources])
    print(" entity_resolutions=", [r.model_dump() for r in lin.entity_resolutions])
    print(" transformations=", lin.transformations)
    print(" validations=", lin.validations)
    print(" satisfied=", lin.satisfied_features)
    print(" UNSATISFIED=", lin.unsatisfied_features)
    print(" metrics=", json.dumps(lin.metrics, default=str)[:600])
    print(" checks=", json.dumps(lin.checks, default=str)[:600])
    print(" csv=", res.csvFilePath)
    import pandas as pd
    df = pd.read_csv(res.csvFilePath)
    print(" HEAD:\n", df.head(4).to_string()[:900])
    print(" SHAPE:", df.shape, "COLS:", list(df.columns)[:15])
except Exception as e:
    print("SYNTH FAILED:", type(e).__name__, str(e)[:600])
