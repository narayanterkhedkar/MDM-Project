"""Load the curated incident data into the PostgreSQL star schema."""

import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

from curate import curate


ROOT = Path(__file__).resolve().parents[1]
URL = os.getenv(
    "DATABASE_URL",
    "postgresql+pg8000://crime:crime@localhost:5434/chicago_crime_dw",
)

SCHEMA_DDL = (
    """CREATE TABLE IF NOT EXISTS dim_date (
        date_key INT PRIMARY KEY,
        full_date DATE UNIQUE,
        day INT,
        day_name TEXT,
        week INT,
        month INT,
        quarter INT,
        year INT,
        is_weekend BOOLEAN
    )""",
    """CREATE TABLE IF NOT EXISTS dim_time (
        time_key INT PRIMARY KEY,
        hour INT,
        minute INT,
        time_band TEXT,
        UNIQUE(hour, minute)
    )""",
    """CREATE TABLE IF NOT EXISTS dim_crime_type (
        crime_type_key BIGSERIAL PRIMARY KEY,
        iucr TEXT,
        primary_type TEXT,
        description TEXT,
        fbi_code TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS dim_location (
        location_key BIGSERIAL PRIMARY KEY,
        district TEXT,
        beat TEXT,
        ward TEXT,
        community_area TEXT,
        location_description TEXT,
        latitude_band NUMERIC,
        longitude_band NUMERIC
    )""",
    """CREATE TABLE IF NOT EXISTS dim_incident_context (
        context_key BIGSERIAL PRIMARY KEY,
        domestic_flag BOOLEAN,
        arrest_flag BOOLEAN,
        night_flag BOOLEAN
    )""",
    """CREATE TABLE IF NOT EXISTS fact_crime_incident (
        incident_key BIGSERIAL PRIMARY KEY,
        source_id TEXT UNIQUE,
        date_key INT REFERENCES dim_date,
        time_key INT REFERENCES dim_time,
        crime_type_key BIGINT REFERENCES dim_crime_type,
        location_key BIGINT REFERENCES dim_location,
        context_key BIGINT REFERENCES dim_incident_context,
        incident_count INT DEFAULT 1,
        arrest_count INT DEFAULT 0,
        domestic_incident_count INT DEFAULT 0,
        night_incident_count INT DEFAULT 0,
        batch_id TEXT NOT NULL DEFAULT 'INITIAL_LOAD',
        load_timestamp TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_crime_type_natural
        ON dim_crime_type(iucr, primary_type, description, fbi_code)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_location_natural
        ON dim_location(district, beat, ward, community_area,
                        location_description, latitude_band, longitude_band)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_incident_context_natural
        ON dim_incident_context(domestic_flag, arrest_flag, night_flag)""",
    "CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_crime_incident(date_key)",
    "CREATE INDEX IF NOT EXISTS idx_fact_location ON fact_crime_incident(location_key)",
    "CREATE INDEX IF NOT EXISTS idx_fact_crime ON fact_crime_incident(crime_type_key)",
)

