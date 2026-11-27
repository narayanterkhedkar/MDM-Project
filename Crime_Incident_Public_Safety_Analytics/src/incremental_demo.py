import pandas as pd
from pathlib import Path
df=pd.read_csv('data/processed/curated.csv',low_memory=False);df['Date']=pd.to_datetime(df.Date)
last_month=df.Date.max().to_period('M')
initial=df[df.Date.dt.to_period('M')!=last_month].copy();incremental=df[df.Date.dt.to_period('M')==last_month].copy()
initial.to_csv('data/processed/initial_load.csv',index=False);incremental.to_csv('data/processed/incremental_period.csv',index=False)
print(f'Initial rows={len(initial):,}; held-back period={last_month}; incremental rows={len(incremental):,}')
