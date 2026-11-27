# Chicago Crime Analytics in Grafana

The dashboards use the project's actual curated dataset, ClickHouse analysis
outputs, and PostgreSQL warehouse. They do not contain fabricated KPI or model
values.

For a local full-dashboard setup, copy `.env.example` to `.env`, set
`CLICKHOUSE_PASSWORD`, and start the dashboard services with
`docker compose up -d postgres clickhouse grafana`. The ClickHouse plugin and
the `crime-clickhouse` and `crime-postgres` data sources are provisioned by
Compose. Dashboard JSON files are loaded automatically. PostgreSQL is exposed
on host port 5434 to avoid conflicts with an
existing local server.

## Required separate dashboards

1. **Chicago Crime Incident Overview** (existing, UID
   `chicago-crime-overview`): preserved as its own dashboard.
2. **Chicago Crime – Data Warehousing & Data Mining Analytics** (new, UID
   `chicago-crime-dw-dm-analytics`): [open in Grafana](http://127.0.0.1:3000/d/chicago-crime-dw-dm-analytics).

Build the new dashboard without touching the existing overview:

```powershell
.\.venv\Scripts\python.exe src\build_chicago_dw_dm_dashboard.py
```

To publish only the new dashboard, set Grafana credentials in the current
PowerShell session and run:

```powershell
$env:GRAFANA_URL = "http://127.0.0.1:3000"
$env:GRAFANA_USER = "admin"
$secure = Read-Host "Grafana password" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $env:GRAFANA_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    .\.venv\Scripts\python.exe src\build_chicago_dw_dm_dashboard.py --publish
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    Remove-Item Env:\GRAFANA_PASSWORD -ErrorAction SilentlyContinue
}
```

The publisher uses a new UID and refuses to overwrite a dashboard with a
different title. Its collapsible rows cover preprocessing, all three warehouse
models, association mining, three regression models plus comparison, and
decision-tree classification. The global time picker and compatible year,
month, district, community-area, crime-type, weekday, and time-band filters
apply to event-level panels. Stored full-run mining and holdout metrics do not
retrain when filters change.

The legacy [overview JSON](chicago-crime-overview.json) matches the existing
dashboard. The general-purpose legacy publisher now skips its reserved UID;
use the dedicated builder above for the new consolidated dashboard.

## Dashboard navigation

1. Chicago Crime Incident Overview (`chicago-crime-overview.json`)
2. Crime Type Analytics (`crime-type-analytics.json`)
3. Geographic Analytics (`geographic-analytics.json`)
4. Temporal Analytics (`temporal-analytics.json`)
5. Arrest and Domestic Analytics (`arrest-domestic-analytics.json`)
6. Location Description Analytics (`location-description-analytics.json`)
7. Data Preprocessing and Quality (`data-preprocessing-quality.json`)
8. Data Warehouse Architecture and Performance (`data-warehouse-architecture.json`)
9. Association Rule Mining (`association-rule-mining.json`)
10. Regression Analysis - Three Models (`regression-three-models.json`)
11. Decision Tree Classification (`decision-tree-classification.json`)
12. Real-Time Crime Monitoring (`real-time-crime-monitoring.json`)
13. Ten Mandatory Analytical Findings (`ten-analytical-findings.json`)

## Build or refresh the analytics

Run commands from the repository root in PowerShell. Use credentials for the
local services; do not commit them to the repository.

```powershell
$localConfig = Get-Content .env | ConvertFrom-StringData
$env:CLICKHOUSE_HOST = "127.0.0.1"
$env:CLICKHOUSE_PORT = "8123"
$env:CLICKHOUSE_USER = $localConfig.CLICKHOUSE_USER
$env:CLICKHOUSE_PASSWORD = $localConfig.CLICKHOUSE_PASSWORD

.\.venv\Scripts\python.exe src\build_grafana_analytics.py
.\.venv\Scripts\python.exe src\etl_postgres.py
.\.venv\Scripts\python.exe src\collect_warehouse_monitoring.py
.\.venv\Scripts\python.exe src\build_grafana_dashboards.py
```

The analytics builder reads `data\processed\curated.csv`, replaces the
ClickHouse analysis outputs, and writes measured preprocessing, Apriori and
FP-Growth, chronological regression, and chronological decision-tree results.
The warehouse collector reads the existing PostgreSQL warehouse through its
Docker container and writes the monitoring results to ClickHouse. It requires
Docker and the configured local warehouse container.

The PostgreSQL ETL creates the `dw` views used by Grafana over the project's
star-schema tables. For a normal refresh, omit `--skip-load` so ClickHouse
derived outputs match the current curated file.

## Configure Grafana data sources

Grafana must be able to reach both databases and have the ClickHouse plugin
installed. Configure these datasource UIDs because the dashboards reference
them directly:

| Datasource UID | Type | Database/schema |
| --- | --- | --- |
| `crime-clickhouse` | ClickHouse | `crime_analytics` |
| `crime-postgres` | PostgreSQL | `chicago_crime_dw`, schema `dw` |

Use a read-only account for Grafana. The PostgreSQL datasource needs `SELECT`
on the `dw` warehouse tables and the ClickHouse datasource needs `SELECT` on
the `crime_analytics` tables and views. Keep database writer credentials
separate from Grafana's read-only credentials.

## Generate the legacy analysis dashboards

The legacy builder continues to generate the separate analysis dashboards and
deliberately skips `chicago-crime-overview` to protect the existing overview:

```powershell
.\.venv\Scripts\python.exe src\build_grafana_dashboards.py
```

You can import a JSON through **Dashboards → New → Import**. For the new
consolidated dashboard, import
`chicago-crime-data-warehousing-data-mining.json` or use its dedicated
publisher above.

## Interpreting results and limitations

- The preprocessing page distinguishes exact duplicates from repeated case
  numbers and surfaces missing geography; these are measured characteristics,
  not assumed cleaning outcomes.
- Association rules use support of at least 1% and confidence of at least 25%.
  Apriori and FP-Growth are reported separately; memory use is blank when it
  was not measured.
- Regression and classification outputs are trained and evaluated by Python
  scikit-learn with chronological train/test splits. Date dashboard filters
  filter displayed rows; they do not retrain stored models.
- Decision-tree classification describes recorded arrest outcomes for
  educational analysis. It is not individual-level crime prediction.
- Warehouse source-to-fact reconciliation, Citus availability, ETL duration,
  query timing, and skew are displayed from collected database/audit results.
  Missing audit data and unavailable Citus are shown as such, never filled
  with estimates.
- The monitoring dashboard shows historical records. Kafka streaming is a
  simulated replay in this project, not a live Chicago data feed.
