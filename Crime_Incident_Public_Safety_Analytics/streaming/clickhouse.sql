CREATE DATABASE IF NOT EXISTS crime_rt;
CREATE TABLE IF NOT EXISTS crime_events(event_time DateTime,event_id String,primary_type LowCardinality(String),district Nullable(String),community_area Nullable(String),arrest UInt8,domestic UInt8,night UInt8) ENGINE=MergeTree ORDER BY(event_time,district,event_id);
CREATE TABLE IF NOT EXISTS crime_minute_aggregates(minute DateTime,district Nullable(String),incidents UInt64,arrests UInt64,domestic_count UInt64,night_count UInt64) ENGINE=SummingMergeTree ORDER BY(minute,district);
