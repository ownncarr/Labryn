#!/usr/bin/env python3
# =====================================================================
# LABRYN AUTONOMOUS RESEARCH REPRODUCTION SCRIPT
# Project: curl-test-proj
# =====================================================================
import os, sys
import pandas as pd
import numpy as np

DATASET_PATH = None
print(f'Loading research dataset from {DATASET_PATH}...')

# --- Step 3: Sandbox Execution: Cross-tabulation & Feature Variance ---
import pandas as pd
import numpy as np
import os

# 1. Load dataset
df = pd.read_csv(DATASET_PATH)
target = 'churn'
feature = 'support_tickets_pending'

print('--- Dataset Shape ---')
print(df.shape)

if feature in df.columns and target in df.columns:
    print(f'--- Cross Tabulation: {feature} vs {target} ---')
    if df[feature].nunique() <= 10:
        grouped = df.groupby(feature)[target].agg(['count', 'mean']).reset_index()
        print(grouped.to_string(index=False))
    else:
        corr = df[[feature, target]].corr().iloc[0, 1]
        print(f'Pearson Correlation between {feature} and {target}: {corr:.4f}')
else:
    print('Target or feature not directly found in raw columns, calculating overall summary:')
    print(df.describe().to_string())

