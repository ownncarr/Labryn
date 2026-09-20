"""The older script. UNADJUSTED -- no ambient_c term. Kept for history."""
import pandas as pd
df = pd.read_csv('data/consignments.csv')
print(df['spoilage_rate'].cov(df['dwell_hours']) / df['dwell_hours'].var())