DIMENSION_LOADS = (
    """INSERT INTO dim_date
       (date_key, full_date, day, day_name, week, month, quarter, year, is_weekend)
       SELECT DISTINCT to_char("Date"::date, 'YYYYMMDD')::INT,
              "Date"::date, extract(day FROM "Date")::INT,
              to_char("Date", 'FMDay'), extract(week FROM "Date")::INT,
              extract(month FROM "Date")::INT,
              ((extract(month FROM "Date")::INT - 1) / 3) + 1,
              extract(year FROM "Date")::INT,
              extract(dow FROM "Date") IN (0, 6)
       FROM staging_crime
       ON CONFLICT DO NOTHING""",
    """INSERT INTO dim_time (time_key, hour, minute, time_band)
       SELECT DISTINCT extract(hour FROM "Date")::INT * 100
                    + extract(minute FROM "Date")::INT,
              extract(hour FROM "Date")::INT,
              extract(minute FROM "Date")::INT,
              "TimeBand"
       FROM staging_crime
       ON CONFLICT DO NOTHING""",
    """INSERT INTO dim_crime_type (iucr, primary_type, description, fbi_code)
       SELECT DISTINCT coalesce("IUCR", 'Unknown'),
              coalesce("Primary Type", 'Unknown'),
              coalesce("Description", 'Unknown'),
              coalesce("FBI Code", 'Unknown')
       FROM staging_crime
       ON CONFLICT DO NOTHING""",
    """INSERT INTO dim_location
       (district, beat, ward, community_area, location_description,
        latitude_band, longitude_band)
       SELECT DISTINCT coalesce("District"::text, 'Unknown'),
              coalesce("Beat"::text, 'Unknown'),
              coalesce("Ward"::text, 'Unknown'),
              coalesce("Community Area"::text, 'Unknown'),
              coalesce("Location Description", 'Unknown'),
              coalesce("LatitudeBand", 0), coalesce("LongitudeBand", 0)
       FROM staging_crime
       ON CONFLICT DO NOTHING""",
    """INSERT INTO dim_incident_context
       (domestic_flag, arrest_flag, night_flag)
       SELECT DISTINCT coalesce("DomesticFlag", false),
              coalesce("ArrestFlag", false),
              coalesce("IsNightIncident", false)
       FROM staging_crime
       ON CONFLICT DO NOTHING""",
)

FACT_LOAD = """INSERT INTO fact_crime_incident
    (source_id, date_key, time_key, crime_type_key, location_key, context_key,
     incident_count, arrest_count, domestic_incident_count, night_incident_count)
    SELECT s."ID"::text, d.date_key, t.time_key, c.crime_type_key,
           l.location_key, x.context_key, 1,
           coalesce(s."Arrest", false)::INT,
           coalesce(s."Domestic", false)::INT,
           coalesce(s."IsNightIncident", false)::INT
    FROM staging_crime s
    JOIN dim_date d ON d.full_date = s."Date"::date
    JOIN dim_time t ON t.hour = extract(hour FROM s."Date")::INT
                   AND t.minute = extract(minute FROM s."Date")::INT
    JOIN dim_crime_type c
      ON c.iucr = coalesce(s."IUCR", 'Unknown')
     AND c.primary_type = coalesce(s."Primary Type", 'Unknown')
     AND c.description = coalesce(s."Description", 'Unknown')
     AND c.fbi_code = coalesce(s."FBI Code", 'Unknown')
    JOIN dim_location l
      ON l.district = coalesce(s."District"::text, 'Unknown')
     AND l.beat = coalesce(s."Beat"::text, 'Unknown')
     AND l.ward = coalesce(s."Ward"::text, 'Unknown')
     AND l.community_area = coalesce(s."Community Area"::text, 'Unknown')
     AND l.location_description = coalesce(s."Location Description", 'Unknown')
     AND l.latitude_band = coalesce(s."LatitudeBand", 0)
     AND l.longitude_band = coalesce(s."LongitudeBand", 0)
    JOIN dim_incident_context x
      ON x.domestic_flag = coalesce(s."DomesticFlag", false)
     AND x.arrest_flag = coalesce(s."ArrestFlag", false)
     AND x.night_flag = coalesce(s."IsNightIncident", false)
    ON CONFLICT (source_id) DO NOTHING"""


def main():
    raw = pd.read_csv(ROOT / "data" / "raw" / "source.csv", low_memory=False)
    clean, audit = curate(raw)
    engine = create_engine(URL)
    insert_batch_size = min(1000, max(1, 60000 // len(clean.columns)))
    clean.to_sql(
        "staging_crime",
        engine,
        if_exists="replace",
        index=False,
        chunksize=insert_batch_size,
        method="multi",
    )
    print(f"Loaded {len(clean):,} rows to PostgreSQL staging.")

    with engine.begin() as connection:
        for statement in SCHEMA_DDL:
            connection.execute(text(statement))
        for statement in DIMENSION_LOADS:
            connection.execute(text(statement))
        connection.execute(text(FACT_LOAD))
        compatibility_sql = ROOT / "sql" / "grafana_postgres_views.sql"
        for statement in compatibility_sql.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                connection.execute(text(statement))
    engine.dispose()
    print("PostgreSQL ETL complete.", audit)


if __name__ == "__main__":
    main()
