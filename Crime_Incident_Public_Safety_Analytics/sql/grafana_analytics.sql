CREATE DATABASE IF NOT EXISTS crime_analytics;

CREATE TABLE IF NOT EXISTS crime_analytics.preprocessing_profile
(
    column_name String,
    data_type String,
    missing_count UInt64,
    missing_percent Float64,
    unique_count UInt64,
    row_count UInt64
)
ENGINE = ReplacingMergeTree
ORDER BY column_name;

CREATE TABLE IF NOT EXISTS crime_analytics.preprocessing_summary
(
    metric_name LowCardinality(String),
    metric_value Float64,
    unit String,
    detail String
)
ENGINE = ReplacingMergeTree
ORDER BY metric_name;

CREATE TABLE IF NOT EXISTS crime_analytics.preprocessing_pipeline
(
    stage_order UInt8,
    stage LowCardinality(String),
    input_rows UInt64,
    output_rows UInt64,
    removed_rows UInt64,
    status LowCardinality(String),
    description String
)
ENGINE = ReplacingMergeTree
ORDER BY stage_order;

CREATE TABLE IF NOT EXISTS crime_analytics.preprocessing_feature_distribution
(
    attribute LowCardinality(String),
    category String,
    record_count UInt64
)
ENGINE = ReplacingMergeTree
ORDER BY (attribute, category);

CREATE TABLE IF NOT EXISTS crime_analytics.association_run_metrics
(
    algorithm LowCardinality(String),
    execution_seconds Float64,
    frequent_itemsets UInt64,
    rules_discovered UInt64,
    min_support Float64,
    min_confidence Float64,
    memory_mb Nullable(Float64),
    run_timestamp DateTime DEFAULT now()
)
ENGINE = ReplacingMergeTree
ORDER BY algorithm;

CREATE TABLE IF NOT EXISTS crime_analytics.association_itemsets
(
    algorithm LowCardinality(String),
    itemset String,
    itemset_size UInt8,
    support Float64
)
ENGINE = ReplacingMergeTree
ORDER BY (algorithm, itemset_size, itemset);

CREATE TABLE IF NOT EXISTS crime_analytics.association_rules
(
    algorithm LowCardinality(String),
    rule_id String,
    antecedent String,
    consequent String,
    support Float64,
    confidence Float64,
    lift Float64,
    conviction Float64,
    crime_type_filter String,
    district_filter String,
    time_band_filter String,
    interpretation String
)
ENGINE = ReplacingMergeTree
ORDER BY (algorithm, rule_id);

CREATE TABLE IF NOT EXISTS crime_analytics.regression_metrics
(
    model LowCardinality(String),
    metric LowCardinality(String),
    value Float64,
    train_rows UInt64,
    test_rows UInt64,
    cutoff_date Date,
    alpha Nullable(Float64)
)
ENGINE = ReplacingMergeTree
ORDER BY (model, metric);

CREATE TABLE IF NOT EXISTS crime_analytics.regression_predictions
(
    model LowCardinality(String),
    event_date Date,
    district String,
    actual Float64,
    predicted Float64,
    residual Float64
)
ENGINE = ReplacingMergeTree
ORDER BY (model, event_date, district);

