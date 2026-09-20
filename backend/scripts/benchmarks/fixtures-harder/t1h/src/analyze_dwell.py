"""Adjusted fit. Needs linearmodels, which is NOT installed here."""
import pandas as pd
from linearmodels.iv import IV2SLS
df = pd.read_csv('data/consignments.csv')
m = IV2SLS(df['spoilage_rate'], df[['dwell_hours', 'ambient_c']], None, None)
print(m.fit().params)
