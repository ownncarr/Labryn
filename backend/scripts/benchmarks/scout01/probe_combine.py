"""Would the two real files merge if the sidecar were excluded? This is the
question the sidecar bug currently hides."""
import io, sys
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, ".")
import pandas as pd
from app.engines import dataset_combine
D = Path("workspace/scout01-forge/data")
frames = [(p, pd.read_csv(p)) for p in
          (D / "co-emissions-per-capita.csv", D / "gdp-per-capita-worldbank.csv")]
for p, f in frames:
    print(p.name, f.shape, list(f.columns))
r = dataset_combine.combine(frames)
print("\ndecisions:")
for d in r.decisions:
    print("  ", d)
print("frame shape:", r.frame.shape)
print("cols:", list(r.frame.columns))
print(r.frame.head(3).to_string()[:700])
# Ground truth for metric 6/9: how many country-years SHOULD join?
a = frames[0][1].rename(columns={frames[0][1].columns[-1]: "co2"})
b = frames[1][1].rename(columns={frames[1][1].columns[-1]: "gdp"})
truth = a.merge(b[["Entity", "Year", "gdp"]], on=["Entity", "Year"], how="inner")
print("\nGROUND TRUTH inner join on (Entity, Year):", truth.shape)
print(" unique on right?", not b.duplicated(subset=["Entity", "Year"]).any())
