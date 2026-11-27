"""Collect live PostgreSQL warehouse counts and status into ClickHouse for Grafana."""

import os
import subprocess
from datetime import datetime

import clickhouse_connect
import numpy as np


PG_CONTAINER = os.getenv("WAREHOUSE_POSTGRES_CONTAINER")
PG_DATABASE = os.getenv("WAREHOUSE_POSTGRES_DATABASE", "chicago_crime_dw")
PG_USER = os.getenv("WAREHOUSE_POSTGRES_USER", "crime")
CH_DATABASE = "crime_analytics"


def psql(sql, separator="\t"):
    command = (
        ["docker", "exec", PG_CONTAINER]
        if PG_CONTAINER
        else ["docker", "compose", "exec", "-T", "postgres"]
    )
    command.extend(
        [
            "psql",
            "-U",
            PG_USER,
            "-d",
            PG_DATABASE,
            "-X",
            "-A",
            "-t",
            "-F",
            separator,
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
        ]
    )
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def main():
    client = clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "127.0.0.1"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        username=os.getenv("CLICKHOUSE_USER", "default"),
        password=os.getenv("CLICKHOUSE_PASSWORD", ""),
        database=CH_DATABASE,
    )
    table_names = [
        "dw.dimdate",
        "dw.dimtime",
        "dw.dimcrimetype",
        "dw.dimlocation",
        "dw.dimincidentcontext",
        "dw.factcrimeincident",
        "dw.factareadailypublicsafety",
    ]
    union = " UNION ALL ".join(
        f"SELECT '{name}' AS table_name, count(*)::bigint AS records FROM {name}"
        for name in table_names
    )
    table_counts = [
        (name, int(count)) for name, count in
        (line.split("\t") for line in psql(union).splitlines() if line)
    ]
    fact_rows = dict(table_counts)["dw.factcrimeincident"]
    stage_rows = int(psql("SELECT count(*) FROM staging.stg_crimes"))
    source_rows = int(
        client.query(
            "SELECT toUInt64(metric_value) FROM crime_analytics.preprocessing_summary "
            "WHERE metric_name='original_rows'"
        ).result_rows[0][0]
    )
    orphaned = int(
        psql(
            """SELECT count(*)
               FROM dw.factcrimeincident f
               LEFT JOIN dw.dimdate d ON f.datekey=d.datekey
               LEFT JOIN dw.dimtime t ON f.timekey=t.timekey
               LEFT JOIN dw.dimcrimetype c ON f.crimetypekey=c.crimetypekey
               LEFT JOIN dw.dimlocation l ON f.locationkey=l.locationkey
               LEFT JOIN dw.dimincidentcontext i ON f.contextkey=i.contextkey
               WHERE d.datekey IS NULL OR t.timekey IS NULL
                  OR c.crimetypekey IS NULL OR l.locationkey IS NULL
                  OR i.contextkey IS NULL"""
        )
    )
    citus_installed = int(
        psql("SELECT count(*) FROM pg_extension WHERE extname='citus'")
    ) > 0
    batches = [
        tuple(line.split("\t"))
        for line in psql(
            "SELECT batch_id,count(*) FROM dw.factcrimeincident "
            "GROUP BY batch_id ORDER BY batch_id"
        ).splitlines()
        if line
    ]
    duration_query = """WITH started AS MATERIALIZED
        (SELECT clock_timestamp() AS t),
    grouped AS MATERIALIZED
        (SELECT l.district, sum(f.incidentcount) AS incidents, s.t
         FROM dw.factcrimeincident f
         JOIN dw.dimlocation l ON f.locationkey=l.locationkey
         CROSS JOIN started s
         GROUP BY l.district,s.t)
    SELECT round((extract(epoch FROM clock_timestamp()-min(t))*1000)::numeric,3),
           count(*)
    FROM grouped"""
    duration_ms, groups = psql(duration_query).split("\t")
    district_rows = [
        (district, int(count))
        for district, count in (
            line.split("\t")
            for line in psql(
                """SELECT coalesce(l.district,'Unknown'),count(*)
                   FROM dw.factcrimeincident f
                   JOIN dw.dimlocation l ON f.locationkey=l.locationkey
                   GROUP BY l.district ORDER BY l.district"""
            ).splitlines()
            if line
        )
    ]
    district_counts = np.asarray([count for _, count in district_rows], dtype=float)
    skew_ratio = (
        float(district_counts.max() / district_counts.mean())
        if len(district_counts) and district_counts.mean()
        else 0.0
    )
    coefficient_variation = (
        float(district_counts.std() / district_counts.mean())
        if len(district_counts) and district_counts.mean()
        else 0.0
    )
    rows = []

    def add(name, dimension, value, status, source, detail):
        rows.append((name, dimension, value, status, source, detail, datetime.now()))

    for name, count in table_counts:
        add("warehouse_table_rows", name, count, "measured", "PostgreSQL dw schema", "Current table row count.")
    add("source_rows", "data/raw/source.csv", source_rows, "measured", "ClickHouse preprocessing profile", "Row count from the original supplied CSV.")
    add("staging_rows", "staging.stg_crimes", stage_rows, "measured", "PostgreSQL staging schema", "Current staging table row count.")
    add("fact_rows", "dw.factcrimeincident", fact_rows, "measured", "PostgreSQL dw schema", "Current incident fact table row count.")
    source_delta = fact_rows - source_rows
    add(
        "source_to_fact_delta",
        "source_csv_to_fact",
        source_delta,
        "pass" if source_delta == 0 else "mismatch",
        "ClickHouse source count versus PostgreSQL fact count",
        "A non-zero value requires reconciliation; this snapshot observed different totals.",
    )
    stage_delta = fact_rows - stage_rows
    add(
        "stage_to_fact_delta",
        "staging_to_fact",
        stage_delta,
        "pass" if stage_delta == 0 else "mismatch",
        "PostgreSQL staging and fact tables",
        "A zero delta means stage and fact row counts match.",
    )
    add(
        "orphaned_foreign_keys",
        "dw.factcrimeincident",
        orphaned,
        "pass" if orphaned == 0 else "fail",
        "PostgreSQL foreign-key join audit",
        "Fact rows missing one or more related dimension keys.",
    )
    add(
        "citus_extension_present",
        "PostgreSQL",
        int(citus_installed),
        "available" if citus_installed else "not_configured",
        "pg_extension",
        "Citus extension presence in the active warehouse database.",
    )
    add(
        "postgres_aggregation_duration_ms",
        "fact_by_district",
        float(duration_ms),
        "measured",
        "PostgreSQL timed aggregate query",
        f"Wall-clock duration for the district aggregation; {groups} groups returned.",
    )
    add(
        "citus_aggregation_duration_ms",
        "fact_by_district",
        None,
        "not_configured" if not citus_installed else "not_benchmarked",
        "Citus",
        "No Citus benchmark is reported unless a distributed Citus deployment is active.",
    )
    add(
        "etl_execution_duration_seconds",
        "warehouse_load",
        None,
        "not_recorded",
        "PostgreSQL load timestamps",
        "The source records one timestamp per batch; it does not record ETL start/end duration.",
    )
    for batch_id, count in batches:
        add(
            "etl_batch_rows",
            batch_id,
            int(count),
            "measured",
            "PostgreSQL fact load batch_id",
            "Current incident facts attributed to this batch.",
        )
    for district, count in district_rows:
        add(
            "fact_rows_by_district",
            district,
            count,
            "measured",
            "PostgreSQL fact and location join",
            "This is volume distribution by district, not Citus shard distribution.",
        )
    add(
        "district_volume_max_to_mean",
        "PostgreSQL fact",
        skew_ratio,
        "measured",
        "PostgreSQL district counts",
        "Maximum district record count divided by mean district record count; not shard skew.",
    )
    add(
        "district_volume_coefficient_of_variation",
        "PostgreSQL fact",
        coefficient_variation,
        "measured",
        "PostgreSQL district counts",
        "Standard deviation divided by mean across district record counts; not shard skew.",
    )
    client.command(
        f"""CREATE TABLE IF NOT EXISTS {CH_DATABASE}.warehouse_monitoring
        (
            metric_name LowCardinality(String),
            dimension_value String,
            metric_value Nullable(Float64),
            status LowCardinality(String),
            source String,
            detail String,
            observed_at DateTime DEFAULT now()
        )
        ENGINE = ReplacingMergeTree
        ORDER BY (metric_name, dimension_value)"""
    )
    client.command(f"TRUNCATE TABLE {CH_DATABASE}.warehouse_monitoring")
    client.insert(
        f"{CH_DATABASE}.warehouse_monitoring",
        rows,
        column_names=[
            "metric_name",
            "dimension_value",
            "metric_value",
            "status",
            "source",
            "detail",
            "observed_at",
        ],
    )
    print(f"Stored {len(rows)} live warehouse monitoring records.")
    print(
        f"Source={source_rows:,}; staging={stage_rows:,}; fact={fact_rows:,}; "
        f"FK orphans={orphaned:,}; Citus={'installed' if citus_installed else 'not configured'}."
    )
    client.close()


if __name__ == "__main__":
    main()
