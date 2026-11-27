-- Incremental demonstration: isolate last reporting month into staging_incremental, resolve dimensions, then append.
INSERT INTO fact_crime_incident(source_id,date_key,time_key,crime_type_key,location_key,context_key,incident_count,arrest_count,domestic_incident_count,night_incident_count)
SELECT s.source_id,s.date_key,s.time_key,s.crime_type_key,s.location_key,s.context_key,1,s.arrest_flag::int,s.domestic_flag::int,s.night_flag::int
FROM staging_incremental s ON CONFLICT(source_id) DO NOTHING;