CREATE TABLE IF NOT EXISTS crime_analytics.regression_coefficients
(
    model LowCardinality(String),
    feature String,
    coefficient Float64
)
ENGINE = ReplacingMergeTree
ORDER BY (model, feature);

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_metrics
(
    configuration LowCardinality(String),
    max_depth Nullable(UInt16),
    min_samples_split UInt32,
    min_samples_leaf UInt32,
    metric LowCardinality(String),
    value Float64,
    train_rows UInt64,
    test_rows UInt64
)
ENGINE = ReplacingMergeTree
ORDER BY (configuration, metric);

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_predictions
(
    source_id UInt64,
    event_date Date,
    district String,
    crime_type String,
    actual UInt8,
    predicted UInt8,
    arrest_probability Float64
)
ENGINE = ReplacingMergeTree
ORDER BY (event_date, source_id);

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_confusion
(
    actual_label String,
    predicted_label String,
    record_count UInt64
)
ENGINE = ReplacingMergeTree
ORDER BY (actual_label, predicted_label);

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_report
(
    class_label String,
    precision Float64,
    recall Float64,
    f1_score Float64,
    support UInt64
)
ENGINE = ReplacingMergeTree
ORDER BY class_label;

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_feature_importance
(
    feature String,
    importance Float64
)
ENGINE = ReplacingMergeTree
ORDER BY feature;

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_nodes
(
    node_id UInt32,
    parent_node Int32,
    depth UInt16,
    split_feature String,
    threshold Float64,
    left_child Int32,
    right_child Int32,
    samples UInt64,
    gini Float64,
    predicted_class String
)
ENGINE = ReplacingMergeTree
ORDER BY node_id;

CREATE TABLE IF NOT EXISTS crime_analytics.decision_tree_paths
(
    path_id UInt8,
    actual_label String,
    predicted_label String,
    arrest_probability Float64,
    explanation String
)
ENGINE = ReplacingMergeTree
ORDER BY path_id;

CREATE TABLE IF NOT EXISTS crime_analytics.analytical_findings
(
    finding_order UInt8,
    finding String,
    value String,
    detail String
)
ENGINE = ReplacingMergeTree
ORDER BY finding_order;

CREATE TABLE IF NOT EXISTS crime_analytics.warehouse_monitoring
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
ORDER BY (metric_name, dimension_value);

CREATE OR REPLACE VIEW crime_analytics.dim_date AS
SELECT
    toUInt32(toYYYYMMDD(toDate(event_time))) AS date_key,
    toDate(event_time) AS full_date,
    toDayOfMonth(event_time) AS day,
    multiIf(
        toDayOfWeek(event_time) = 1, 'Monday',
        toDayOfWeek(event_time) = 2, 'Tuesday',
        toDayOfWeek(event_time) = 3, 'Wednesday',
        toDayOfWeek(event_time) = 4, 'Thursday',
        toDayOfWeek(event_time) = 5, 'Friday',
        toDayOfWeek(event_time) = 6, 'Saturday',
        'Sunday'
    ) AS day_name,
    toDayOfWeek(event_time) - 1 AS day_of_week,
    toWeek(event_time) AS week,
    toMonth(event_time) AS month,
    toQuarter(event_time) AS quarter,
    toYear(event_time) AS year,
    toUInt8(is_weekend) AS is_weekend
FROM crime_analytics.incidents
GROUP BY date_key, full_date, day, day_name, day_of_week, week, month, quarter, year, is_weekend;

CREATE OR REPLACE VIEW crime_analytics.dim_time AS
SELECT
    toUInt16(hour * 100 + minute) AS time_key,
    hour,
    minute,
    time_band
FROM crime_analytics.incidents
GROUP BY time_key, hour, minute, time_band;

CREATE OR REPLACE VIEW crime_analytics.dim_crime_type AS
SELECT
    CAST(cityHash64(iucr, crime_type, description, fbi_code), 'UInt64') AS crime_type_key,
    iucr,
    crime_type,
    description,
    fbi_code,
    crime_category_group
FROM crime_analytics.incidents
GROUP BY crime_type_key, iucr, crime_type, description, fbi_code, crime_category_group;

CREATE OR REPLACE VIEW crime_analytics.dim_location AS
SELECT
    CAST(cityHash64(district, beat, ifNull(toString(ward), 'Unknown'), ifNull(toString(community_area), 'Unknown'), location_description, location_group, ifNull(toString(round(latitude, 2)), 'Unknown'), ifNull(toString(round(longitude, 2)), 'Unknown')), 'UInt64') AS location_key,
    district,
    beat,
    ward,
    community_area,
    location_description,
    location_group,
    round(latitude, 2) AS latitude_band,
    round(longitude, 2) AS longitude_band
