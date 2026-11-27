CREATE EXTENSION IF NOT EXISTS citus;
-- Evaluate location_key, date_key, and crime_type_key distribution keys for skew/co-location.
SELECT create_distributed_table('fact_crime_incident','location_key');
SELECT * FROM citus_shards ORDER BY shardid;
