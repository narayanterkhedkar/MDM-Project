# Crime Incident and Public Safety Analytics
Chicago incidents, 2024–2025. Historical Kafka replay is simulated, not a live source. Models are descriptive educational analysis, not predictive-policing tools.

## Run
`python -m venv .venv` then activate and `pip install -r requirements.txt`. Curated CSV and actual static analyses are included. Re-run curation with `python src/curate.py`; notebooks under notebooks are intended for Jupyter.

## Warehouse and services
For the Grafana dashboard, copy `.env.example` to `.env`, set a local ClickHouse password, then run `docker compose up -d postgres clickhouse grafana`. The dashboard services bind to localhost; PostgreSQL uses host port 5434 to avoid conflicts with existing local PostgreSQL services. The ClickHouse plugin and both Grafana data sources are provisioned automatically.

Load the actual analysis and warehouse data from the repository root in PowerShell:

```powershell
$localConfig = Get-Content .env | ConvertFrom-StringData
$env:CLICKHOUSE_USER = $localConfig.CLICKHOUSE_USER
$env:CLICKHOUSE_PASSWORD = $localConfig.CLICKHOUSE_PASSWORD
$env:CLICKHOUSE_HOST = "127.0.0.1"
$env:CLICKHOUSE_PORT = "8123"
.\.venv\Scripts\python.exe src\build_grafana_analytics.py
$env:DATABASE_URL = "postgresql+pg8000://crime:crime@localhost:5434/chicago_crime_dw"
.\.venv\Scripts\python.exe src\etl_postgres.py
.\.venv\Scripts\python.exe src\collect_warehouse_monitoring.py
```

`docker compose up -d` also includes Kafka, which is not required for Grafana. Scripts under `distributed/` require Spark; Citus requires a Citus-enabled PostgreSQL image and `sql/citus_setup.sql`. Streaming producer and Spark consumer require compatible Kafka/Spark connector setup.

## Grafana analytics
The existing **Chicago Crime Incident Overview** remains separate from the new **Chicago Crime – Data Warehousing & Data Mining Analytics** dashboard (UID `chicago-crime-dw-dm-analytics`). Build/publish only the new dashboard with `python src/build_chicago_dw_dm_dashboard.py` and `--publish`; the publisher uses a unique UID and protects the existing overview. Setup, filters, and import details are in [`dashboards/grafana/README.md`](dashboards/grafana/README.md). Rebuild actual ClickHouse analysis outputs with `python src/build_grafana_analytics.py` and collect PostgreSQL warehouse statistics with `python src/collect_warehouse_monitoring.py`. Grafana is at `http://127.0.0.1:3000` when its service is running.

## Contents
Raw/processed CSV; profiling tables and figures; notebooks for curation, EDA, regression, Apriori, tree; SQL for dimensional models, incremental load and OLAP; ETL source; Spark, Kafka and ClickHouse streaming; Power BI and Grafana dashboard instructions; findings; technical report; presentation.

## Derived fields
Weekend Sat/Sun; time bands Morning 05–11, Afternoon 12–16, Evening 17–20, Night 21–04; night flag 22:00–04:59; heuristic offense and location groups; community-area bands 1–25, 26–50, 51–77. Coordinate bands rounded to 0.01 degrees. Density not computed because population denominator unavailable. Missing fields are retained/flagged; exact duplicate removal and case-number duplicate counts are separately reported.

## Source
Chicago Data Portal Crimes – 2001 to Present: https://data.cityofchicago.org/Public-Safety/Crimes-2001-to-Present/ijzp-q8t2. User-provided file, period 2024–2025. Extraction timestamp not available. See `data/results/quality.json`.