FROM crime_analytics.incidents
GROUP BY location_key, district, beat, ward, community_area, location_description, location_group, latitude_band, longitude_band;

CREATE OR REPLACE VIEW crime_analytics.dim_incident_context AS
SELECT
    CAST(cityHash64(arrested, domestic, is_night), 'UInt64') AS context_key,
    arrested AS arrest_flag,
    domestic AS domestic_flag,
    is_night AS night_flag
FROM crime_analytics.incidents
GROUP BY context_key, arrest_flag, domestic_flag, night_flag;

CREATE OR REPLACE VIEW crime_analytics.fact_crime_incident AS
SELECT
    source_id AS incident_key,
    source_id,
    toUInt32(toYYYYMMDD(toDate(event_time))) AS date_key,
    toUInt16(hour * 100 + minute) AS time_key,
    CAST(cityHash64(district, ifNull(toString(community_area), 'Unknown')), 'UInt64') AS geography_key,
    CAST(cityHash64(iucr, crime_type, description, fbi_code), 'UInt64') AS crime_type_key,
    CAST(cityHash64(district, beat, ifNull(toString(ward), 'Unknown'), ifNull(toString(community_area), 'Unknown'), location_description, location_group, ifNull(toString(round(latitude, 2)), 'Unknown'), ifNull(toString(round(longitude, 2)), 'Unknown')), 'UInt64') AS location_key,
    CAST(cityHash64(arrested, domestic, is_night), 'UInt64') AS context_key,
    toUInt8(1) AS incident_count,
    arrested AS arrest_count,
    domestic AS domestic_incident_count,
    is_night AS night_incident_count
FROM crime_analytics.incidents;

CREATE OR REPLACE VIEW crime_analytics.fact_area_daily_public_safety AS
SELECT
    toUInt32(toYYYYMMDD(toDate(event_time))) AS date_key,
    toDate(event_time) AS event_date,
    CAST(cityHash64(district, ifNull(toString(community_area), 'Unknown')), 'UInt64') AS geography_key,
    district,
    community_area,
    count() AS incident_count,
    sum(arrested) AS arrest_count,
    sum(domestic) AS domestic_count,
    sum(is_night) AS night_count,
    uniqExact(crime_type) AS distinct_crime_types
FROM crime_analytics.incidents
GROUP BY date_key, event_date, geography_key, district, community_area;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_geography AS
SELECT
    CAST(cityHash64(district, beat, ifNull(toString(ward), 'Unknown'), ifNull(toString(community_area), 'Unknown')), 'UInt64') AS geography_key,
    district,
    beat,
    ward,
    community_area
FROM crime_analytics.incidents
GROUP BY geography_key, district, beat, ward, community_area;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_district AS
SELECT CAST(cityHash64(district), 'UInt64') AS district_key, district
FROM crime_analytics.incidents
GROUP BY district_key, district;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_beat AS
SELECT
    CAST(cityHash64(district, beat), 'UInt64') AS beat_key,
    CAST(cityHash64(district), 'UInt64') AS district_key,
    district,
    beat
FROM crime_analytics.incidents
GROUP BY beat_key, district_key, district, beat;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_community_area AS
SELECT
    CAST(cityHash64(district, ifNull(toString(community_area), 'Unknown')), 'UInt64') AS community_area_key,
    CAST(cityHash64(district), 'UInt64') AS district_key,
    district,
    community_area
FROM crime_analytics.incidents
GROUP BY community_area_key, district_key, district, community_area;

CREATE OR REPLACE VIEW crime_analytics.dim_geography_area AS
SELECT
    CAST(cityHash64(district, ifNull(toString(community_area), 'Unknown')), 'UInt64') AS geography_key,
    district,
    community_area
FROM crime_analytics.incidents
GROUP BY geography_key, district, community_area;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_location_type AS
SELECT
    CAST(cityHash64(location_description, location_group), 'UInt64') AS location_type_key,
    location_description,
    location_group
FROM crime_analytics.incidents
GROUP BY location_type_key, location_description, location_group;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_crime_class AS
SELECT
    CAST(cityHash64(iucr, crime_type, description, fbi_code), 'UInt64') AS crime_class_key,
    iucr,
    crime_type,
    description,
    fbi_code,
    crime_category_group
FROM crime_analytics.incidents
GROUP BY crime_class_key, iucr, crime_type, description, fbi_code, crime_category_group;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_crime_category AS
SELECT
    CAST(cityHash64(crime_category_group), 'UInt64') AS crime_category_key,
    crime_category_group
FROM crime_analytics.incidents
GROUP BY crime_category_key, crime_category_group;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_crime_type AS
SELECT
    CAST(cityHash64(iucr, crime_type, fbi_code), 'UInt64') AS crime_type_key,
    CAST(cityHash64(crime_category_group), 'UInt64') AS crime_category_key,
    iucr,
    crime_type,
    fbi_code
FROM crime_analytics.incidents
GROUP BY crime_type_key, crime_category_key, iucr, crime_type, fbi_code;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_crime_description AS
SELECT
    CAST(cityHash64(iucr, crime_type, fbi_code, description), 'UInt64') AS crime_description_key,
    CAST(cityHash64(iucr, crime_type, fbi_code), 'UInt64') AS crime_type_key,
    description
FROM crime_analytics.incidents
GROUP BY crime_description_key, crime_type_key, description;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_year AS
SELECT toUInt16(toYear(event_time)) AS year_key, toYear(event_time) AS year
FROM crime_analytics.incidents
GROUP BY year_key, year;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_month AS
SELECT
    toUInt32(toYear(event_time) * 100 + toMonth(event_time)) AS month_key,
    toUInt16(toYear(event_time)) AS year_key,
    toYear(event_time) AS year,
    toMonth(event_time) AS month
FROM crime_analytics.incidents
GROUP BY month_key, year_key, year, month;

CREATE OR REPLACE VIEW crime_analytics.snowflake_dim_date AS
SELECT
    toUInt32(toYYYYMMDD(toDate(event_time))) AS date_key,
    toUInt32(toYear(event_time) * 100 + toMonth(event_time)) AS month_key,
    toDate(event_time) AS event_date,
    toDayOfMonth(event_time) AS day_of_month,
    toDayOfWeek(event_time) AS day_of_week
FROM crime_analytics.incidents
GROUP BY date_key, month_key, event_date, day_of_month, day_of_week;

CREATE OR REPLACE VIEW crime_analytics.fact_crime_snowflake AS
SELECT
    source_id AS incident_key,
    toUInt32(toYYYYMMDD(toDate(event_time))) AS date_key,
    toUInt32(toYear(event_time) * 100 + toMonth(event_time)) AS month_key,
    toUInt16(hour * 100 + minute) AS time_key,
    CAST(cityHash64(iucr, crime_type, description, fbi_code), 'UInt64') AS crime_class_key,
    CAST(cityHash64(district, beat, ifNull(toString(ward), 'Unknown'), ifNull(toString(community_area), 'Unknown')), 'UInt64') AS geography_key,
    CAST(cityHash64(district), 'UInt64') AS district_key,
    CAST(cityHash64(district, beat), 'UInt64') AS beat_key,
    CAST(cityHash64(district, ifNull(toString(community_area), 'Unknown')), 'UInt64') AS community_area_key,
    CAST(cityHash64(crime_category_group), 'UInt64') AS crime_category_key,
    CAST(cityHash64(iucr, crime_type, fbi_code), 'UInt64') AS crime_type_key,
    CAST(cityHash64(iucr, crime_type, fbi_code, description), 'UInt64') AS crime_description_key,
    CAST(cityHash64(location_description, location_group), 'UInt64') AS location_type_key,
    arrested AS arrest_flag,
    domestic AS domestic_flag,
    is_night AS night_flag,
    toUInt8(1) AS incident_count
FROM crime_analytics.incidents;
